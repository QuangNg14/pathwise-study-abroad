"""Publication gate: the product shows reviewed, approved content only.

Each user-facing content table carries review_status (migration 055). Rows a script ingests
default to pending and stay invisible until scripts/review_content.py approves them; raw pulled
data lives in the separate staging schema, which the app never reads. The question banks get the
predicate through entitlements.exposure_filter; every other product read adds it with these
helpers. See docs/content-gate.md.
"""

from typing import Any

from sqlalchemy import ColumnElement

GATED_TABLES = (
    "interview_questions",
    "interview_question_details",
    "practice_problems",
    "oa_problems",
    "company_prep_pages",
    "resources",
    "pathwise_kb_entries",
    "learning_lessons",
)
REVIEW_STATUSES = ("pending", "approved", "rejected")
APPROVED = "approved"


def published_sql(alias: str | None = None) -> str:
    """Raw-SQL predicate keeping approved rows of ``alias`` (or of the unqualified table)."""
    column = f"{alias}.review_status" if alias else "review_status"
    return f"{column} = '{APPROVED}'"


def published(model: Any) -> ColumnElement[bool]:
    """ORM predicate keeping approved rows of a gated model."""
    return model.review_status == APPROVED
