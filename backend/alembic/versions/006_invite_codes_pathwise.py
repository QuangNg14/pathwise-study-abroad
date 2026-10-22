"""Invite codes + pathwise tier

Revision ID: 006
Revises: 005
Create Date: 2026-03-22

Changes:
  - user_tier enum: add 'pathwise'
  - users.credits_remaining: change DEFAULT from 40 to 10
    (existing users keep their balance — ALTER COLUMN ONLY sets default for new rows)
  - users: add invite_code_id UUID nullable FK (one code per user, auditable)
  - New table: invite_codes
      code              UNIQUE string (e.g. "PATHWISE-2026-SPRING")
      tier_to_grant     user_tier   (the tier the user receives on redemption)
      bonus_credits     INTEGER     (credits added on redemption)
      max_uses          INTEGER     (0 = unlimited)
      uses_count        INTEGER     (running total)
      created_by        TEXT        (admin note)
      expires_at        TIMESTAMPTZ nullable
      is_active         BOOLEAN DEFAULT true
      created_at        TIMESTAMPTZ
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, UUID

from alembic import op

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Extend enums ──────────────────────────────────────────────────────────
    op.execute(sa.text("ALTER TYPE user_tier ADD VALUE IF NOT EXISTS 'pathwise'"))
    op.execute(sa.text("ALTER TYPE credit_action ADD VALUE IF NOT EXISTS 'invite_code_bonus'"))

    # ── invite_codes table ────────────────────────────────────────────────────
    op.create_table(
        "invite_codes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(80), nullable=False, unique=True),
        sa.Column(
            "tier_to_grant",
            ENUM(name="user_tier", create_type=False),
            nullable=False,
        ),
        sa.Column("bonus_credits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_uses", sa.Integer(), nullable=False, server_default="0"),  # 0 = unlimited
        sa.Column("uses_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_invite_codes_code", "invite_codes", ["code"])

    # ── users: add invite_code_id FK ──────────────────────────────────────────
    op.add_column(
        "users",
        sa.Column("invite_code_id", UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_users_invite_code_id",
        "users",
        "invite_codes",
        ["invite_code_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # ── users: lower default credits for new signups (10 vs old 40) ───────────
    # This only affects NEW rows. Existing users keep their current balance.
    op.alter_column(
        "users",
        "credits_remaining",
        server_default=sa.text("10"),
        existing_type=sa.Integer(),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "users",
        "credits_remaining",
        server_default=sa.text("40"),
        existing_type=sa.Integer(),
        existing_nullable=False,
    )
    op.drop_constraint("fk_users_invite_code_id", "users", type_="foreignkey")
    op.drop_column("users", "invite_code_id")
    op.drop_index("ix_invite_codes_code", "invite_codes")
    op.drop_table("invite_codes")
    # Note: removing enum values is not supported in PostgreSQL
