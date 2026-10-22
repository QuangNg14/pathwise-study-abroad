"""Recommender brief: a one-page fact sheet FOR the recommender, drafted from the student's own
notes. It never writes the letter: model output is limited to a summary, highlights and points
to emphasise, any text in a letter-writer's voice is dropped, and the markdown is assembled here.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import ai_gate
from app.services.interview_service import MODEL_NAME, InterviewService
from app.services.llm_client import anthropic_client

FEATURE = "recommender_brief"
MAX_TOKENS = 1500

_LETTER_VOICE = re.compile(
    r"\b(?:to whom it may concern|dear (?:admissions|committee|sir|madam|members)|"
    r"I (?:highly |strongly |wholeheartedly |enthusiastically )?recommend|"
    r"it is (?:my|a) (?:great )?(?:pleasure|privilege|honou?r) to|"
    r"I am (?:pleased|delighted|honou?red|writing) to|without reservation|sincerely|"
    r"letter of recommendation (?:for|in support))",
    re.IGNORECASE,
)
_SPACE = re.compile(r"[ \t]+")

BRIEF_SYSTEM = (
    "You help a student prepare a short brief for the person writing their recommendation "
    "letter. Use only facts from the student's notes; never invent achievements, numbers, "
    "titles or dates. You never write the letter or any sentence of it, never write in the "
    "recommender's voice and never use phrases such as 'I recommend'. Reply in strict JSON "
    "only. Do not use em dashes."
)

HEADINGS = {
    "en": {
        "title": "Brief for your recommendation",
        "programs": "Programs and deadlines",
        "no_deadline": "deadline not on record",
        "highlights": "What you saw me do",
        "emphasis": "What I hope you can emphasise",
        "logistics": "Logistics",
        "due": "Please submit by {date}.",
        "own_words": (
            "You write and submit the letter yourself. This brief only lists facts and "
            "examples you may find useful."
        ),
    },
    "vi": {
        "title": "Thông tin gửi thầy cô viết thư giới thiệu",
        "programs": "Chương trình và hạn nộp",
        "no_deadline": "chưa có hạn nộp",
        "highlights": "Những việc thầy cô đã thấy em làm",
        "emphasis": "Điểm em mong thầy cô nhấn mạnh",
        "logistics": "Thông tin nộp thư",
        "due": "Mong thầy cô nộp trước ngày {date}.",
        "own_words": (
            "Thầy cô tự viết và tự nộp thư. Bản này chỉ liệt kê thông tin và ví dụ để "
            "thầy cô tham khảo."
        ),
    },
}


def _clean(value: Any, limit: int) -> str:
    text = _SPACE.sub(" ", str(value or "").replace("\n", " ")).strip()[:limit]
    return "" if _LETTER_VOICE.search(text) else text


def brief_prompt(
    *,
    relationship: str | None,
    programs: list[str],
    achievements: str,
    emphasis: str,
    language: str,
) -> str:
    lang = "Vietnamese" if language == "vi" else "English"
    program_lines = "\n".join(f"- {p}" for p in programs) or "- (none listed)"
    return (
        f"RECOMMENDER'S RELATIONSHIP TO THE STUDENT: {relationship or 'not given'}\n"
        f"PROGRAMS:\n{program_lines}\n\n"
        f"STUDENT'S NOTES ON ACHIEVEMENTS:\n{achievements}\n\n"
        f"WHAT THE STUDENT HOPES THE RECOMMENDER EMPHASISES:\n{emphasis or '(not given)'}\n\n"
        f"Write in {lang}, in the student's own first-person voice addressed to the recommender.\n"
        "Reply with JSON of this exact shape:\n"
        '{"summary": "<two or three sentences on the student\'s goals>", '
        '"highlights": [{"title": "<short label>", "evidence": "<facts from the notes that the '
        'recommender witnessed>"}], "emphasis": ["<one point to emphasise>"]}\n'
        "At most 6 highlights and 5 emphasis points."
    )


def validate_brief(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("brief output is not an object")
    highlights = []
    for raw in data.get("highlights") or []:
        if not isinstance(raw, dict):
            continue
        title, evidence = _clean(raw.get("title"), 120), _clean(raw.get("evidence"), 500)
        if title and evidence:
            highlights.append({"title": title, "evidence": evidence})
    emphasis = [e for raw in data.get("emphasis") or [] if (e := _clean(raw, 240))]
    summary = _clean(data.get("summary"), 700)
    if not highlights and not summary:
        raise ValueError("no usable brief content")
    return {"summary": summary, "highlights": highlights[:6], "emphasis": emphasis[:5]}


def render_brief(
    content: dict[str, Any],
    *,
    programs: list[tuple[str, date | None]],
    due_on: date | None,
    language: str,
) -> str:
    h = HEADINGS["vi" if language == "vi" else "en"]
    out = [f"## {h['title']}", ""]
    if content["summary"]:
        out += [content["summary"], ""]
    if programs:
        out += [f"### {h['programs']}"]
        out += [
            f"- {name}: {deadline.isoformat() if deadline else h['no_deadline']}"
            for name, deadline in programs
        ]
        out.append("")
    if content["highlights"]:
        out += [f"### {h['highlights']}"]
        out += [f"- **{item['title']}**: {item['evidence']}" for item in content["highlights"]]
        out.append("")
    if content["emphasis"]:
        out += [f"### {h['emphasis']}"]
        out += [f"- {point}" for point in content["emphasis"]]
        out.append("")
    out += [f"### {h['logistics']}"]
    if due_on:
        out.append(f"- {h['due'].format(date=due_on.isoformat())}")
    out.append(f"- {h['own_words']}")
    return "\n".join(out)


async def call_model(db: AsyncSession, prompt: str) -> Any:
    resp = await anthropic_client().messages.create(
        model=MODEL_NAME,
        max_tokens=MAX_TOKENS,
        system=BRIEF_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    await ai_gate.track_anthropic_usage(db, resp)
    return InterviewService._extract_json(InterviewService._extract_text(resp))
