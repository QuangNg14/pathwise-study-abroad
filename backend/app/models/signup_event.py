import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SignupEvent(Base):
    """One row per new account, for signup velocity checks (app.services.signup_guard)."""

    __tablename__ = "signup_events"
    __table_args__ = (
        Index("ix_signup_events_ip_hash_created_at", "ip_hash", "created_at"),
        Index("ix_signup_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Keyed hash of the client IP (app.services.consents.hash_ip); the address is not stored.
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Why the welcome credits were withheld ("ip_velocity", "disposable_email"), else NULL.
    flagged_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
