"""Serve every route under the versioned ``/v1`` prefix as well as at the root.

The prefix is stripped before any other middleware or the router sees the request, so path
based rules (rate limits, abuse protection, source redaction) apply identically to both forms.
The web client keeps using root paths; native clients pin ``/v1`` so a future breaking ``/v2``
can be mounted without moving them.
"""

from starlette.types import ASGIApp, Receive, Scope, Send

API_VERSION_PREFIX = "/v1"


class ApiVersionPrefixMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path: str = scope["path"]
            if path == API_VERSION_PREFIX or path.startswith(API_VERSION_PREFIX + "/"):
                scope = dict(scope)
                scope["path"] = path[len(API_VERSION_PREFIX) :] or "/"
                raw_path = scope.get("raw_path")
                if raw_path is not None and raw_path.startswith(API_VERSION_PREFIX.encode()):
                    scope["raw_path"] = raw_path[len(API_VERSION_PREFIX) :] or b"/"
        await self.app(scope, receive, send)
