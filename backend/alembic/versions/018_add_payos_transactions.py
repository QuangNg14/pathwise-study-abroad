"""Create payos_transactions table

Revision: 018
Create Date: 2026-09-14

Tracks QR/wallet payments (MoMo/ZaloPay/VNPay/VietQR) from Vietnamese users via
PayOS. Mirrors the sepay_transactions table (013).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "018"
down_revision: str | None = "017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payos_transactions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("order_code", sa.String(), unique=True, nullable=False),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("payos_payment_link_id", sa.String(), nullable=True),
        sa.Column("transaction_date", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_payos_transactions_user_id", "payos_transactions", ["user_id"])
    op.create_index("ix_payos_transactions_order_code", "payos_transactions", ["order_code"])
    op.create_index("ix_payos_transactions_status", "payos_transactions", ["status"])


def downgrade() -> None:
    op.drop_table("payos_transactions")
