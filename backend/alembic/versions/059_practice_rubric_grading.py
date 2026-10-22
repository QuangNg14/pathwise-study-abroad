"""Rubric grading adapters for practice problems

Revision: 059
Create Date: 2026-10-17

practice_problems.rubric_id selects a category-specific grading adapter (NULL keeps the
generic grader). practice_submissions stores the rubric version, per-criterion scores, the
validated 0-100 total and pass/fail. Additive and nullable, so existing rows are unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "059"
down_revision: str | None = "058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE practice_problems ADD COLUMN IF NOT EXISTS rubric_id VARCHAR(60) NULL",
    "ALTER TABLE practice_submissions ADD COLUMN IF NOT EXISTS rubric_id VARCHAR(60) NULL",
    "ALTER TABLE practice_submissions ADD COLUMN IF NOT EXISTS rubric_version VARCHAR(20) NULL",
    "ALTER TABLE practice_submissions ADD COLUMN IF NOT EXISTS criterion_scores JSONB NULL",
    """
    ALTER TABLE practice_submissions ADD COLUMN IF NOT EXISTS total_score INTEGER NULL
        CHECK (total_score BETWEEN 0 AND 100)
    """,
    "ALTER TABLE practice_submissions ADD COLUMN IF NOT EXISTS passed BOOLEAN NULL",
)

DOWNGRADE = (
    "ALTER TABLE practice_submissions DROP COLUMN IF EXISTS passed",
    "ALTER TABLE practice_submissions DROP COLUMN IF EXISTS total_score",
    "ALTER TABLE practice_submissions DROP COLUMN IF EXISTS criterion_scores",
    "ALTER TABLE practice_submissions DROP COLUMN IF EXISTS rubric_version",
    "ALTER TABLE practice_submissions DROP COLUMN IF EXISTS rubric_id",
    "ALTER TABLE practice_problems DROP COLUMN IF EXISTS rubric_id",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
