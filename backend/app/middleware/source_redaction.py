"""Apply source redaction to JSON responses that serve scraped interview content."""

import json

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.services.source_redaction import redact_payload

REDACTED_PREFIXES = (
    "/interviews",
    "/practice",
    "/mock-interview",
    "/guides",
    "/library/oas",
    "/library/companies",
    "/library/resources",
    "/solutions",
    "/learning",
    "/kb",
    "/discussions",
)
# Interview experiences link to their original post.
SOURCE_URL_PREFIXES = ("/interviews",)


class SourceRedactionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        response = await call_next(request)
        if not request.url.path.startswith(REDACTED_PREFIXES) or not response.headers.get(
            "content-type", ""
        ).startswith("application/json"):
            return response

        body = b"".join([chunk async for chunk in response.body_iterator])  # type: ignore[attr-defined]
        try:
            payload = json.loads(body)
        except ValueError:
            content = body
        else:
            payload = redact_payload(
                payload, keep_source_url=request.url.path.startswith(SOURCE_URL_PREFIXES)
            )
            content = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        return Response(
            content=content,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )
