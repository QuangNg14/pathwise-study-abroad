"""Read helpers for question_solutions (migration 026).

Detail endpoints call these only after their own entitlement checks pass; rejected rows are
never returned. Company prep common questions have no row id, so their solutions key on a
uuid5 of the page id and the normalized question text.
"""

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.question_solution import SolutionStatus
from app.schemas.solution import SolutionRead

STRUCTURED_QUESTIONS = "interview_question_details"
PRACTICE_PROBLEMS = "practice_problems"
OA_PROBLEMS = "oa_problems"
PREP_QUESTIONS = "company_prep_questions"
INTERVIEW_EXPERIENCES = "interview_questions"
SOURCE_TABLES = (
    STRUCTURED_QUESTIONS,
    PRACTICE_PROBLEMS,
    OA_PROBLEMS,
    PREP_QUESTIONS,
    INTERVIEW_EXPERIENCES,
)

_READ_COLS = (
    "id, source_id, status, generated_by, approach, solution_md, complexity, pitfalls, "
    "follow_ups, language, reviewed_at, updated_at"
)


def prep_question_id(page_id: uuid.UUID | str, question: str) -> uuid.UUID:
    """Stable id for one common question on a company prep page."""
    normalized = " ".join(question.split()).lower()
    return uuid.uuid5(uuid.UUID(str(page_id)), normalized)


def to_solution_read(row: Mapping[Any, Any]) -> SolutionRead:
    follow_ups = row.get("follow_ups")
    return SolutionRead(
        id=row["id"],
        status=row["status"],
        is_ai_generated=bool(row.get("generated_by")),
        approach=row["approach"],
        solution_md=row["solution_md"],
        complexity=row.get("complexity"),
        pitfalls=row.get("pitfalls"),
        follow_ups=[str(f) for f in follow_ups] if isinstance(follow_ups, list) else [],
        language=row.get("language"),
        reviewed_at=row.get("reviewed_at"),
        updated_at=row.get("updated_at"),
    )


async def solutions_for(
    db: AsyncSession, source_table: str, source_ids: Iterable[uuid.UUID | str]
) -> dict[uuid.UUID, SolutionRead]:
    """Visible (non-rejected) solutions keyed by source id."""
    if source_table not in SOURCE_TABLES:
        raise ValueError(f"unknown solution source {source_table}")
    ids = [uuid.UUID(str(i)) for i in source_ids]
    if not ids:
        return {}
    result = await db.execute(
        text(
            f"SELECT {_READ_COLS} FROM question_solutions "
            "WHERE source_table = :source_table AND source_id = ANY(:ids) AND status <> :rejected"
        ),
        {"source_table": source_table, "ids": ids, "rejected": SolutionStatus.rejected.value},
    )
    return {
        uuid.UUID(str(row["source_id"])): to_solution_read(row) for row in result.mappings().all()
    }


async def solution_for(
    db: AsyncSession, source_table: str, source_id: uuid.UUID | str
) -> SolutionRead | None:
    found = await solutions_for(db, source_table, [source_id])
    return found.get(uuid.UUID(str(source_id)))


async def prep_questions_with_solutions(
    db: AsyncSession, page_id: uuid.UUID, common_questions: list[Any]
) -> list[Any]:
    """common_questions with a ``solution`` key added to each answered {"q": ...} item."""
    keyed = {
        i: prep_question_id(page_id, item["q"])
        for i, item in enumerate(common_questions)
        if isinstance(item, dict) and isinstance(item.get("q"), str) and item["q"].strip()
    }
    found = await solutions_for(db, PREP_QUESTIONS, keyed.values())
    out: list[Any] = []
    for i, item in enumerate(common_questions):
        solution = found.get(keyed[i]) if i in keyed else None
        out.append({**item, "solution": solution.model_dump(mode="json")} if solution else item)
    return out
