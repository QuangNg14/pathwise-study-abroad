"""ASGI entry point for app.services.abuse; never lets a guard failure break a request."""

import logging

from starlette.types import ASGIApp, Receive, Scope, Send

from app.services.abuse import AbuseGuard
from app.services.abuse import guard as default_guard

logger = logging.getLogger(__name__)


class AbuseProtectionMiddleware:
    def __init__(self, app: ASGIApp, guard: AbuseGuard | None = None) -> None:
        self.app = app
        self.guard = guard or default_guard

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            try:
                response = await self.guard.evaluate(scope)
            except Exception:
                logger.warning("abuse.evaluate_failed path=%s", scope.get("path"), exc_info=True)
                response = None
            if response is not None:
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
