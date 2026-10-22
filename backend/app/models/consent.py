import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ConsentPurpose(str, enum.Enum):
    ai_processing = "ai_processing"
    marketing_email = "marketing_email"
    cross_border_transfer = "cross_border_transfer"
    terms = "terms"
    talent_pool = "talent_pool"
    # Study-abroad purposes (Vietnam PDP Law 91/2025/QH15 requires one consent per purpose).
    journey_profile = "journey_profile"
    ai_document_feedback = "ai_document_feedback"
    guardian_link = "guardian_link"
    research_tools = "research_tools"


class UserConsent(Base):
    """One row per grant. Withdrawal stamps withdrawn_at; rows are never updated otherwise,
    so the table is the evidence trail (who, what purpose, which policy text, when)."""

    __tablename__ = "user_consents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(400), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
