"""Token and address helpers for the opt-in flow. Pure: no DB, no network."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

# 32 bytes -> a 43-character URL-safe string, which fits the VARCHAR(64) column
# with room to spare.
_TOKEN_BYTES = 32

# How long a confirmation link stays usable. Long enough to survive someone
# reading their mail a few days late, short enough that a leaked old inbox does
# not stay a way to confirm an address.
CONFIRM_TTL = timedelta(days=7)


def new_token() -> str:
    """A fresh URL-safe token.

    ``secrets``, not ``random``. This value is the only thing standing between a
    stranger and the ability to unsubscribe somebody else's address, and
    ``random`` is seeded predictably enough to enumerate.
    """
    return secrets.token_urlsafe(_TOKEN_BYTES)


def confirm_expiry(now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)) + CONFIRM_TTL


def normalize_email(raw: str) -> str:
    """Trim and lowercase, which is what the UNIQUE index assumes.

    Deliberately does not try to canonicalise Gmail dots or plus-addressing.
    Those rules are provider-specific, and applying them wrongly merges two
    addresses that belong to different people, which is worse than storing a
    duplicate.
    """
    return (raw or "").strip().lower()


def looks_like_email(value: str) -> bool:
    """A deliberately loose shape check.

    Full RFC 5322 validation rejects addresses that really do deliver, and the
    only authority on whether an address works is the confirmation email. This
    exists to reject obvious junk and typos before a send, not to be the gate.
    """
    if not value or len(value) > 320 or " " in value:
        return False
    local, at, domain = value.rpartition("@")
    if not at or not local or not domain:
        return False
    if "." not in domain or domain.startswith(".") or domain.endswith("."):
        return False
    return True
