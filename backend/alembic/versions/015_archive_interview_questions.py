"""Add archive fields to interview_questions

Revision: 015
Create Date: 2026-09-13

Adds `is_archived` and `archived_at` so the retention job can soft-delete
questions older than N months (hide from queries) without destroying history.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "015"
down_revision: str | None = "014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "interview_questions",
        sa.Column("is_archived", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "interview_questions",
        sa.Column("archived_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    # Partial index for the common "active only" filter.
    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_interview_questions_active "
        "ON interview_questions (company) WHERE is_archived = false"
    ))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_interview_questions_active"))
    op.drop_column("interview_questions", "archived_at")
    op.drop_column("interview_questions", "is_archived")
