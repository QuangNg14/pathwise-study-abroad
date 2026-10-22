"""Consent capture and withdrawal (user_consents).

POLICY_VERSION is the single source for the policy text version a grant refers to; the
frontend reads it from GET /me/consents rather than keeping its own copy.
"""

import hashlib
import hmac
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.consent import ConsentPurpose, UserConsent
from app.models.user import User
from app.services.roles import bypasses_limits

POLICY_VERSION = "2026-10-08"

# Accepted at signup (onboarding); AI processing is asked for at first AI use instead.
SIGNUP_REQUIRED = (ConsentPurpose.terms, ConsentPurpose.cross_border_transfer)

CONSENT_REQUIRED = "consent_required"


def hash_ip(ip: str | None) -> str | None:
    """Keyed hash: evidence that a grant came from an address without storing the address."""
    if not ip:
        return None
    key = get_settings().clerk_secret_key.encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()


async def active_consent(
    db: AsyncSession, user_id: uuid.UUID, purpose: ConsentPurpose
) -> UserConsent | None:
    result = await db.execute(
        select(UserConsent)
        .where(
            UserConsent.user_id == user_id,
            UserConsent.purpose == purpose.value,
            UserConsent.granted.is_(True),
            UserConsent.withdrawn_at.is_(None),
        )
        .order_by(UserConsent.granted_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def missing_signup_consents(db: AsyncSession, user_id: uuid.UUID) -> list[ConsentPurpose]:
    """Signup-required purposes without an active grant for the current policy version."""
    result = await db.execute(
        select(UserConsent.purpose).where(
            UserConsent.user_id == user_id,
            UserConsent.purpose.in_([p.value for p in SIGNUP_REQUIRED]),
            UserConsent.policy_version == POLICY_VERSION,
            UserConsent.granted.is_(True),
            UserConsent.withdrawn_at.is_(None),
        )
    )
    held = set(result.scalars().all())
    return [p for p in SIGNUP_REQUIRED if p.value not in held]


async def ensure_signup_consents(db: AsyncSession, user: User) -> None:
    """HTTP 403 {"detail": "consent_required"} until a non-staff user holds every signup consent."""
    if bypasses_limits(user):
        return
    if await missing_signup_consents(db, user.id):
        raise HTTPException(status_code=403, detail=CONSENT_REQUIRED)


async def list_consents(db: AsyncSession, user_id: uuid.UUID) -> list[UserConsent]:
    """Full grant/withdrawal history, newest first."""
    result = await db.execute(
        select(UserConsent)
        .where(UserConsent.user_id == user_id)
        .order_by(UserConsent.granted_at.desc())
    )
    return list(result.scalars().all())


async def grant(
    db: AsyncSession,
    user_id: uuid.UUID,
    purpose: ConsentPurpose,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[UserConsent, bool]:
    """Record a grant. Returns (row, created); an active grant for the current policy is reused."""
    existing = await active_consent(db, user_id, purpose)
    if existing is not None and existing.policy_version == POLICY_VERSION:
        return existing, False
    row = UserConsent(
        user_id=user_id,
        purpose=purpose.value,
        policy_version=POLICY_VERSION,
        granted=True,
        granted_at=datetime.now(UTC),
        withdrawn_at=None,
        ip_hash=hash_ip(ip),
        user_agent=(user_agent or "")[:400] or None,
    )
    db.add(row)
    await db.flush()
    return row, True


async def withdraw(db: AsyncSession, user_id: uuid.UUID, purpose: ConsentPurpose) -> None:
    """Stamp withdrawn_at on every active grant for ``purpose``."""
    await db.execute(
        update(UserConsent)
        .where(
            UserConsent.user_id == user_id,
            UserConsent.purpose == purpose.value,
            UserConsent.granted.is_(True),
            UserConsent.withdrawn_at.is_(None),
        )
        .values(withdrawn_at=datetime.now(UTC))
    )
