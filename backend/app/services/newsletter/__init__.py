"""Newsletter: double opt-in subscriptions, a weekly digest, and its transport.

Layout follows the ``job_sources`` convention: everything except ``service.py``
is pure and importable without a database or a network, which is what lets the
digest markup and the token rules be unit-tested directly.
"""

from app.services.newsletter.content import Digest, build_digest, format_salary
from app.services.newsletter.links import confirm_url, unsubscribe_url
from app.services.newsletter.tokens import (
    confirm_expiry,
    looks_like_email,
    new_token,
    normalize_email,
)
from app.services.newsletter.transport import (
    EmailTransport,
    SendResult,
    SmtpTransport,
    TransportError,
    get_transport,
)

__all__ = [
    "Digest",
    "build_digest",
    "format_salary",
    "confirm_url",
    "unsubscribe_url",
    "confirm_expiry",
    "looks_like_email",
    "new_token",
    "normalize_email",
    "EmailTransport",
    "SendResult",
    "SmtpTransport",
    "TransportError",
    "get_transport",
]
