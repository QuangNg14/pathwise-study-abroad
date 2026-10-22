"""Shared rate limiter.

AI endpoints are the most expensive surface (Anthropic/OpenAI spend per call), so we
throttle them to guard against abuse and runaway cost. The limiter keys on the bearer
token when present (per-user buckets) and falls back to the client IP for anonymous
callers (last X-Forwarded-For hop, see app.utils.client_ip). The bearer key is the token's
``sub`` claim, so buckets are per user and survive token refresh; JWT headers are identical
across users and must never be used as the key.

Storage comes from RATE_LIMIT_STORAGE_URI (default ``memory://``, per-process). For
multi-instance deployments point it at a shared Redis so buckets are shared across workers.
"""

import base64
import hashlib
import json

from fastapi import Request
from slowapi import Limiter

from app.config import get_settings
from app.utils.client_ip import client_ip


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
    return Limiter(key_func=_rate_limit_key, default_limits=[], storage_uri=storage_uri)


limiter = create_limiter(get_settings().rate_limit_storage_uri)
