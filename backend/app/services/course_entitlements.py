"""Course entitlements: a course track, cohort or review pack held outside a Pro tier.

An entitlement is active from starts_at until expires_at (NULL means no end) unless it is
revoked; refunds set revoked_at. Pro tiers open every track. An entitlement never grants
global Pro, only its own scope ("track:<slug>", "cohort:<id>", "review_pack:<n>").
"""

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.journey import CourseEntitlement
from app.models.learning import LearningTrack
from app.models.user import PRO_TIERS, User


def track_scope(slug: str) -> str:
    return f"track:{slug}"


def is_active(entitlement: CourseEntitlement, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    return (
        entitlement.revoked_at is None
        and entitlement.starts_at <= now
        and (entitlement.expires_at is None or entitlement.expires_at > now)
    )


async def user_entitlements(db: AsyncSession, user_id: uuid.UUID) -> list[CourseEntitlement]:
    """Every entitlement of one user, newest first (a handful of rows at most)."""
    result = await db.execute(
        select(CourseEntitlement)
        .where(CourseEntitlement.user_id == user_id)
        .order_by(CourseEntitlement.created_at.desc())
    )
    return list(result.scalars().all())


async def active_entitlements(db: AsyncSession, user: User) -> list[CourseEntitlement]:
    now = datetime.now(UTC)
    return [e for e in await user_entitlements(db, user.id) if is_active(e, now)]


async def has_track_access(
    db: AsyncSession, user: User, track: LearningTrack, *, is_free: bool = False
) -> bool:
    """Free content, a Pro tier, or an active entitlement scoped to this track."""
    if is_free or user.tier in PRO_TIERS:
        return True
    scope = track_scope(track.slug)
    return any(e.scope == scope for e in await active_entitlements(db, user))


async def grant(
    db: AsyncSession,
    *,
    granted_by: User,
    user: User,
    sku: str,
    scope: str,
    expires_at: datetime | None,
    included_credits: int,
    payment_ref: str | None,
) -> tuple[CourseEntitlement, bool]:
    """Create an entitlement and add its credits; returns (entitlement, created).

    A repeated payment_ref returns the existing entitlement without adding credits again, so
    a retried grant for the same payment is a no-op. The same payment_ref on a different
    user, sku or scope is a conflict.
    """
    if payment_ref:
        # Serializes concurrent grants for one payment so its credits are added once.
        await db.execute(
            select(func.pg_advisory_xact_lock(func.hashtext(f"entitlement:{payment_ref}")))
        )
        existing = (
            (
                await db.execute(
                    select(CourseEntitlement).where(CourseEntitlement.payment_ref == payment_ref)
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            if (existing.user_id, existing.sku, existing.scope) != (user.id, sku, scope):
                raise HTTPException(
                    status_code=409, detail="payment_ref is already used by another entitlement"
                )
            return existing, False

    entitlement = CourseEntitlement(
        id=uuid.uuid4(),
        user_id=user.id,
        sku=sku,
        scope=scope,
        included_credits=included_credits,
        starts_at=datetime.now(UTC),
        expires_at=expires_at,
        payment_ref=payment_ref,
        granted_by=granted_by.id,
    )
    db.add(entitlement)
    if included_credits:
        await db.execute(
            update(User)
            .where(User.id == user.id)
            .values(credits_remaining=User.credits_remaining + included_credits)
        )
        db.add(
            CreditTransaction(
                user_id=user.id,
                delta=included_credits,
                action=CreditAction.admin_grant,
                reference_id=f"entitlement:{payment_ref or entitlement.id}",
            )
        )
    await db.commit()
    return entitlement, True


async def revoke(db: AsyncSession, entitlement_id: uuid.UUID) -> CourseEntitlement:
    """Set revoked_at (idempotent). Credits already granted are not clawed back."""
    entitlement = (
        await db.execute(select(CourseEntitlement).where(CourseEntitlement.id == entitlement_id))
    ).scalar_one_or_none()
    if entitlement is None:
        raise HTTPException(status_code=404, detail="Entitlement not found")
    if entitlement.revoked_at is None:
        entitlement.revoked_at = datetime.now(UTC)
        await db.commit()
    return entitlement
