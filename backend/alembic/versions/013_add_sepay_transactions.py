"""Create sepay_transactions table

Revision: 013
Create Date: 2026-06-11

Tracks bank transfer payments from Vietnamese users via SePay.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "013"
down_revision: str | None = "012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sepay_transactions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("payment_code", sa.String(), unique=True, nullable=False),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("sepay_txn_id", sa.String(), nullable=True),
        sa.Column("transfer_content", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Indexes for common lookups
    op.create_index("ix_sepay_transactions_user_id", "sepay_transactions", ["user_id"])
    op.create_index("ix_sepay_transactions_payment_code", "sepay_transactions", ["payment_code"])
    op.create_index("ix_sepay_transactions_status", "sepay_transactions", ["status"])


def downgrade() -> None:
    op.drop_table("sepay_transactions")
