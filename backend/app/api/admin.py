"""
Admin API: usage visibility, invite codes, credits, roles and contribution review.

Every endpoint authenticates with the caller's Clerk session and checks role grants
(user_roles, plus legacy is_admin / ADMIN_EMAILS for admin). Contribution review is open
to content_moderator; everything else needs admin.

Endpoints:
  GET    /admin/usage                          current month totals + % of limits
  GET    /admin/usage/daily                    last N days of raw counters
  GET    /admin/retention?weeks=               actives, action reach, weekly signup cohorts
  GET    /admin/users?q=&role=&tier=&talent_pool=&limit=&offset=  paginated user list
  PATCH  /admin/users/{id}                     tier, legacy is_admin flag, credits (set or adjust)
  POST   /admin/users/{id}/roles               grant a role
  DELETE /admin/users/{id}/roles/{role}?scope= revoke a role
  PUT    /admin/users/{id}/tier                set a tier with an optional end date
  GET    /admin/abuse/bans                     active anti-scraping bans
  POST   /admin/abuse/bans                     ban ip:<addr> or user:<clerk_id>
  DELETE /admin/abuse/bans/{id}                lift a ban and reset its strikes
  GET    /admin/feedback?status=               feedback inbox (content_moderator)
  POST   /admin/feedback/{id}/status           mark feedback read / resolved
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import ColumnElement, delete, exists, func, or_, select, text, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.clerk import get_current_user, is_user_admin, require_role
from app.database import get_db
from app.models.abuse import AbuseBan
from app.models.consent import ConsentPurpose, UserConsent
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.feedback import Feedback, FeedbackStatus
from app.models.invite_code import InviteCode
from app.models.pillar import Pillar
from app.models.platform_usage import PlatformUsage
from app.models.user import User, UserProfile, UserTier
from app.models.user_role import Role, UserRole
from app.services import abuse, activity, discord, entitlements, points
from app.services.roles import (
    admin_emails,
    admin_sources,
    has_role,
    normalize_scope,
    role_details,
    role_summary,
)
from app.services.usage_service import UsageService

logger = logging.getLogger(__name__)
router = APIRouter()

_require_admin = require_role(Role.admin)
_require_content_moderator = require_role(Role.content_moderator)


@router.get("/usage", dependencies=[Depends(_require_admin)])
async def get_usage(db: AsyncSession = Depends(get_db)) -> dict:
    """
    Returns current-month usage totals for all external services, each with
    the configured limit and percentage consumed. Use this to spot approaching
    free-tier caps before you get charged.
    """
    return await UsageService(db).monthly_totals()


# ── Invite Code schemas ────────────────────────────────────────────────────────


class InviteCodeCreate(BaseModel):
    code: str  # e.g. "PATHWISE-2026-SPRING"
    tier_to_grant: UserTier = UserTier.pathwise
    bonus_credits: int = 30
    max_uses: int = 0  # 0 = unlimited
    created_by: str  # admin note, e.g. "Quang – Spring cohort 2026"
    expires_at: datetime | None = None  # None = never expires


class InviteCodeRead(BaseModel):
    id: str
    code: str
    tier_to_grant: str
    bonus_credits: int
    max_uses: int
    uses_count: int
    created_by: str
    expires_at: datetime | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class GrantCreditsRequest(BaseModel):
    user_email: str
    credits: int
    note: str = ""


# ── Invite Code endpoints ──────────────────────────────────────────────────────


@router.post("/invite-codes", response_model=InviteCodeRead, dependencies=[Depends(_require_admin)])
async def create_invite_code(
    body: InviteCodeCreate,
    db: AsyncSession = Depends(get_db),
) -> InviteCodeRead:
    """
    Create a new invite code.

    Typical Pathwise cohort setup:
      POST /admin/invite-codes
      {
        "code": "PATHWISE-2026-SPRING",
        "tier_to_grant": "pathwise",
        "bonus_credits": 30,
        "max_uses": 60,
        "created_by": "Quang – Spring 2026 cohort",
        "expires_at": "2026-09-01T00:00:00Z"
      }
    """
    code_upper = body.code.strip().upper()

    # Check uniqueness
    existing = await db.execute(select(InviteCode).where(InviteCode.code == code_upper))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"Code '{code_upper}' already exists.")

    invite = InviteCode(
        id=uuid.uuid4(),
        code=code_upper,
        tier_to_grant=body.tier_to_grant,
        bonus_credits=body.bonus_credits,
        max_uses=body.max_uses,
        created_by=body.created_by,
        expires_at=body.expires_at,
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)

    return InviteCodeRead(
        id=str(invite.id),
        code=invite.code,
        tier_to_grant=invite.tier_to_grant.value,
        bonus_credits=invite.bonus_credits,
        max_uses=invite.max_uses,
        uses_count=invite.uses_count,
        created_by=invite.created_by,
        expires_at=invite.expires_at,
        is_active=invite.is_active,
        created_at=invite.created_at,
    )


@router.get("/invite-codes", dependencies=[Depends(_require_admin)])
async def list_invite_codes(db: AsyncSession = Depends(get_db)) -> list[dict]:
    """List all invite codes with current usage stats."""
    result = await db.execute(select(InviteCode).order_by(InviteCode.created_at.desc()))
    codes = result.scalars().all()
    return [
        {
            "id": str(c.id),
            "code": c.code,
            "tier_to_grant": c.tier_to_grant.value,
            "bonus_credits": c.bonus_credits,
            "max_uses": c.max_uses,
            "uses_count": c.uses_count,
            "remaining": (c.max_uses - c.uses_count) if c.max_uses > 0 else "unlimited",
            "created_by": c.created_by,
            "expires_at": c.expires_at.isoformat() if c.expires_at else None,
            "is_active": c.is_active,
            "created_at": c.created_at.isoformat(),
        }
        for c in codes
    ]


@router.patch("/invite-codes/{code_id}/deactivate", dependencies=[Depends(_require_admin)])
async def deactivate_invite_code(
    code_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Deactivate a code so it can no longer be redeemed (does not affect existing users)."""
    result = await db.execute(select(InviteCode).where(InviteCode.id == uuid.UUID(code_id)))
    invite = result.scalar_one_or_none()
    if not invite:
        raise HTTPException(status_code=404, detail="Invite code not found.")
    invite.is_active = False
    await db.commit()
    return {"message": f"Code '{invite.code}' deactivated.", "uses_count": invite.uses_count}


@router.post("/users/grant-credits", dependencies=[Depends(_require_admin)])
async def grant_credits(
    body: GrantCreditsRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Manually grant credits to a user by email.

    Use this for:
      - Pathwise monthly refreshes (until a cron job is set up)
      - Compensating users for bugs
      - Promotional grants
    """
    result = await db.execute(select(User).where(User.email == body.user_email))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=404, detail=f"No user found with email {body.user_email!r}."
        )

    await db.execute(
        update(User)
        .where(User.id == user.id)
        .values(credits_remaining=User.credits_remaining + body.credits)
    )
    db.add(
        CreditTransaction(
            user_id=user.id,
            delta=body.credits,
            action=CreditAction.admin_grant,
            reference_id=body.note or None,
        )
    )
    await db.commit()
    await db.refresh(user)

    return {
        "message": f"Granted {body.credits} credits to {body.user_email}.",
        "credits_remaining": user.credits_remaining,
    }


@router.get("/usage/daily", dependencies=[Depends(_require_admin)])
async def get_daily_usage(
    days: int = 30,
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """
    Raw daily counters for the last `days` calendar days (max 90).
    Useful for spotting traffic spikes or unusual usage patterns.
    """
    days = min(days, 90)
    since = date.today() - timedelta(days=days)
    result = await db.execute(
        select(PlatformUsage)
        .where(PlatformUsage.usage_date >= since)
        .order_by(PlatformUsage.usage_date.desc())
    )
    rows = result.scalars().all()
    return [
        {
            "date": str(r.usage_date),
            "anthropic": {
                "tokens_in": r.anthropic_tokens_in,
                "tokens_out": r.anthropic_tokens_out,
                "requests": r.anthropic_requests,
                "cost_usd": round(r.anthropic_cost_usd, 4),
            },
            "openai": {
                "tokens": r.openai_tokens,
                "requests": r.openai_requests,
                "cost_usd": round(r.openai_cost_usd, 6),
            },
            "r2": {
                "class_a_ops": r.r2_class_a_ops,
                "class_b_ops": r.r2_class_b_ops,
                "bytes_stored": r.r2_bytes_stored,
            },
            "clerk": {
                "new_users": r.clerk_new_users,
            },
        }
        for r in rows
    ]


@router.get("/retention", dependencies=[Depends(_require_admin)])
async def get_retention(
    weeks: int = Query(8, ge=1, le=26), db: AsyncSession = Depends(get_db)
) -> dict:
    """Daily, weekly and monthly actives, 30-day action reach, signup cohorts (no staff)."""
    return await activity.retention_summary(db, weeks)


# ── Contribution review (content_moderator) ─────────────────────────────────────


@router.get("/me")
async def admin_me(user: User = Depends(get_current_user)) -> dict:
    """The caller's admin/moderator standing (used to show/hide the admin UI)."""
    return {
        "is_admin": is_user_admin(user),
        "can_review_contributions": has_role(user, Role.content_moderator),
        "roles": role_summary(user),
        "email": user.email,
    }


@router.get("/contributions")
async def list_contributions(
    kind: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _moderator: User = Depends(_require_content_moderator),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """List all crowdsourced contributions with submitter email + stored AI evaluation."""
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    conditions = []
    params: dict = {"limit": limit, "offset": offset}
    if kind:
        conditions.append("c.kind = :kind")
        params["kind"] = kind
    if status:
        conditions.append("c.status = :status")
        params["status"] = status
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    total_row = (
        await db.execute(text(f"SELECT COUNT(*) FROM resume_contributions c {where}"), params)
    ).fetchone()
    assert total_row is not None
    total = total_row[0]

    rows = (
        await db.execute(
            text(
                f"""
            SELECT c.id, c.user_id, u.email, c.kind, c.claimed_name, c.claimed_company,
                   c.resume_key, c.screenshot_key, c.status, c.verification, c.created_at,
                   u.has_contributed
            FROM resume_contributions c
            LEFT JOIN users u ON u.id = c.user_id
            {where}
            ORDER BY c.created_at DESC
            LIMIT :limit OFFSET :offset
            """
            ),
            params,
        )
    ).fetchall()

    items = []
    for r in rows:
        ver = r[9] if isinstance(r[9], dict) else {}
        items.append(
            {
                "id": str(r[0]),
                "user_id": str(r[1]) if r[1] else None,
                "submitter_email": r[2],
                "kind": r[3],
                "claimed_name": r[4],
                "claimed_company": r[5],
                "has_resume_file": bool(r[6]),
                "has_screenshot": bool(r[7]),
                "status": r[8],
                "ai_verified": bool(ver.get("verified")),
                "ai_reasons": ver.get("reasons", []),
                "ai_extracted": ver.get("extracted"),
                "submitted_questions": ver.get("submitted_questions"),
                "role": ver.get("role"),
                "matched_company": ver.get("matched_company"),
                "created_at": r[10].isoformat() if r[10] else None,
                "submitter_unlocked": bool(r[11]),
            }
        )

    counts_rows = (
        await db.execute(text("SELECT status, COUNT(*) FROM resume_contributions GROUP BY status"))
    ).fetchall()
    counts = {row[0]: row[1] for row in counts_rows}

    return {"total": total, "limit": limit, "offset": offset, "items": items, "counts": counts}


class ContributionReviewBody(BaseModel):
    action: str  # "approve" | "reject"


@router.post("/contributions/{contribution_id}/review")
async def review_contribution(
    contribution_id: str,
    body: ContributionReviewBody,
    _moderator: User = Depends(_require_content_moderator),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Approve or reject a contribution. Approving unlocks the submitter."""
    action = body.action.lower().strip()
    if action not in ("approve", "reject"):
        raise HTTPException(400, "action must be 'approve' or 'reject'")

    row = (
        await db.execute(
            text("SELECT id, user_id FROM resume_contributions WHERE id = :id"),
            {"id": contribution_id},
        )
    ).fetchone()
    if not row:
        raise HTTPException(404, "Contribution not found")

    new_status = "approved" if action == "approve" else "rejected"
    await db.execute(
        text("UPDATE resume_contributions SET status = :s WHERE id = :id"),
        {"s": new_status, "id": contribution_id},
    )
    if action == "approve" and row[1]:
        await db.execute(
            text("UPDATE users SET has_contributed = true WHERE id = :uid"),
            {"uid": str(row[1])},
        )
    if row[1]:
        await _contribution_points(db, contribution_id, row[1], action)
    await points.resolve_reviews(db, "contribution", contribution_id, action)
    await db.commit()
    return {"id": contribution_id, "status": new_status}


async def _contribution_points(
    db: AsyncSession, contribution_id: str, user_id: object, action: str
) -> None:
    """Award approved contributions; a later rejection reverses the award with a penalty."""
    detail = (
        await db.execute(
            text(
                "SELECT kind, claimed_company, verification FROM resume_contributions "
                "WHERE id = :id"
            ),
            {"id": contribution_id},
        )
    ).first()
    if detail is None or not isinstance(detail[0], str):
        return
    kind, company, verification = detail[0], detail[1], detail[2]
    verification = verification if isinstance(verification, dict) else {}
    if action == "approve":
        await points.award_contribution(
            db, contribution_id, str(user_id), kind, company, verification
        )
    else:
        await points.clawback_contribution(db, contribution_id, str(user_id), kind, verification)


# ── Role management (admin only) ─────────────────────────────────────────────


class RoleGrantBody(BaseModel):
    role: Role
    scope: str = Field("", max_length=80)


def _profile_name(user: User) -> str | None:
    if "profile" in sa_inspect(user).unloaded or user.profile is None:
        return None
    return user.profile.full_name or None


def _user_summary(user: User, *, banned: bool = False) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "name": _profile_name(user),
        "tier": user.tier.value,
        "tier_expires_at": user.tier_expires_at.isoformat() if user.tier_expires_at else None,
        "access_level": entitlements.level_for(user).name,
        "credits_remaining": int(user.credits_remaining or 0),
        "points_lifetime": int(user.points_lifetime or 0),
        "has_contributed": bool(user.has_contributed),
        "is_admin": bool(user.is_admin),
        "banned": banned,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "roles": role_details(user),
    }


def _like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def _banned_subjects(db: AsyncSession, users: list[User]) -> set[str]:
    """Subjects (``user:<clerk_id>``) of the given users that are banned right now."""
    subjects = [f"user:{u.clerk_id}" for u in users if u.clerk_id]
    if not subjects:
        return set()
    rows = await db.execute(
        select(AbuseBan.subject).where(
            AbuseBan.subject.in_(subjects),
            or_(AbuseBan.permanent.is_(True), AbuseBan.banned_until > datetime.now(UTC)),
        )
    )
    return set(rows.scalars().all())


def _role_filter(role: Role) -> ColumnElement[bool]:
    granted = select(UserRole.id).where(UserRole.user_id == User.id, UserRole.role == role.value)
    if role != Role.admin:
        return exists(granted)
    clauses = [exists(granted.where(UserRole.scope == "")), User.is_admin.is_(True)]
    if env := admin_emails():
        clauses.append(func.lower(User.email).in_(sorted(env)))
    return or_(*clauses)


@router.get("/users")
async def list_users(
    q: str | None = Query(None, max_length=320, description="Email or name substring"),
    email: str | None = Query(None, max_length=320, description="Deprecated alias of q"),
    role: Role | None = None,
    tier: UserTier | None = None,
    talent_pool: bool = Query(False, description="Only users with an active talent_pool consent"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Newest users first, optionally filtered by email/name substring, explicit role, tier
    or an active talent-pool opt-in.

    The admin role filter also matches legacy admins (users.is_admin and ADMIN_EMAILS).
    """
    conditions = []
    term = (q or email or "").strip().lower()
    if term:
        pattern = _like_pattern(term)
        conditions.append(
            or_(
                User.email.ilike(pattern, escape="\\"),
                UserProfile.full_name.ilike(pattern, escape="\\"),
            )
        )
    if role is not None:
        conditions.append(_role_filter(role))
    if tier is not None:
        conditions.append(User.tier == tier)
    if talent_pool:
        conditions.append(
            exists(
                select(UserConsent.id).where(
                    UserConsent.user_id == User.id,
                    UserConsent.purpose == ConsentPurpose.talent_pool.value,
                    UserConsent.granted.is_(True),
                    UserConsent.withdrawn_at.is_(None),
                )
            )
        )

    joined = UserProfile.user_id == User.id
    total = (
        await db.execute(
            select(func.count(User.id))
            .select_from(User)
            .outerjoin(UserProfile, joined)
            .where(*conditions)
        )
    ).scalar_one()
    users = list(
        (
            await db.execute(
                select(User)
                .outerjoin(UserProfile, joined)
                .options(selectinload(User.roles), selectinload(User.profile))
                .where(*conditions)
                .order_by(User.created_at.desc(), User.id)
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    banned = await _banned_subjects(db, users)
    return {
        "items": [_user_summary(u, banned=f"user:{u.clerk_id}" in banned) for u in users],
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
    }


@router.post("/users/{user_id}/roles")
async def grant_role(
    user_id: uuid.UUID,
    body: RoleGrantBody,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Grant a role (idempotent). Only pillar_expert can be scoped, and only to a known pillar."""
    scope = normalize_scope(body.scope)
    if body.role == Role.admin and scope:
        raise HTTPException(400, "The admin role cannot be scoped.")
    if scope and body.role != Role.pillar_expert:
        raise HTTPException(400, "Only the pillar_expert role can be scoped.")
    target = await db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if scope and await db.get(Pillar, scope) is None:
        raise HTTPException(400, f"Unknown pillar {scope!r}.")
    await db.execute(
        pg_insert(UserRole)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            role=body.role.value,
            scope=scope,
            granted_by=admin.id,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "role", "scope"])
    )
    await db.commit()
    discord.schedule_sync(user_id)
    logger.info(
        "admin=%s granted role=%s scope=%r to user=%s", admin.id, body.role.value, scope, user_id
    )
    return {"user_id": str(user_id), "role": body.role.value, "scope": scope, "granted": True}


_LAST_ADMIN_ACCESS = "You cannot remove your own last admin access."


@router.delete("/users/{user_id}/roles/{role}")
async def revoke_role(
    user_id: uuid.UUID,
    role: Role,
    scope: str = Query("", max_length=80),
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Revoke one grant (exact role and scope). Admins cannot drop their last admin source."""
    scope = normalize_scope(scope)
    if role == Role.admin and not scope and user_id == admin.id:
        # Same row lock as PATCH so a concurrent is_admin=false cannot pass the guard too.
        me = await _load_target(db, user_id, lock=True)
        if not admin_sources(me) - {"grant"}:
            raise HTTPException(400, _LAST_ADMIN_ACCESS)
    result = await db.execute(
        delete(UserRole).where(
            UserRole.user_id == user_id, UserRole.role == role.value, UserRole.scope == scope
        )
    )
    if not getattr(result, "rowcount", 0):
        raise HTTPException(404, "Role grant not found")
    await db.commit()
    discord.schedule_sync(user_id)
    logger.info(
        "admin=%s revoked role=%s scope=%r from user=%s", admin.id, role.value, scope, user_id
    )
    return {"user_id": str(user_id), "role": role.value, "scope": scope, "revoked": True}


def _check_future_expiry(expires_at: datetime | None) -> None:
    if expires_at is not None:
        if expires_at.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        if expires_at <= datetime.now(UTC):
            raise ValueError("expires_at must be in the future")


class TierBody(BaseModel):
    tier: UserTier
    # Only meaningful for pro/max (lazily downgraded to free once past); None means no end date.
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def _future_expiry(self) -> "TierBody":
        _check_future_expiry(self.expires_at)
        return self


def _apply_tier(target: User, tier: UserTier, expires_at: datetime | None) -> str:
    previous = target.tier.value
    target.tier = tier
    target.tier_expires_at = expires_at if tier != UserTier.free else None
    return previous


async def _load_target(db: AsyncSession, user_id: uuid.UUID, *, lock: bool = False) -> User:
    stmt = (
        select(User)
        .options(selectinload(User.roles), selectinload(User.profile))
        .where(User.id == user_id)
    )
    if lock:
        # The caller may already hold this user in the session; refresh it under the lock.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    target = (await db.execute(stmt)).scalar_one_or_none()
    if target is None:
        raise HTTPException(404, "User not found")
    return target


@router.put("/users/{user_id}/tier")
async def set_user_tier(
    user_id: uuid.UUID,
    body: TierBody,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Set a user's tier (comp access or correction). Paid subscriptions still sync from billing."""
    # Locked reload: an admin editing their own row would otherwise reuse the request's
    # staff Max override, and an unchanged-looking assignment would never be written.
    target = await _load_target(db, user_id, lock=True)
    previous = _apply_tier(target, body.tier, body.expires_at)
    await db.commit()
    logger.info(
        "admin=%s set tier user=%s %s -> %s expires_at=%s",
        admin.id,
        user_id,
        previous,
        body.tier.value,
        target.tier_expires_at,
    )
    return _user_summary(target)


class UserPatch(BaseModel):
    tier: UserTier | None = None
    # Only with ``tier``; None means no end date.
    tier_expires_at: datetime | None = None
    # Legacy users.is_admin flag; new admin grants should prefer the admin role.
    is_admin: bool | None = None
    # Absolute balance, or a signed adjustment; at most one of the two.
    credits: int | None = Field(None, ge=0, le=1_000_000)
    credits_delta: int | None = Field(None, ge=-1_000_000, le=1_000_000)
    note: str = Field("", max_length=200)

    @model_validator(mode="after")
    def _consistent(self) -> "UserPatch":
        if self.credits is not None and self.credits_delta is not None:
            raise ValueError("set at most one of credits or credits_delta")
        if self.tier_expires_at is not None and self.tier is None:
            raise ValueError("tier_expires_at requires tier")
        if all(v is None for v in (self.tier, self.is_admin, self.credits, self.credits_delta)):
            raise ValueError("nothing to update")
        _check_future_expiry(self.tier_expires_at)
        return self


@router.patch("/users/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    body: UserPatch,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Change a user's tier, legacy admin flag and/or credits in one audited write.

    Credit changes are recorded as an ``admin_grant`` CreditTransaction with the signed delta.
    """
    target = await _load_target(db, user_id, lock=True)
    changes: list[str] = []

    if body.is_admin is not None and body.is_admin != target.is_admin:
        if not body.is_admin and target.id == admin.id and not admin_sources(target) - {"is_admin"}:
            raise HTTPException(400, _LAST_ADMIN_ACCESS)
        target.is_admin = body.is_admin
        changes.append(f"is_admin={body.is_admin}")

    if body.tier is not None:
        previous = _apply_tier(target, body.tier, body.tier_expires_at)
        changes.append(f"tier {previous}->{body.tier.value} expires_at={target.tier_expires_at}")

    current = int(target.credits_remaining or 0)
    delta = body.credits - current if body.credits is not None else body.credits_delta or 0
    if delta:
        if current + delta < 0:
            raise HTTPException(400, f"Credits cannot go below zero (balance is {current}).")
        target.credits_remaining = current + delta
        db.add(
            CreditTransaction(
                user_id=target.id,
                delta=delta,
                action=CreditAction.admin_grant,
                reference_id=body.note or None,
            )
        )
        changes.append(f"credits {current}->{current + delta}")

    banned = await _banned_subjects(db, [target])
    await db.commit()
    if body.tier is not None or body.is_admin is not None:
        discord.schedule_sync(target.id)
    logger.info("admin=%s updated user=%s %s", admin.id, user_id, "; ".join(changes) or "no-op")
    return _user_summary(target, banned=bool(banned))


# ── Anti-scraping bans ────────────────────────────────────────────────────────


class BanCreate(BaseModel):
    subject: str = Field(min_length=4, max_length=200)
    reason: str = Field(min_length=1, max_length=200)
    duration_minutes: int | None = Field(default=None, ge=1, le=525_600)
    permanent: bool = False

    @model_validator(mode="after")
    def _one_duration(self) -> "BanCreate":
        if self.permanent == (self.duration_minutes is not None):
            raise ValueError("set exactly one of duration_minutes or permanent")
        return self


def _ban_summary(row: AbuseBan) -> dict:
    return {
        "id": str(row.id),
        "subject": row.subject,
        "reason": row.reason,
        "strikes": row.strikes,
        "banned_until": row.banned_until.isoformat() if row.banned_until else None,
        "permanent": row.permanent,
        "last_path": row.last_path,
        "last_user_agent": row.last_user_agent,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("/abuse/bans", dependencies=[Depends(_require_admin)])
async def list_abuse_bans(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Active bans (temporary and permanent), most recently changed first."""
    result = await db.execute(
        select(AbuseBan)
        .where(or_(AbuseBan.permanent.is_(True), AbuseBan.banned_until > datetime.now(UTC)))
        .order_by(AbuseBan.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_ban_summary(row) for row in result.scalars().all()]


@router.post("/abuse/bans", status_code=201)
async def create_abuse_ban(
    body: BanCreate,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Ban a subject now; an existing row keeps its strike count."""
    try:
        subject = abuse.normalize_subject(body.subject)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row = (
        await db.execute(select(AbuseBan).where(AbuseBan.subject == subject))
    ).scalar_one_or_none()
    if row is None:
        row = AbuseBan(subject=subject, strikes=0)
        db.add(row)
    row.reason = body.reason
    row.permanent = body.permanent
    row.banned_until = (
        None
        if body.duration_minutes is None
        else datetime.now(UTC) + timedelta(minutes=body.duration_minutes)
    )
    await db.commit()
    abuse.guard.remember_ban(abuse.BanRecord(subject, row.banned_until, row.permanent))
    logger.warning(
        "abuse.admin_ban admin=%s subject=%s permanent=%s",
        admin.id,
        abuse.subject_tag(subject),
        row.permanent,
    )
    return _ban_summary(row)


@router.delete("/abuse/bans/{ban_id}")
async def delete_abuse_ban(
    ban_id: uuid.UUID,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Lift a ban (including permanent ones) and reset the subject's escalation ladder."""
    row = await db.get(AbuseBan, ban_id)
    if row is None:
        raise HTTPException(404, "Ban not found")
    row.banned_until = None
    row.permanent = False
    row.strikes = 0
    await db.commit()
    abuse.guard.forget_ban(row.subject)
    logger.warning(
        "abuse.admin_unban admin=%s subject=%s", admin.id, abuse.subject_tag(row.subject)
    )
    return {"id": str(ban_id), "subject": row.subject, "unbanned": True}


# ── Feedback inbox ────────────────────────────────────────────────────────────


class FeedbackStatusBody(BaseModel):
    status: FeedbackStatus


def _feedback_summary(row: Feedback) -> dict:
    return {
        "id": str(row.id),
        "user_id": str(row.user_id) if row.user_id else None,
        "email": row.email,
        "category": row.category,
        "message": row.message,
        "page_url": row.page_url,
        "locale": row.locale,
        "user_agent": row.user_agent,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/feedback", dependencies=[Depends(_require_content_moderator)])
async def list_feedback(
    status: FeedbackStatus | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Newest first, optionally one status; ``counts`` covers every status."""
    stmt = select(Feedback).order_by(Feedback.created_at.desc(), Feedback.id)
    if status is not None:
        stmt = stmt.where(Feedback.status == status.value)
    items = (await db.execute(stmt.limit(limit).offset(offset))).scalars().all()
    counted = await db.execute(select(Feedback.status, func.count()).group_by(Feedback.status))
    counts = {s.value: 0 for s in FeedbackStatus}
    counts.update({row[0]: int(row[1]) for row in counted.all()})
    return {"items": [_feedback_summary(row) for row in items], "counts": counts}


@router.post("/feedback/{feedback_id}/status")
async def set_feedback_status(
    feedback_id: uuid.UUID,
    body: FeedbackStatusBody,
    _moderator: User = Depends(_require_content_moderator),
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await db.get(Feedback, feedback_id)
    if row is None:
        raise HTTPException(404, "Feedback not found")
    row.status = body.status.value
    await db.commit()
    return {"id": str(feedback_id), "status": row.status}
