import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.credit_transaction import CreditTransaction
    from app.models.resume import Resume
    from app.models.user_role import UserRole


class UserTier(str, enum.Enum):
    free = "free"
    pathwise = "pathwise"  # Pathwise mentorship students — more credits, gap-analysis unlocked
    pro = "pro"
    team = "team"
    max = "max"


# Tiers that get access to Pro-gated features (gap analysis, etc.)
PRO_TIERS = {UserTier.pathwise, UserTier.pro, UserTier.team, UserTier.max}

# Tiers bought through Stripe or PayOS; only these are downgraded when payment lapses.
PAID_TIERS = {UserTier.pro, UserTier.max}

# One-time welcome credits: enough to try every AI feature (resume parse and profile
# extraction, ATS score, rewrites, a full mock interview) before buying more.
WELCOME_CREDITS = 60

# Signup bonus credits per tier (Pathwise bonus handled via invite code)
SIGNUP_CREDITS: dict[UserTier, int] = {
    UserTier.free: WELCOME_CREDITS,
    UserTier.pathwise: WELCOME_CREDITS,  # pathwise bonus comes from invite code redemption (+30)
    UserTier.pro: WELCOME_CREDITS,
    UserTier.team: WELCOME_CREDITS,
    UserTier.max: WELCOME_CREDITS,
}


class CareerTrack(str, enum.Enum):
    swe_data = "swe_data"
    finance = "finance"
    undetected = "undetected"
    ai_work = "ai_work"
    undergrad_admissions = "undergrad_admissions"
    grad_admissions = "grad_admissions"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    clerk_id: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    tier: Mapped[UserTier] = mapped_column(
        SAEnum(UserTier, name="user_tier", create_type=False),
        default=UserTier.free,
        nullable=False,
    )
    stripe_customer_id: Mapped[str | None] = mapped_column(String, nullable=True)
    dodo_customer_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    # End of time-limited Pro access (PayOS one-time purchases); NULL means no expiry.
    tier_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    credits_remaining: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    # Pricing market the user chose (vn | us | other); NULL falls back to request headers.
    market: Mapped[str | None] = mapped_column(String(8), nullable=True)
    # Unlocks the full resume gallery + interview questions after a verified contribution.
    has_contributed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Legacy admin flag, still honored alongside ADMIN_EMAILS; new grants go through user_roles.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Set when user redeems an invite code (one code per user)
    invite_code_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invite_codes.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Contribution points (app.services.points keeps these in step with points_transactions).
    points_balance: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    points_lifetime: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    last_contribution_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    streak_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    last_active_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    pro_trial_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    referral_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    referred_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Linked Discord account (app.services.discord); the id is the join key for role sync.
    discord_user_id: Mapped[str | None] = mapped_column(String(32), nullable=True, unique=True)
    discord_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    discord_linked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    profile: Mapped[Optional["UserProfile"]] = relationship(
        "UserProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    resumes: Mapped[list["Resume"]] = relationship(
        "Resume",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        "CreditTransaction",
        back_populates="user",
        # No delete cascade: the ledger survives account deletion (see migration
        # 024 and AccountDeletionService._tombstone_ledger). passive_deletes lets
        # the DB's ON DELETE SET NULL detach the rows without the ORM loading them.
        passive_deletes=True,
        order_by="CreditTransaction.created_at.desc()",
    )
    roles: Mapped[list["UserRole"]] = relationship(
        "UserRole",
        foreign_keys="UserRole.user_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    full_name: Mapped[str | None] = mapped_column(String, nullable=True)
    current_role: Mapped[str | None] = mapped_column(String, nullable=True)
    years_experience: Mapped[int | None] = mapped_column(Integer, nullable=True)
    career_track: Mapped[CareerTrack] = mapped_column(
        SAEnum(CareerTrack, name="career_track", create_type=False),
        default=CareerTrack.undetected,
        nullable=False,
    )

    # JSONB lists — stored as Postgres JSONB, validated as lists by Pydantic schemas
    target_roles: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    target_companies: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    education: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    skills: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    background_summary: Mapped[str | None] = mapped_column(String, nullable=True)

    # Graduation year — used to compute year level (freshman/sophomore/junior/senior/masters).
    # E.g. May 2027 → Junior, May 2028 → Sophomore, May 2029 → Freshman.
    graduation_year: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # AI-extracted fields populated during resume upload pipeline
    extracted_experiences: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    inferred_strengths: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    inferred_gaps: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    # Onboarding wizard fields
    goals: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String, nullable=True)
    is_job_seeking: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    prep_context: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )

    user: Mapped["User"] = relationship("User", back_populates="profile")
