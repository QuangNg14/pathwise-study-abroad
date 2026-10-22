import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.user import UserTier


class InviteCode(Base):
    """
    Invite codes for privileged tier access (e.g. Pathwise mentorship students).

    Flow:
      1. Admin creates a code via POST /admin/invite-codes.
         Example: code="PATHWISE-2026-SPRING", tier_to_grant=pathwise,
                  bonus_credits=30, max_uses=60, expires_at=2026-09-01
      2. Student enters the code in their profile settings.
      3. POST /profile/redeem-code validates and applies:
           - Upgrades user.tier to tier_to_grant
           - Grants bonus_credits via CreditTransaction(action=invite_code_bonus)
           - Sets user.invite_code_id = this code's id (one-per-user lock)
           - Increments uses_count
    """

    __tablename__ = "invite_codes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The code string users enter — uppercase, e.g. "PATHWISE-2026-SPRING"
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    # Tier the user receives on redemption
    tier_to_grant: Mapped[UserTier] = mapped_column(
        SAEnum(UserTier, name="user_tier", create_type=False), nullable=False
    )
    # Extra credits granted on redemption (stacks with signup bonus)
    bonus_credits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Max redemptions allowed. 0 = unlimited.
    max_uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Running count of redemptions
    uses_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Admin note identifying who created this code and for which cohort
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    # Optional expiry — None means the code never expires
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
