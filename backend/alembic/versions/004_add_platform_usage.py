"""Add platform_usage table for service usage tracking and limit alerting

Revision ID: 004
Revises: 003
Create Date: 2026-03-21
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "platform_usage",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("usage_date", sa.Date(), nullable=False),
        # Anthropic
        sa.Column("anthropic_tokens_in", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("anthropic_tokens_out", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("anthropic_requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("anthropic_cost_usd", sa.Float(), nullable=False, server_default="0"),
        # OpenAI
        sa.Column("openai_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("openai_requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("openai_cost_usd", sa.Float(), nullable=False, server_default="0"),
        # Cloudflare R2
        sa.Column("r2_class_a_ops", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("r2_class_b_ops", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("r2_bytes_stored", sa.BigInteger(), nullable=False, server_default="0"),
        # Clerk
        sa.Column("clerk_new_users", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("usage_date", name="uq_platform_usage_date"),
    )
    op.create_index("ix_platform_usage_date", "platform_usage", ["usage_date"])


def downgrade() -> None:
    op.drop_index("ix_platform_usage_date", "platform_usage")
    op.drop_table("platform_usage")
