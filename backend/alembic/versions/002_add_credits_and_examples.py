"""Add credits system and example_resumes table

Revision ID: 002
Revises: 001
Create Date: 2026-03-21

Changes:
  - users: add credits_remaining INTEGER DEFAULT 40 NOT NULL
  - New enum: credit_action
  - New table: credit_transactions (audit trail of all credit events)
  - New table: example_resumes (anonymised/synthetic resume PDFs per track)
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM as PgEnum
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

credit_action_enum = PgEnum(
    "signup_bonus",
    "pack_purchase",
    "subscription_renewal",
    "admin_grant",
    "bullet_rewrite",
    "ats_score",
    "gap_analysis",
    "section_optimize",
    "kb_suggestion",
    name="credit_action",
    create_type=False,
)

career_track_enum = PgEnum(
    "swe_data", "finance", "undetected", name="career_track", create_type=False
)


def upgrade() -> None:
    # ── credit_action enum ────────────────────────────────────────────────────
    op.execute(
        "CREATE TYPE credit_action AS ENUM ("
        "'signup_bonus', 'pack_purchase', 'subscription_renewal', 'admin_grant', "
        "'bullet_rewrite', 'ats_score', 'gap_analysis', 'section_optimize', 'kb_suggestion'"
        ")"
    )

    # ── users: add credits_remaining ──────────────────────────────────────────
    op.add_column(
        "users",
        sa.Column(
            "credits_remaining",
            sa.Integer(),
            nullable=False,
            server_default="40",
        ),
    )
    # Remove the server default after backfilling so it's not persisted in schema
    op.alter_column("users", "credits_remaining", server_default=None)

    # ── credit_transactions ───────────────────────────────────────────────────
    op.create_table(
        "credit_transactions",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("action", credit_action_enum, nullable=False),
        sa.Column("reference_id", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
            name="fk_credit_transactions_user_id",
        ),
    )
    op.create_index("ix_credit_transactions_user_id", "credit_transactions", ["user_id"])
    op.create_index("ix_credit_transactions_created_at", "credit_transactions", ["created_at"])

    # ── example_resumes ───────────────────────────────────────────────────────
    op.create_table(
        "example_resumes",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("track", career_track_enum, nullable=False),
        sa.Column("role_label", sa.String(120), nullable=False),
        sa.Column("seniority", sa.String(60), nullable=False),
        sa.Column("storage_path", sa.String(512), nullable=False),
        sa.Column("public_url", sa.String(1024), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_example_resumes_track", "example_resumes", ["track"])


def downgrade() -> None:
    op.drop_table("example_resumes")
    op.drop_index("ix_credit_transactions_created_at", "credit_transactions")
    op.drop_index("ix_credit_transactions_user_id", "credit_transactions")
    op.drop_table("credit_transactions")
    op.drop_column("users", "credits_remaining")
    op.execute("DROP TYPE credit_action")
