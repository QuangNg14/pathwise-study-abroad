"""Add source provenance columns to company_guides and practice_problems.

Revision: 017
Create Date: 2026-09-13

Adds nullable source_url and source_thread_id to company_guides and
practice_problems so the tryexponent ingester can preserve provenance and
dedup idempotently, matching the convention already used by
interview_questions (source_thread_id + source_url).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "017"
down_revision: str | Sequence[str] | None = "016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("company_guides", "practice_problems"):
        op.add_column(table, sa.Column("source_url", sa.Text(), nullable=True))
        op.add_column(
            table, sa.Column("source_thread_id", sa.String(length=50), nullable=True)
        )
        op.create_index(
            f"ix_{table}_source_thread_id", table, ["source_thread_id"], unique=False
        )


def downgrade() -> None:
    for table in ("company_guides", "practice_problems"):
        op.drop_index(f"ix_{table}_source_thread_id", table_name=table)
        op.drop_column(table, "source_url")
        op.drop_column(table, "source_thread_id")
