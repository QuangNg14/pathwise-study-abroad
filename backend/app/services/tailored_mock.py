"""Tailored mock interview: questions generated from a job description and the user's resume.

Stateless on purpose: the plan and each graded answer are returned to the client, nothing is
stored. Each LLM call is charged through ai_gate and refunded when the provider call fails.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.resume import Resume
from app.models.user import User
from app.schemas.mock_interview import PhaseFeedback, TailoredPlan, TailoredQuestion
from app.services import ai_gate
from app.services.interview_service import MODEL_NAME, InterviewService
from app.services.llm_client import anthropic_client

logger = logging.getLogger(__name__)

QUESTION_KINDS = ("behavioral", "technical", "role_fit", "motivation")
MAX_TOKENS_PLAN = 1800
MAX_TOKENS_GRADE = 900
RESUME_CHAR_LIMIT = 8000
JD_CHAR_LIMIT = 8000

PLAN_SYSTEM = (
    "You are an experienced hiring manager preparing a realistic interview for one specific "
    "job. Write questions this employer would plausibly ask this candidate, grounded in the job "
    "description and the candidate's resume. Do not invent facts about the candidate. Reply in "
    "strict JSON only. Do not use em dashes."
)
GRADE_SYSTEM = (
    "You are an experienced hiring manager grading one answer in a mock interview for the job "
    "below. Score from 1 to 10 against the guidance, be direct and constructive, and do not "
    "write the answer for the candidate. Reply in strict JSON only. Do not use em dashes."
)


def resume_text(resume: Resume | None) -> str:
    if resume is None:
        return "(no resume provided)"
    return json.dumps(resume.sections, ensure_ascii=False)[:RESUME_CHAR_LIMIT]


def plan_prompt(job_description: str, resume_json: str, count: int) -> str:
    return (
        f"JOB DESCRIPTION:\n{job_description[:JD_CHAR_LIMIT]}\n\n"
        f"CANDIDATE RESUME (JSON sections):\n{resume_json}\n\n"
        f"Write exactly {count} interview questions in the order an interviewer would ask "
        "them. Mix kinds: at least one behavioral question tied to something on the resume, "
        "at least one technical or skills question tied to a requirement in the job "
        "description, and one question about motivation or fit. For each question give two to "
        "four short points that a strong answer would cover.\n\n"
        "Reply with JSON of this exact shape:\n"
        "{\n"
        '  "role_title": "job title from the description",\n'
        '  "company": "company name, or null if not stated",\n'
        '  "focus_areas": ["the 2-4 skills this interview probes"],\n'
        '  "questions": [\n'
        '    {"kind": "behavioral|technical|role_fit|motivation", "question": "...",\n'
        '     "good_answer_covers": ["...", "..."], "minutes": <int 2-10>}\n'
        "  ]\n"
        "}"
    )


def parse_plan(data: dict[str, Any], count: int) -> TailoredPlan:
    questions: list[TailoredQuestion] = []
    for raw in data.get("questions") or []:
        if not isinstance(raw, dict) or not str(raw.get("question") or "").strip():
            continue
        kind = str(raw.get("kind") or "").strip().lower()
        try:
            minutes = int(raw.get("minutes") or 4)
        except (TypeError, ValueError):
            minutes = 4
        questions.append(
            TailoredQuestion(
                key=f"q{len(questions) + 1}",
                kind=kind if kind in QUESTION_KINDS else "role_fit",
                question=str(raw["question"]).strip(),
                good_answer_covers=[str(p) for p in raw.get("good_answer_covers") or []][:4],
                minutes=min(10, max(2, minutes)),
            )
        )
        if len(questions) == count:
            break
    if not questions:
        raise ValueError("no questions in model output")
    company = data.get("company")
    return TailoredPlan(
        role_title=str(data.get("role_title") or "the role").strip(),
        company=str(company).strip() if company else None,
        focus_areas=[str(f) for f in data.get("focus_areas") or []][:4],
        questions=questions,
    )


async def _complete(system: str, prompt: str, max_tokens: int, db: AsyncSession) -> dict:
    resp = await anthropic_client().messages.create(
        model=MODEL_NAME,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    await ai_gate.track_anthropic_usage(db, resp)
    return InterviewService._extract_json(InterviewService._extract_text(resp))


async def generate_plan(
    db: AsyncSession,
    user: User,
    job_description: str,
    resume_id: uuid.UUID | None,
    count: int,
) -> TailoredPlan:
    resume = None
    if resume_id is not None:
        resume = (
            await db.execute(
                select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
            )
        ).scalar_one_or_none()
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")

    charge = await ai_gate.charge_ai_feature(db, user, "mock_interview_tailor")
    try:
        data = await _complete(
            PLAN_SYSTEM,
            plan_prompt(job_description, resume_text(resume), count),
            MAX_TOKENS_PLAN,
            db,
        )
        return parse_plan(data, count)
    except Exception as exc:
        logger.warning("tailored mock plan failed: %s", exc)
        await ai_gate.refund_credits(db, charge)
        raise HTTPException(
            status_code=503,
            detail="Could not generate the interview right now. You were not charged.",
        ) from exc


async def grade_answer(
    db: AsyncSession,
    user: User,
    *,
    job_description: str,
    question: str,
    good_answer_covers: list[str],
    answer: str,
) -> PhaseFeedback:
    charge = await ai_gate.charge_ai_feature(db, user, "mock_interview_grade")
    guidance = "\n".join(f"- {p}" for p in good_answer_covers) or "- (none given)"
    prompt = (
        f"JOB DESCRIPTION:\n{job_description[:JD_CHAR_LIMIT]}\n\n"
        f"QUESTION: {question}\n\nA STRONG ANSWER COVERS:\n{guidance}\n\n"
        f"CANDIDATE ANSWER:\n{answer}\n\n"
        "Reply with JSON of this exact shape:\n"
        '{"score": <int 1-10>, "strengths": ["..."], "gaps": ["..."], '
        '"suggestion": "one short paragraph of actionable advice"}'
    )
    try:
        data = await _complete(GRADE_SYSTEM, prompt, MAX_TOKENS_GRADE, db)
        if "score" not in data:
            raise ValueError("no score in model output")
        return PhaseFeedback(
            score=min(10, max(1, int(data["score"]))),
            strengths=[str(s) for s in data.get("strengths") or []][:5],
            gaps=[str(g) for g in data.get("gaps") or []][:5],
            suggestion=str(data.get("suggestion") or ""),
        )
    except Exception as exc:
        logger.warning("tailored mock grading failed: %s", exc)
        await ai_gate.refund_credits(db, charge)
        raise HTTPException(
            status_code=503,
            detail="Could not grade this answer right now. You were not charged.",
        ) from exc
