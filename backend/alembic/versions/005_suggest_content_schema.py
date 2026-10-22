"""Suggest-content schema: graduation_year, expanded KB types, company field

Revision ID: 005
Revises: 004
Create Date: 2026-03-22

Changes:
  - user_profiles: add graduation_year INTEGER (maps to freshman/sophomore/junior/senior)
  - credit_action enum: add 'suggest_content'
  - kb_entry_type enum: add 'fellowship', 'open_source', 'campus_activity', 'project_idea'
  - pathwise_kb_entries: add year_levels JSONB, deadline_window TEXT, tier_rank SMALLINT
  - example_resumes: add company VARCHAR(120) nullable
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Extend credit_action enum ─────────────────────────────────────────────
    op.execute(sa.text("ALTER TYPE credit_action ADD VALUE IF NOT EXISTS 'suggest_content'"))

    # ── Extend kb_entry_type enum ─────────────────────────────────────────────
    op.execute(sa.text("ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'fellowship'"))
    op.execute(sa.text("ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'open_source'"))
    op.execute(sa.text("ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'campus_activity'"))
    op.execute(sa.text("ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'project_idea'"))

    # ── user_profiles: graduation year ────────────────────────────────────────
    op.add_column(
        "user_profiles",
        sa.Column("graduation_year", sa.Integer(), nullable=True),
    )

    # ── pathwise_kb_entries: year filtering + deadline + tier ─────────────────
    # year_levels: JSON array of ints [1,2,3,4,5] where 1=freshman...5=masters
    op.add_column(
        "pathwise_kb_entries",
        sa.Column(
            "year_levels",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default="[]",
        ),
    )
    op.add_column(
        "pathwise_kb_entries",
        sa.Column("deadline_window", sa.Text(), nullable=True),
    )
    op.add_column(
        "pathwise_kb_entries",
        sa.Column("tier_rank", sa.SmallInteger(), nullable=True),
    )

    # ── example_resumes: optional company field ───────────────────────────────
    op.add_column(
        "example_resumes",
        sa.Column("company", sa.String(120), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("example_resumes", "company")
    op.drop_column("pathwise_kb_entries", "tier_rank")
    op.drop_column("pathwise_kb_entries", "deadline_window")
    op.drop_column("pathwise_kb_entries", "year_levels")
    op.drop_column("user_profiles", "graduation_year")
    # Note: PostgreSQL does not support removing enum values — downgrade leaves enum intact
