"""Optional server-side PostHog events.

Enabled only when POSTHOG_API_KEY is set. Events are sent only for requests whose browser
reported analytics consent (the frontend adds ``X-Analytics-Consent: granted`` after the
visitor opts in through the cookie banner), so declining analytics on the web also stops the
server-side events. The distinct id is the Clerk user id, matching the frontend's identify
call; no email, name or content is sent. Delivery is a background task that never delays or
fails the request.
"""

from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

CONSENT_HEADER = b"x-analytics-consent"
_consent: ContextVar[bool] = ContextVar("analytics_consent", default=False)
_pending: set[asyncio.Task[None]] = set()


def enabled() -> bool:
    return bool(get_settings().posthog_api_key)


class AnalyticsConsentMiddleware:
    """Records whether this request carries the browser's analytics opt-in."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        granted = any(
            name == CONSENT_HEADER and value.strip().lower() == b"granted"
            for name, value in scope.get("headers") or []
        )
        token = _consent.set(granted)
        try:
            await self.app(scope, receive, send)
        finally:
            _consent.reset(token)


def has_consent() -> bool:
    return _consent.get()


def capture(distinct_id: str | None, event: str, properties: dict[str, Any] | None = None) -> None:
    """Queue one event; a no-op without a key, consent, id or running loop."""
    if not (enabled() and has_consent() and distinct_id):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    settings = get_settings()
    payload = {
        "api_key": settings.posthog_api_key,
        "event": event,
        "distinct_id": distinct_id,
        "properties": {
            **(properties or {}),
            "$lib": "pathwise-api",
            "environment": settings.environment,
        },
    }
    task = loop.create_task(_send(payload))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def _send(payload: dict[str, Any]) -> None:
    host = get_settings().posthog_host.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(f"{host}/i/v0/e/", json=payload)
        if resp.status_code >= 300:
            logger.warning("PostHog capture returned HTTP %s", resp.status_code)
    except Exception as exc:
        logger.warning("PostHog capture failed: %s", type(exc).__name__)


async def flush(timeout: float = 5.0) -> None:
    if _pending:
        await asyncio.wait(set(_pending), timeout=timeout)
