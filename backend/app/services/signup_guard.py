"""Signup velocity and disposable-email checks for first sign-in provisioning.

Every new account gets a signup_events row with the keyed hash of its client IP. When the IP
already produced ``signup_max_per_ip_per_day`` accounts in the last 24 hours, or the email uses
a disposable domain, the account is still created but gets no welcome credits and the row
records why. Shared IPs (campus, carrier NAT) therefore never lock anyone out; they only stop
farming free credits. Inactive in development and test (see Settings.signup_guard_active).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.signup_event import SignupEvent
from app.models.user import User
from app.services.consents import hash_ip
from app.utils.client_ip import UNKNOWN_IP

IP_VELOCITY = "ip_velocity"
DISPOSABLE_EMAIL = "disposable_email"

RETENTION = timedelta(days=30)
WINDOW = timedelta(hours=24)

# Common throwaway-inbox providers; subdomains match too. Clerk's own disposable-email
# blocking (dashboard setting) is the primary control; this list backs it up.
DISPOSABLE_EMAIL_DOMAINS = frozenset(
    {
        "10minutemail.com",
        "20minutemail.com",
        "33mail.com",
        "burnermail.io",
        "discard.email",
        "dispostable.com",
        "dropmail.me",
        "emailondeck.com",
        "fakeinbox.com",
        "getairmail.com",
        "getnada.com",
        "guerrillamail.biz",
        "guerrillamail.com",
        "guerrillamail.de",
        "guerrillamail.info",
        "guerrillamail.net",
        "guerrillamail.org",
        "guerrillamailblock.com",
        "harakirimail.com",
        "inboxkitten.com",
        "mail.tm",
        "mailcatch.com",
        "maildrop.cc",
        "mailinator.com",
        "mailinator.net",
        "mailnesia.com",
        "mintemail.com",
        "moakt.com",
        "mohmal.com",
        "mytemp.email",
        "sharklasers.com",
        "spam4.me",
        "spamgourmet.com",
        "temp-mail.io",
        "temp-mail.org",
        "tempail.com",
        "tempmail.com",
        "tempmail.dev",
        "tempmailo.com",
        "tempr.email",
        "throwawaymail.com",
        "trashmail.com",
        "trashmail.de",
        "yopmail.com",
        "yopmail.fr",
        "yopmail.net",
    }
)


def is_disposable_email(email: str) -> bool:
    domain = email.rsplit("@", 1)[-1].strip().lower().rstrip(".")
    parts = domain.split(".")
    return any(".".join(parts[i:]) in DISPOSABLE_EMAIL_DOMAINS for i in range(len(parts) - 1))


async def assess_signup(db: AsyncSession, email: str, ip: str | None) -> str | None:
    """Reason to withhold the welcome credits from a new account, or None."""
    settings = get_settings()
    if not settings.signup_guard_active:
        return None
    if is_disposable_email(email):
        return DISPOSABLE_EMAIL
    ip_hash = hash_ip(ip) if ip and ip != UNKNOWN_IP else None
    if ip_hash is None:
        return None
    recent = await db.scalar(
        select(func.count())
        .select_from(SignupEvent)
        .where(
            SignupEvent.ip_hash == ip_hash,
            SignupEvent.created_at > datetime.now(UTC) - WINDOW,
        )
    )
    return IP_VELOCITY if (recent or 0) >= settings.signup_max_per_ip_per_day else None


async def record_signup(db: AsyncSession, user: User, ip: str | None, reason: str | None) -> None:
    """Add the signup_events row in the caller's transaction and purge expired rows."""
    if not get_settings().signup_guard_active:
        return
    await db.execute(
        delete(SignupEvent).where(SignupEvent.created_at < datetime.now(UTC) - RETENTION)
    )
    db.add(
        SignupEvent(
            user_id=user.id,
            ip_hash=hash_ip(ip) if ip and ip != UNKNOWN_IP else None,
            flagged_reason=reason,
        )
    )
