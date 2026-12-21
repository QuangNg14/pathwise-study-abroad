"""Shared rate limiter.

AI endpoints are the most expensive surface (Anthropic/OpenAI spend per call), so we
throttle them to guard against abuse and runaway cost. The limiter keys on the bearer
token when present (per-user buckets) and falls back to the client IP for anonymous
callers (last X-Forwarded-For hop, see app.utils.client_ip). The bearer key is the token's
``sub`` claim, so buckets are per user and survive token refresh; JWT headers are identical
across users and must never be used as the key.

Storage comes from RATE_LIMIT_STORAGE_URI (default ``memory://``, per-process). With more
than one worker or instance, point it at a shared Redis; otherwise every limit is multiplied
by the number of processes. If Redis is down, limits fall back to per-process counters.
"""

import base64
import hashlib
import json
import logging
import time

from fastapi import Request
from limits import RateLimitItem
from limits.storage import MemoryStorage, storage_from_string
from limits.strategies import FixedWindowRateLimiter
from slowapi import Limiter

from app.config import get_settings
from app.utils.client_ip import client_ip

logger = logging.getLogger(__name__)

_STORAGE_RETRY_SECONDS = 30.0


def _storage_options(storage_uri: str) -> dict[str, float]:
    # Limiter calls are synchronous, so an unreachable Redis must fail fast.
    if storage_uri.startswith("memory://"):
        return {}
    return {"socket_connect_timeout": 1.0, "socket_timeout": 1.0}


class FallbackLimiter:
    """Fixed-window limiter that uses in-process counters while its storage is unreachable."""

    def __init__(self, storage_uri: str) -> None:
        self._primary = FixedWindowRateLimiter(
            storage_from_string(storage_uri, **_storage_options(storage_uri))
        )
        self._fallback = FixedWindowRateLimiter(MemoryStorage())
        self._retry_primary_at = float("-inf")

    def hit(self, item: RateLimitItem, *identifiers: str) -> float | None:
        """Count one request. Returns the window's reset time when over the limit, else None."""
        if time.monotonic() >= self._retry_primary_at:
            try:
                return self._hit(self._primary, item, *identifiers)
            except Exception as exc:
                self._retry_primary_at = time.monotonic() + _STORAGE_RETRY_SECONDS
                logger.warning("rate_limit.storage_unreachable error=%s", type(exc).__name__)
        return self._hit(self._fallback, item, *identifiers)

    @staticmethod
    def _hit(
        limiter: FixedWindowRateLimiter, item: RateLimitItem, *identifiers: str
    ) -> float | None:
        if limiter.hit(item, *identifiers):
            return None
        return limiter.get_window_stats(item, *identifiers).reset_time


def _token_subject(token: str) -> str | None:
    # Unverified decode is safe for keying: limits are checked after the auth
    # dependency has already rejected forged tokens with 401.
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return None
    sub = claims.get("sub") if isinstance(claims, dict) else None
    return sub if isinstance(sub, str) and sub else None


def _rate_limit_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:]
        sub = _token_subject(token)
        if sub:
            return f"user:{sub}"
        return f"token:{hashlib.sha256(token.encode()).hexdigest()}"
    return f"ip:{client_ip(request)}"


def create_limiter(storage_uri: str) -> Limiter:
    return Limiter(
        key_func=_rate_limit_key,
        default_limits=[],
        storage_uri=storage_uri,
        storage_options=_storage_options(storage_uri),  # type: ignore[arg-type]
        in_memory_fallback_enabled=True,
    )


limiter = create_limiter(get_settings().rate_limit_storage_uri)
