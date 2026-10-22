"""Turn unhandled exceptions into a generic JSON 500 inside the middleware stack.

Starlette runs ``@app.exception_handler(Exception)`` in ServerErrorMiddleware, outside every
user middleware, so those responses skip CORSMiddleware and the browser reports a CORS error
instead of the 500. Catching here, innermost, lets CORS and security headers still apply.
"""

import logging
import uuid

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


def internal_error_response(request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


class InternalErrorMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            request_id = uuid.uuid4().hex
            logger.error(
                "Unhandled exception request_id=%s: %s %s",
                request_id,
                scope.get("method"),
                scope.get("path"),
                exc_info=True,
            )
            if response_started:
                raise
            await internal_error_response(request_id)(scope, receive, send)
