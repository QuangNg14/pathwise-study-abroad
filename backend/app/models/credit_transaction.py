import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CreditAction(str, enum.Enum):
    # Credits in
    signup_bonus = "signup_bonus"
    pack_purchase = "pack_purchase"
    subscription_renewal = "subscription_renewal"
    admin_grant = "admin_grant"
    invite_code_bonus = "invite_code_bonus"  # bonus on invite code redemption
    # Credits out
    bullet_rewrite = "bullet_rewrite"
    ats_score = "ats_score"
    gap_analysis = "gap_analysis"
    section_optimize = "section_optimize"
    kb_suggestion = "kb_suggestion"
    suggest_content = "suggest_content"


# Credit cost per action (positive = consumed)
CREDIT_COSTS: dict[CreditAction, int] = {
    CreditAction.bullet_rewrite: 1,
    CreditAction.ats_score: 3,
    CreditAction.gap_analysis: 2,
    CreditAction.section_optimize: 2,
    CreditAction.kb_suggestion: 1,
    CreditAction.suggest_content: 1,
}


class CreditTransaction(Base):
    __tablename__ = "credit_transactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Nullable + ON DELETE SET NULL: the credit ledger survives account deletion
    # de-identified (accounting retention) instead of being cascaded away.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Positive = credits added; negative = credits consumed
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[CreditAction] = mapped_column(
        SAEnum(CreditAction, name="credit_action", create_type=False),
        nullable=False,
    )
    # Optional reference (e.g., Stripe session ID, resume ID)
    reference_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped["User | None"] = relationship("User", back_populates="credit_transactions")  # type: ignore[name-defined]  # noqa: F821
