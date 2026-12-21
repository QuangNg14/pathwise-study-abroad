"""
Clerk JWT authentication middleware.

Flow:
  1. Client sends: Authorization: Bearer <session_token>
  2. We verify the JWT against Clerk's JWKS endpoint (RS256, cached in-process),
     then check `iss` against the Clerk issuer and `azp` against the allowed origins.
  3. On verification success we look the User up by `sub` (clerk_id). An unknown clerk_id
     is relinked to the row with the same email claim, or a new row is created.
  4. JWKS cache is invalidated and retried once on PyJWTError to handle key rotation.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.config import get_settings
from app.database import get_db
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import PAID_TIERS, PRO_TIERS, SIGNUP_CREDITS, User, UserTier
from app.models.user_role import Role
from app.services import activity, analytics, discord
from app.services.consents import ensure_signup_consents
from app.services.roles import bypasses_limits, has_role
from app.services.signup_guard import assess_signup, record_signup
from app.utils.client_ip import client_ip

logger = logging.getLogger(__name__)
settings = get_settings()

_security = HTTPBearer()

# Module-level JWKS cache. Invalidated on rotation (see _verify_token).
_jwks_cache: dict | None = None


async def _fetch_jwks() -> dict:
    global _jwks_cache
    if _jwks_cache is None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(settings.clerk_jwks_url)
            resp.raise_for_status()
            _jwks_cache = resp.json()
        logger.debug("JWKS cache populated from %s", settings.clerk_jwks_url)
    return _jwks_cache


def _invalidate_jwks_cache() -> None:
    global _jwks_cache
    _jwks_cache = None
    logger.debug("JWKS cache invalidated")


def _decode(token: str, jwks: dict) -> dict:
    kid = jwt.get_unverified_header(token).get("kid")
    for key in jwt.PyJWKSet.from_dict(jwks).keys:
        if kid is not None and key.key_id != kid:
            continue
        try:
            return jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=settings.clerk_expected_issuer,
                # Matches Clerk SDK clock-skew tolerance; PyJWT rejects a future iat.
                leeway=5,
            )
        except jwt.InvalidSignatureError:
            continue
    raise jwt.InvalidSignatureError("No JWKS key verified the token")


def _check_authorized_party(payload: dict) -> None:
    # Clerk sets azp to the requesting origin; absent on some machine tokens.
    azp = payload.get("azp")
    if azp is not None and azp.rstrip("/") not in settings.clerk_expected_authorized_parties:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


async def _verify_token(token: str) -> dict:
    """Verify a Clerk JWT and return its payload. Retries once on key rotation."""
    if not settings.clerk_expected_issuer:
        logger.error("Clerk issuer unknown: set CLERK_ISSUER or a Frontend API CLERK_JWKS_URL")
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    try:
        jwks = await _fetch_jwks()
        payload = _decode(token, jwks)
    except jwt.PyJWTError:
        # Key may have rotated; clear cache and retry once before failing
        _invalidate_jwks_cache()
        try:
            jwks = await _fetch_jwks()
            payload = _decode(token, jwks)
        except jwt.PyJWTError as exc:
            raise HTTPException(status_code=401, detail="Invalid or expired token") from exc
    _check_authorized_party(payload)
    return payload


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Security(_security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    FastAPI dependency: verifies the Clerk JWT and returns the authenticated User.
    Creates the User row on first sign-in (Clerk is the source of truth for identity).

    In development mode, a ``Bearer dev`` token bypasses Clerk JWT verification
    and returns a seeded dev user (auto-created on first use).
    """
    # ── Dev-mode bypass ──────────────────────────────────────────────────────
    if settings.is_development and credentials.credentials == "dev":
        return await _get_or_create_dev_user(db)

    payload = await _verify_token(credentials.credentials)

    clerk_id: str | None = payload.get("sub")
    if not clerk_id:
        raise HTTPException(status_code=401, detail="Token missing subject claim")

    user = await _select_user(db, User.clerk_id == clerk_id)

    if not user:
        email = (payload.get("email") or "").strip()
        if not email:
            # users.email is unique, so a blank email would let only one account ever sign up.
            logger.error(
                "Session token has no email claim clerk_id=%s; add "
                '{"email": "{{user.primary_email_address}}", '
                '"email_verified": "{{user.email_verified}}"} to the Clerk session token',
                clerk_id,
            )
            raise HTTPException(status_code=401, detail="Session token missing email claim")
        # Email decides account relinking and ADMIN_EMAILS access, so it must be proven.
        if str(payload.get("email_verified")).lower() == "false":
            logger.warning("Rejected unverified email for clerk_id=%s", clerk_id)
            raise HTTPException(status_code=401, detail="Verify your email address, then sign in.")
        user = await _link_or_create_user(db, clerk_id, email, client_ip(request))

    await _expire_tier_if_due(user, db)
    _apply_staff_tier(user)
    await activity.record(user.id, "visit")
    return user


async def _select_user(db: AsyncSession, *where: ColumnElement[bool]) -> User | None:
    result = await db.execute(
        select(User).options(selectinload(User.profile), selectinload(User.roles)).where(*where)
    )
    return result.scalar_one_or_none()


async def _link_or_create_user(
    db: AsyncSession, clerk_id: str, email: str, ip: str | None = None
) -> User:
    """Attach a new Clerk identity to its account, keyed by the Clerk-verified primary email.

    An existing row with the same email belongs to the same person under an earlier Clerk
    instance (development to production cut-over), so it is relinked instead of duplicated.
    """
    existing = await _select_user(db, func.lower(User.email) == email.lower())
    if existing:
        logger.info(
            "Relinking user=%s from clerk_id=%s to clerk_id=%s",
            existing.id,
            existing.clerk_id,
            clerk_id,
        )
        existing.clerk_id = clerk_id
        await db.commit()
        return existing

    flagged_reason = await assess_signup(db, email, ip)
    signup_bonus = 0 if flagged_reason else SIGNUP_CREDITS[UserTier.free]
    user = User(clerk_id=clerk_id, email=email, credits_remaining=signup_bonus)
    try:
        db.add(user)
        await db.flush()  # get user.id before writing the transaction

        # Audit trail: write a signup_bonus CreditTransaction for the initial credits
        if signup_bonus:
            db.add(
                CreditTransaction(
                    user_id=user.id,
                    delta=signup_bonus,
                    action=CreditAction.signup_bonus,
                )
            )
        await record_signup(db, user, ip, flagged_reason)
        await db.commit()
    except IntegrityError:
        # A concurrent first request for the same identity created the row first.
        await db.rollback()
        winner = await _select_user(db, User.clerk_id == clerk_id)
        if winner is None:
            raise
        return winner

    await db.refresh(user)
    logger.info("First sign-in: created user clerk_id=%s credits=%d", clerk_id, signup_bonus)
    if flagged_reason:
        logger.warning(
            "Signup flagged (%s): welcome credits withheld for user=%s", flagged_reason, user.id
        )
    analytics.capture(clerk_id, "signup")
    # Track new signup for Clerk MAU monitoring
    try:
        from app.services.usage_service import UsageService

        await UsageService(db).track_new_user()
    except Exception:
        logger.warning("Failed to track new user signup", exc_info=True)
    return user


async def _expire_tier_if_due(user: User, db: AsyncSession) -> None:
    """Lazily downgrade time-limited Pro/Max access (PayOS purchases) once it has lapsed."""
    expires_at = user.tier_expires_at
    if user.tier in PAID_TIERS and expires_at is not None and expires_at <= datetime.now(UTC):
        user.tier = UserTier.free
        user.tier_expires_at = None
        await db.commit()
        discord.schedule_sync(user.id)
        logger.info("Paid access expired for user=%s, downgraded to free", user.id)


def _apply_staff_tier(user: User) -> None:
    """Admins and moderators act as non-expiring Max for this request, so every tier check
    passes. The value is set as already persisted, so it is never written back: the stored
    tier keeps tracking purchases and cancellations, and losing the staff role ends it."""
    if bypasses_limits(user):
        set_committed_value(user, "tier", UserTier.max)
        set_committed_value(user, "tier_expires_at", None)


async def _get_or_create_dev_user(db: AsyncSession) -> User:
    """Return (or create) a seeded dev user so local dev skips Clerk auth."""
    dev_clerk_id = "dev_user_clerk_id"
    dev_email = "dev@hireready.local"

    result = await db.execute(
        select(User)
        .options(selectinload(User.profile), selectinload(User.roles))
        .where(User.clerk_id == dev_clerk_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        signup_bonus = SIGNUP_CREDITS[UserTier.free]
        user = User(
            clerk_id=dev_clerk_id,
            email=dev_email,
            credits_remaining=signup_bonus,
            tier=UserTier.pathwise,  # dev user always gets full access
            is_admin=True,  # dev user can use the admin review page locally
        )
        db.add(user)
        await db.flush()  # get user.id before committing
        db.add(
            CreditTransaction(
                user_id=user.id,
                delta=signup_bonus,
                action=CreditAction.signup_bonus,
            )
        )
        await db.commit()
        await db.refresh(user)
        logger.info("Created dev user clerk_id=%s credits=%d", dev_clerk_id, signup_bonus)
    elif user.tier != UserTier.pathwise or not user.is_admin:
        # Ensure existing dev user always has pathwise tier + admin
        user.tier = UserTier.pathwise
        user.is_admin = True
        await db.commit()

    return user


def is_user_admin(user: User) -> bool:
    """True for a global admin role grant or a legacy admin (is_admin column, ADMIN_EMAILS)."""
    return has_role(user, Role.admin)


async def require_admin(
    user: User = Depends(get_current_user),
) -> User:
    """Dependency: gate admin-only endpoints (contribution review)."""
    if not is_user_admin(user):
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def require_role(
    *roles: Role | str, scope_param: str | None = None
) -> Callable[..., Awaitable[User]]:
    """Dependency factory: admit users holding any of ``roles`` (admin always passes).

    With ``scope_param`` the scope is read from that path or query parameter, so a
    scoped grant (e.g. pillar_expert for one pillar) only opens its own resources.
    """
    wanted = tuple(Role(r) for r in roles)

    async def _require_role(request: Request, user: User = Depends(get_current_user)) -> User:
        scope: str | None = None
        if scope_param:
            scope = request.path_params.get(scope_param) or request.query_params.get(
                scope_param, ""
            )
        if not any(has_role(user, role, scope) for role in wanted):
            raise HTTPException(status_code=403, detail="Insufficient role.")
        return user

    return _require_role


async def require_pro(
    user: User = Depends(get_current_user),
) -> User:
    """Dependency: gate Pro/Team/Pathwise endpoints (gap analysis, advanced AI features)."""
    if user.tier not in PRO_TIERS:
        raise HTTPException(
            status_code=403,
            detail="Pro subscription or Pathwise membership required. "
            "Upgrade at /billing or enter a Pathwise invite code.",
        )
    return user


async def require_signup_consents(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Dependency: personal-data writes need the signup consents (terms, cross-border)."""
    await ensure_signup_consents(db, user)
    return user


async def get_current_user_optional(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(HTTPBearer(auto_error=False)),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Return the authenticated User, or None for anonymous requests.

    Use this on read-only catalog endpoints (lessons list, lesson detail) so
    visitors can browse the public catalog without signing in. Endpoints that
    mutate per-user state (complete_lesson, get_progress) must keep using
    ``get_current_user`` so they 401 anonymous callers.
    """
    if credentials is None:
        return None
    try:
        return await get_current_user(request=request, credentials=credentials, db=db)
    except HTTPException:
        return None
