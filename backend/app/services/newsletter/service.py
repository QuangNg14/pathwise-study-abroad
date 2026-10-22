"""Subscriber lifecycle and send bookkeeping. The only DB-aware module here."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.newsletter import NewsletterIssue, NewsletterSubscriber, SubscriberStatus
from app.services.newsletter.tokens import confirm_expiry, new_token, normalize_email

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SubscribeOutcome:
    """What the subscribe endpoint needs, and nothing it should not see.

    ``should_send`` is False for an address that is already confirmed. The
    caller still returns an identical success response either way, so the
    endpoint cannot be used to test whether a given address is subscribed.
    """

    subscriber: NewsletterSubscriber
    should_send: bool
    created: bool


async def subscribe(
    db: AsyncSession,
    *,
    email: str,
    source: str | None = None,
    career_track: str | None = None,
    user_id=None,
) -> SubscribeOutcome | None:
    """Create or re-arm a pending subscription.

    Returns None when the address is blank or obviously malformed.

    Re-subscribing an address that previously unsubscribed puts it back to
    ``pending`` rather than straight to ``confirmed``: leaving is easy and
    coming back needs the same proof of inbox control that joining did.
    """
    address = normalize_email(email)
    if not address:
        return None

    now = datetime.now(UTC)
    existing = (
        await db.execute(select(NewsletterSubscriber).where(NewsletterSubscriber.email == address))
    ).scalar_one_or_none()

    if existing is not None:
        if existing.status == SubscriberStatus.confirmed:
            return SubscribeOutcome(subscriber=existing, should_send=False, created=False)
        existing.status = SubscriberStatus.pending
        existing.confirm_token = new_token()
        existing.confirm_sent_at = now
        existing.confirm_expires_at = confirm_expiry(now)
        existing.unsubscribed_at = None
        if source:
            existing.source = source
        if career_track:
            existing.career_track = career_track
        if user_id is not None:
            existing.user_id = user_id
        await db.flush()
        return SubscribeOutcome(subscriber=existing, should_send=True, created=False)

    subscriber = NewsletterSubscriber(
        email=address,
        user_id=user_id,
        status=SubscriberStatus.pending,
        source=source,
        career_track=career_track,
        confirm_token=new_token(),
        confirm_sent_at=now,
        confirm_expires_at=confirm_expiry(now),
        # Generated once, at first contact, and never changed after.
        unsubscribe_token=new_token(),
    )
    db.add(subscriber)
    await db.flush()
    return SubscribeOutcome(subscriber=subscriber, should_send=True, created=True)


async def confirm(db: AsyncSession, token: str) -> NewsletterSubscriber | None:
    """Mark a pending subscriber confirmed.

    Returns None for an unknown or expired token. The token is cleared on
    success so a forwarded confirmation link is not a permanent way back in.
    """
    if not token:
        return None
    row = (
        await db.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.confirm_token == token)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.confirm_expires_at and row.confirm_expires_at < datetime.now(UTC):
        return None

    row.status = SubscriberStatus.confirmed
    row.confirmed_at = datetime.now(UTC)
    row.confirm_token = None
    row.confirm_expires_at = None
    await db.flush()
    return row


async def unsubscribe_by_token(db: AsyncSession, token: str) -> NewsletterSubscriber | None:
    """Unsubscribe by the token embedded in every email.

    Idempotent, and deliberately usable with no login and no confirmation step.
    An unsubscribe that is hard to complete is both a legal problem and the
    fastest route to a spam complaint.
    """
    if not token:
        return None
    row = (
        await db.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.unsubscribe_token == token)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.status != SubscriberStatus.unsubscribed:
        row.status = SubscriberStatus.unsubscribed
        row.unsubscribed_at = datetime.now(UTC)
        # A pending confirmation must not survive an unsubscribe, or a stale
        # link in an old inbox could re-subscribe someone who has left.
        row.confirm_token = None
        row.confirm_expires_at = None
        await db.flush()
    return row


async def unsubscribe_by_email(db: AsyncSession, email: str) -> NewsletterSubscriber | None:
    """Unsubscribe a signed-in user who withdrew marketing consent in settings."""
    address = normalize_email(email)
    if not address:
        return None
    row = (
        await db.execute(select(NewsletterSubscriber).where(NewsletterSubscriber.email == address))
    ).scalar_one_or_none()
    if row is None:
        return None
    return await unsubscribe_by_token(db, row.unsubscribe_token)


async def mailable(db: AsyncSession) -> list[NewsletterSubscriber]:
    """Confirmed subscribers only."""
    rows = (
        (
            await db.execute(
                select(NewsletterSubscriber)
                .where(NewsletterSubscriber.status == SubscriberStatus.confirmed)
                .order_by(NewsletterSubscriber.created_at)
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


async def backfill_from_users(db: AsyncSession, *, commit: bool = False) -> int:
    """Attach existing accounts that have no subscriber row yet.

    Left ``pending`` on purpose. Having an account is not consent to receive
    marketing email, and this project has users in Vietnam, where Decree 91
    requires prior consent for commercial messages. They become mailable by
    confirming, exactly like anyone else.
    """
    from app.models.user import User

    already_known = select(NewsletterSubscriber.email)
    rows = (
        (await db.execute(select(User.email).where(func.lower(User.email).not_in(already_known))))
        .scalars()
        .all()
    )

    for address in rows:
        await subscribe(db, email=address, source="account-backfill")
    if commit:
        await db.commit()
    return len(rows)


async def issue_for_week(db: AsyncSession, issue_key: str) -> NewsletterIssue | None:
    return (
        await db.execute(select(NewsletterIssue).where(NewsletterIssue.issue_key == issue_key))
    ).scalar_one_or_none()
