"""Sentry event scrubbing.

Error reports leave our infrastructure, so they carry no request bodies, cookies,
credentials, tokens in query strings, or email addresses. The user is identified by
internal id only.
"""

import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

FILTERED = "[Filtered]"

_SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x-clerk-auth-token",
        "x-forwarded-for",
        "x-real-ip",
    }
)
_SENSITIVE_PARAM = re.compile(
    r"token|key|secret|password|passwd|auth|code|sig|session|email", re.IGNORECASE
)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _scrub_query(query: str) -> str:
    pairs = parse_qsl(query, keep_blank_values=True)
    return urlencode(
        [(k, FILTERED if _SENSITIVE_PARAM.search(k) else v) for k, v in pairs], safe="[]"
    )


def _scrub_url(url: str) -> str:
    parts = urlsplit(url)
    if not parts.query:
        return url
    return urlunsplit(parts._replace(query=_scrub_query(parts.query)))


def _redact_emails(value: Any) -> Any:
    if isinstance(value, str):
        return _EMAIL.sub(FILTERED, value)
    if isinstance(value, dict):
        return {k: _redact_emails(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_emails(v) for v in value]
    return value


def _scrub_request(request: dict[str, Any]) -> None:
    request.pop("data", None)
    request.pop("cookies", None)
    request.pop("env", None)
    headers = request.get("headers")
    if isinstance(headers, dict):
        request["headers"] = {
            k: v for k, v in headers.items() if k.lower() not in _SENSITIVE_HEADERS
        }
    query = request.get("query_string")
    if isinstance(query, str) and query:
        request["query_string"] = _scrub_query(query)
    elif isinstance(query, (list, dict)):
        request.pop("query_string", None)
    url = request.get("url")
    if isinstance(url, str):
        request["url"] = _scrub_url(url)


def scrub_event(event: Any, hint: Any = None) -> Any:
    """Sentry before_send / before_send_transaction hook; never drops the event."""
    request = event.get("request")
    if isinstance(request, dict):
        _scrub_request(request)

    user = event.get("user")
    if isinstance(user, dict):
        event["user"] = {"id": user["id"]} if user.get("id") else {}

    crumbs = event.get("breadcrumbs")
    values = crumbs.get("values") if isinstance(crumbs, dict) else crumbs
    for crumb in values if isinstance(values, list) else []:
        data = crumb.get("data") if isinstance(crumb, dict) else None
        if isinstance(data, dict) and isinstance(data.get("url"), str):
            data["url"] = _scrub_url(data["url"])

    return _redact_emails(event)
