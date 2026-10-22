"""Content-Security-Policy violation reports (report-only rollout).

Browsers POST either the legacy ``application/csp-report`` body or Reporting API
``application/reports+json`` arrays. Reports are logged as a compact summary; query
strings and fragments are dropped because page URLs can carry tokens or search terms.
"""

import json
import logging
import re
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response

from app.rate_limit import limiter

logger = logging.getLogger("app.csp")

router = APIRouter()

MAX_REPORT_BYTES = 16 * 1024
MAX_REPORTS_PER_REQUEST = 20
_FIELD_MAX = 200
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# Summary key -> (legacy csp-report keys, Reporting API csp-violation body key).
_FIELDS: dict[str, tuple[tuple[str, ...], str]] = {
    "document-uri": (("document-uri",), "documentURL"),
    "directive": (("effective-directive", "violated-directive"), "effectiveDirective"),
    "blocked-uri": (("blocked-uri",), "blockedURL"),
    "source-file": (("source-file",), "sourceFile"),
    "line-number": (("line-number",), "lineNumber"),
    "disposition": (("disposition",), "disposition"),
}
_URL_FIELDS = {"document-uri", "blocked-uri", "source-file"}


def _clean(value: Any) -> str:
    return _CONTROL_CHARS.sub("", str(value))[:_FIELD_MAX]


def _strip_url(value: Any) -> str:
    """Keep scheme://host/path; keywords such as 'inline' or 'eval' pass through."""
    text = _clean(value)
    parts = urlsplit(text)
    if parts.scheme in {"http", "https", "ws", "wss"} and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}{parts.path}"[:_FIELD_MAX]
    return text.split("?", 1)[0].split("#", 1)[0]


def _summarize(report: dict[str, Any], *, legacy: bool) -> dict[str, str]:
    summary: dict[str, str] = {}
    for name, (legacy_keys, modern_key) in _FIELDS.items():
        keys = legacy_keys if legacy else (modern_key,)
        value = next((report[k] for k in keys if report.get(k) not in (None, "")), None)
        if value is not None:
            summary[name] = _strip_url(value) if name in _URL_FIELDS else _clean(value)
    return summary


def _extract(payload: Any) -> list[dict[str, str]]:
    if isinstance(payload, dict) and isinstance(payload.get("csp-report"), dict):
        return [_summarize(payload["csp-report"], legacy=True)]
    if isinstance(payload, list):
        return [
            _summarize(item["body"], legacy=False)
            for item in payload[:MAX_REPORTS_PER_REQUEST]
            if isinstance(item, dict)
            and item.get("type") == "csp-violation"
            and isinstance(item.get("body"), dict)
        ]
    return []


@router.post("/csp-report", status_code=204)
@limiter.limit("30/minute")
async def csp_report(request: Request) -> Response:
    body = await request.body()
    if 0 < len(body) <= MAX_REPORT_BYTES:
        try:
            payload = json.loads(body)
        except ValueError:
            payload = None
        for summary in _extract(payload):
            if summary:
                logger.warning("csp_violation %s", json.dumps(summary, sort_keys=True))
    return Response(status_code=204)
