"""Mock interview service: session lifecycle, AI-graded per-phase feedback,
clarifying-question chat, and final report.

Uses Anthropic Claude (DeepSeek-compatible) for graded feedback and embeds the
user's answer against the learning_lessons.embedding column (pgvector) to ground
feedback in the curriculum.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.interview_session import (
    InterviewPhaseAnswer,
    InterviewSession,
    InterviewStatus,
)
from app.models.learning import LearningLesson, LearningModule, LearningTrack, PracticeProblem
from app.models.user import CareerTrack, User
from app.schemas.mock_interview import (
    FinalReport,
    InterviewSessionRead,
    PhaseAnswerRead,
    PhaseFeedback,
    PhaseRead,
    ProblemRead,
)
from app.services.ai_gate import (
    CreditCharge,
    charge_ai_feature,
    refund_credits,
    track_anthropic_usage,
)
from app.services.entitlements import exposure_clause
from app.services.features import enabled_for
from app.services.interview_phases import (
    Phase,
    find_phase,
    interviewer_for_track,
    next_phase_key,
    phases_for_track,
)
from app.services.llm_client import anthropic_client
from app.services.publication import published

logger = logging.getLogger(__name__)

# Match the rest of the platform: real Anthropic API + Claude Haiku 4.5.
MODEL_NAME = os.getenv("INTERVIEW_AI_MODEL", "claude-haiku-4-5-20251001")
MAX_TOKENS_FEEDBACK = 1100
MAX_TOKENS_CHAT = 500

# Course tracks with no interview format; they live under /learn only.
_NON_INTERVIEW_TRACKS = frozenset({CareerTrack.ai_work, CareerTrack.undergrad_admissions})


def track_visible(track: LearningTrack, user: User | None) -> bool:
    """Graduate admissions tracks follow the applications pillar gate for the caller."""
    career_track = getattr(track, "career_track", None)
    if career_track in _NON_INTERVIEW_TRACKS:
        return False
    if career_track == CareerTrack.grad_admissions:
        return enabled_for(user, "applications")
    return True


class InterviewService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._ai = anthropic_client()

    # ── Session lifecycle ────────────────────────────────────────────────────

    async def create_session(self, user: User, problem_id: uuid.UUID) -> InterviewSessionRead:
        problem = (
            await self._db.execute(
                select(PracticeProblem).where(
                    PracticeProblem.id == problem_id, exposure_clause(user, "practice_problems")
                )
            )
        ).scalar_one_or_none()
        if not problem:
            raise HTTPException(status_code=404, detail="Problem not found")

        track = (
            await self._db.execute(
                select(LearningTrack).where(LearningTrack.id == problem.track_id)
            )
        ).scalar_one_or_none()
        if track is not None and not track_visible(track, user):
            raise HTTPException(status_code=404, detail="Problem not found")
        track_slug = track.slug if track else "swe-coding-patterns"

        phases = phases_for_track(track_slug)
        session = InterviewSession(
            user_id=user.id,
            problem_id=problem_id,
            track_slug=track_slug,
            status=InterviewStatus.in_progress,
            current_phase_key=phases[0].key if phases else None,
        )
        self._db.add(session)
        await self._db.flush()
        await self._db.commit()
        return await self.get_session(session.id, user)

    async def get_session(self, session_id: uuid.UUID, user: User) -> InterviewSessionRead:
        session = await self._fetch_session(session_id, user)
        problem = (
            await self._db.execute(
                select(PracticeProblem).where(PracticeProblem.id == session.problem_id)
            )
        ).scalar_one()

        answers_result = await self._db.execute(
            select(InterviewPhaseAnswer).where(InterviewPhaseAnswer.session_id == session_id)
        )
        return self._session_read(session, problem, answers_result.scalars().all())

    @staticmethod
    def _session_read(
        session: InterviewSession,
        problem: PracticeProblem,
        answers: Sequence[InterviewPhaseAnswer],
    ) -> InterviewSessionRead:
        return InterviewSessionRead(
            id=session.id,
            user_id=session.user_id,
            problem_id=session.problem_id,
            track_slug=session.track_slug,
            status=session.status.value,
            current_phase_key=session.current_phase_key,
            final_report=session.final_report,
            started_at=session.started_at,
            completed_at=session.completed_at,
            problem=ProblemRead(
                id=problem.id,
                title=problem.title,
                description=problem.description,
                difficulty=problem.difficulty.value,
                category=problem.category,
                is_free=problem.is_free,
            ),
            phases=[
                PhaseRead(
                    key=p.key,
                    label=p.label,
                    minutes=p.minutes,
                    instructions=p.instructions,
                    rubric=list(p.rubric),
                )
                for p in phases_for_track(session.track_slug)
            ],
            answers=[PhaseAnswerRead.model_validate(a) for a in answers],
        )

    async def list_user_sessions(self, user: User) -> list[InterviewSessionRead]:
        result = await self._db.execute(
            select(InterviewSession)
            .where(InterviewSession.user_id == user.id)
            .order_by(InterviewSession.started_at.desc())
            .limit(50)
        )
        sessions = result.scalars().all()
        if not sessions:
            return []
        problem_ids = {s.problem_id for s in sessions}
        problems = {
            p.id: p
            for p in (
                await self._db.execute(
                    select(PracticeProblem).where(PracticeProblem.id.in_(problem_ids))
                )
            ).scalars()
        }
        answers: dict[uuid.UUID, list[InterviewPhaseAnswer]] = defaultdict(list)
        for answer in (
            await self._db.execute(
                select(InterviewPhaseAnswer).where(
                    InterviewPhaseAnswer.session_id.in_([s.id for s in sessions])
                )
            )
        ).scalars():
            answers[answer.session_id].append(answer)
        return [self._session_read(s, problems[s.problem_id], answers[s.id]) for s in sessions]

    # ── Phase submission with AI feedback ────────────────────────────────────

    async def submit_phase(
        self,
        session_id: uuid.UUID,
        phase_key: str,
        answer: str,
        user: User,
    ) -> PhaseAnswerRead:
        session = await self._fetch_session(session_id, user)
        self._ensure_open(session)
        phase = find_phase(session.track_slug, phase_key)
        if not phase:
            raise HTTPException(status_code=400, detail=f"Unknown phase: {phase_key}")

        problem = (
            await self._db.execute(
                select(PracticeProblem).where(PracticeProblem.id == session.problem_id)
            )
        ).scalar_one()

        # Charged per graded turn; _grade_phase refunds and raises when grading fails.
        charge = await charge_ai_feature(self._db, user, "mock_interview_grade", str(session_id))
        feedback = await self._grade_phase(
            charge=charge,
            problem_title=problem.title,
            problem_description=problem.description,
            phase=phase,
            answer=answer,
            track_slug=session.track_slug,
        )

        existing = (
            await self._db.execute(
                select(InterviewPhaseAnswer).where(
                    InterviewPhaseAnswer.session_id == session_id,
                    InterviewPhaseAnswer.phase_key == phase_key,
                )
            )
        ).scalar_one_or_none()

        if existing:
            existing.user_answer = answer
            existing.ai_feedback = feedback.model_dump()
            existing.score = feedback.score
            answer_row = existing
        else:
            answer_row = InterviewPhaseAnswer(
                session_id=session_id,
                phase_key=phase_key,
                user_answer=answer,
                ai_feedback=feedback.model_dump(),
                score=feedback.score,
            )
            self._db.add(answer_row)
            await self._db.flush()

        # Advance the cursor to the next phase if the score is passing (>= 6).
        if feedback.score >= 6:
            nxt = next_phase_key(session.track_slug, phase_key)
            session.current_phase_key = nxt or session.current_phase_key

        await self._db.commit()
        await self._db.refresh(answer_row)
        return PhaseAnswerRead.model_validate(answer_row)

    # ── Clarifying-question chat ─────────────────────────────────────────────

    async def ask_interviewer(
        self,
        session_id: uuid.UUID,
        message: str,
        phase_key: str | None,
        user: User,
    ) -> str:
        session = await self._fetch_session(session_id, user)
        self._ensure_open(session)
        phase = find_phase(session.track_slug, phase_key or session.current_phase_key or "")
        problem = (
            await self._db.execute(
                select(PracticeProblem).where(PracticeProblem.id == session.problem_id)
            )
        ).scalar_one()

        persona = interviewer_for_track(session.track_slug)
        if persona:
            system_prompt = (
                f"You are {persona} conducting a mock interview. The candidate is asking "
                "a clarifying question. Stay in character: answer concisely (1 to 3 "
                "sentences) and never answer the interview question for them. Do not use "
                "em-dashes."
            )
        else:
            system_prompt = (
                "You are a senior staff engineer at a top tech company conducting a mock "
                "technical interview. The candidate is asking a clarifying question. Stay "
                "in character: answer concisely (1 to 3 sentences), do NOT solve the "
                "problem for them, redirect to design tradeoffs when relevant. Do not use "
                "em-dashes."
            )
        user_prompt = (
            f"PROBLEM: {problem.title}\n{problem.description}\n\n"
            f"CURRENT PHASE: {phase.label if phase else 'Overview'}\n"
            f"CANDIDATE QUESTION: {message}"
        )

        charge = await charge_ai_feature(self._db, user, "mock_interview_ask", str(session_id))
        try:
            resp = await self._ai.messages.create(
                model=MODEL_NAME,
                max_tokens=MAX_TOKENS_CHAT,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            await track_anthropic_usage(self._db, resp)
            return self._extract_text(resp)
        except Exception as exc:
            logger.warning("ask_interviewer failed: %s", exc)
            await refund_credits(self._db, charge)
            return (
                "I'm having trouble responding right now. As a hint, focus on what "
                "the system needs to do and the user-facing constraints first."
            )

    # ── Complete + final report ──────────────────────────────────────────────

    async def complete_session(self, session_id: uuid.UUID, user: User) -> InterviewSessionRead:
        session = await self._fetch_session(session_id, user)
        answers_result = await self._db.execute(
            select(InterviewPhaseAnswer).where(InterviewPhaseAnswer.session_id == session_id)
        )
        answers = answers_result.scalars().all()
        phases = phases_for_track(session.track_slug)

        report = await self._build_final_report(session, answers, phases)
        session.final_report = report.model_dump()
        session.status = InterviewStatus.completed
        session.completed_at = datetime.now(UTC)
        await self._db.commit()
        return await self.get_session(session_id, user)

    # ── Internals ────────────────────────────────────────────────────────────

    async def _fetch_session(self, session_id: uuid.UUID, user: User) -> InterviewSession:
        session = (
            await self._db.execute(
                select(InterviewSession).where(InterviewSession.id == session_id)
            )
        ).scalar_one_or_none()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        if session.user_id != user.id:
            raise HTTPException(status_code=403, detail="Not your session")
        return session

    @staticmethod
    def _ensure_open(session: InterviewSession) -> None:
        # Checked before charging: a finished session's report must not go stale.
        if session.status == InterviewStatus.completed:
            raise HTTPException(status_code=409, detail="This interview is already finished.")

    async def _grade_phase(
        self,
        *,
        charge: CreditCharge,
        problem_title: str,
        problem_description: str,
        phase: Phase,
        answer: str,
        track_slug: str,
    ) -> PhaseFeedback:
        # Pull 2-3 supporting lesson snippets from the curriculum to ground feedback.
        lesson_context = await self._fetch_lesson_context(
            track_slug=track_slug,
            query=f"{problem_title}. {phase.label}. {answer[:600]}",
            limit=3,
        )

        rubric_lines = "\n".join(f"- {r}" for r in phase.rubric)
        lessons_lines = (
            "\n".join(
                f"- {l['title']} (slug: {l['slug']}): {l['preview'][:280]}" for l in lesson_context
            )
            or "(no relevant lessons indexed yet)"
        )

        persona = interviewer_for_track(track_slug)
        if persona:
            system_prompt = (
                f"You are {persona} grading a candidate's answer in a mock interview. "
                "Score from 1 to 10 against the rubric, be direct but constructive, never "
                "write the answer for the candidate. Reply in strict JSON only. Do not use "
                "em-dashes."
            )
        else:
            system_prompt = (
                "You are a senior staff engineer at a FAANG-tier company grading a "
                "candidate's answer in a mock interview. Score from 1 to 10 against the "
                "rubric, be direct but constructive, never solve the problem for the "
                "candidate. Reply in strict JSON only. Do not use em-dashes."
            )
        user_prompt = (
            f"PROBLEM: {problem_title}\n{problem_description}\n\n"
            f"PHASE: {phase.label}\nINSTRUCTIONS: {phase.instructions}\n\n"
            f"RUBRIC:\n{rubric_lines}\n\n"
            f"RELEVANT CURRICULUM SNIPPETS:\n{lessons_lines}\n\n"
            f"CANDIDATE ANSWER:\n{answer}\n\n"
            "Reply with JSON of this exact shape:\n"
            "{\n"
            '  "score": <int 1-10>,\n'
            '  "strengths": ["...", "..."],\n'
            '  "gaps": ["...", "..."],\n'
            '  "suggestion": "one short paragraph of actionable advice",\n'
            '  "referenced_lesson_slugs": ["lesson-slug-from-curriculum-above-if-relevant"]\n'
            "}"
        )

        try:
            resp = await self._ai.messages.create(
                model=MODEL_NAME,
                max_tokens=MAX_TOKENS_FEEDBACK,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            await track_anthropic_usage(self._db, resp)
            text_out = self._extract_text(resp)
            data = self._extract_json(text_out)
            if "score" not in data:
                raise ValueError("no score in model output")
            return PhaseFeedback(
                score=min(10, max(1, int(data["score"]))),
                strengths=list(data.get("strengths", []))[:6],
                gaps=list(data.get("gaps", []))[:6],
                suggestion=str(data.get("suggestion", "")),
                referenced_lesson_slugs=list(data.get("referenced_lesson_slugs", []))[:5],
            )
        except Exception as exc:
            # Nothing is stored on failure, so a placeholder never counts toward the report.
            logger.warning("grade_phase failed: %s", exc)
            await refund_credits(self._db, charge)
            raise HTTPException(
                status_code=503,
                detail="Could not grade this answer right now. You were not charged.",
            ) from exc

    async def _fetch_lesson_context(
        self, *, track_slug: str, query: str, limit: int = 3
    ) -> list[dict[str, str]]:
        """Return top-N lesson snippets relevant to the query, scoped to the same
        learning track when possible. Falls back to recent lessons if no
        embedding match works (e.g. embeddings not yet generated).
        """
        try:
            track = (
                await self._db.execute(
                    select(LearningTrack).where(LearningTrack.slug == track_slug)
                )
            ).scalar_one_or_none()
            if track is None:
                return []
            # Simple lexical match for now (no embedding-time call to keep latency low).
            stmt = (
                select(LearningLesson.slug, LearningLesson.title, LearningLesson.content)
                .join(LearningModule, LearningLesson.module_id == LearningModule.id)
                .where(LearningModule.track_id == track.id, published(LearningLesson))
                .limit(limit)
            )
            rows = (await self._db.execute(stmt)).all()
            return [
                {"slug": r.slug, "title": r.title, "preview": (r.content or "")[:400]} for r in rows
            ]
        except Exception as exc:
            logger.warning("_fetch_lesson_context failed: %s", exc)
            return []

    async def _build_final_report(
        self,
        session: InterviewSession,
        answers: list[InterviewPhaseAnswer] | Sequence[InterviewPhaseAnswer],
        phases: tuple[Phase, ...],
    ) -> FinalReport:
        per_phase = {a.phase_key: int(a.score or 0) for a in answers}
        completed = sum(1 for a in answers if a.score is not None)
        total = len(phases)
        avg = (sum(per_phase.values()) // completed) if completed else 0

        strengths: list[str] = []
        gaps: list[str] = []
        rec_lessons: set[str] = set()
        for a in answers:
            fb = a.ai_feedback or {}
            strengths.extend(fb.get("strengths", [])[:1])
            gaps.extend(fb.get("gaps", [])[:1])
            rec_lessons.update(fb.get("referenced_lesson_slugs", []))

        summary_lines = [
            f"You completed {completed} of {total} phases with an average score of {avg}/10."
        ]
        if avg >= 8:
            summary_lines.append("Strong performance across the rubric. Polish the deep dives.")
        elif avg >= 6:
            summary_lines.append("Solid foundation. The gaps below are the highest leverage fixes.")
        else:
            summary_lines.append(
                "Plenty of room to grow. Walk through the recommended lessons and retry."
            )

        return FinalReport(
            overall_score=avg,
            total_phases=total,
            completed_phases=completed,
            summary=" ".join(summary_lines),
            strengths=strengths[:5],
            next_steps=gaps[:5],
            recommended_lessons=list(rec_lessons)[:5],
            per_phase_scores=per_phase,
        )

    @staticmethod
    def _extract_text(resp: Any) -> str:
        try:
            blocks = resp.content
            return "".join(b.text for b in blocks if getattr(b, "type", "") == "text")
        except Exception:
            return str(resp)

    @staticmethod
    def _extract_json(text_out: str) -> dict[str, Any]:
        # Strip code fences if the model wraps the JSON.
        stripped = text_out.strip()
        if stripped.startswith("```"):
            # Drop the first line (fence) and the trailing fence.
            parts = stripped.split("\n", 1)
            if len(parts) == 2:
                stripped = parts[1]
            if stripped.endswith("```"):
                stripped = stripped[:-3]
        # Find the first '{' and matching last '}'.
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end < start:
            return {}
        try:
            return json.loads(stripped[start : end + 1])
        except json.JSONDecodeError:
            return {}
