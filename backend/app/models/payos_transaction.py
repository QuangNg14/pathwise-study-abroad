"""PayOS payment transaction model — tracks QR/wallet payments from Vietnamese users."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PayOSTransaction(Base):
    __tablename__ = "payos_transactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Nullable + ON DELETE SET NULL: the payment row survives account deletion
    # de-identified (accounting retention) instead of being cascaded away.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # PayOS order code (numeric string) used to correlate webhook -> checkout.
    order_code: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    # Amount in VND the user pays
    amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    # Credits to grant on successful payment
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    # Which plan the user selected
    plan_id: Mapped[str] = mapped_column(String, nullable=False)
    # pending → completed / expired
    status: Mapped[str] = mapped_column(String, default="pending", nullable=False)
    # PayOS payment link id (set after creating the payment request)
    payos_payment_link_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # PayOS transaction datetime string (set when webhook confirms payment)
    transaction_date: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
