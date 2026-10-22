"""Trusted client IP.

Azure Container Apps ingress appends the connecting address as the last X-Forwarded-For
entry; anything before it is client-supplied and spoofable, so only the last hop is used.
"""

import ipaddress

from starlette.requests import Request
from starlette.types import Scope

from app.config import get_settings

UNKNOWN_IP = "unknown"


def _parse_ip(value: str) -> str | None:
    value = value.strip()
    if value.startswith("[") and "]" in value:
        value = value[1 : value.index("]")]
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def last_forwarded_hop(header_values: list[str]) -> str | None:
    """Last X-Forwarded-For entry across all header lines, or None if absent or malformed."""
    hops = [hop for value in header_values for hop in value.split(",") if hop.strip()]
    return _parse_ip(hops[-1]) if hops else None


def client_ip_from_scope(scope: Scope) -> str:
    if get_settings().trust_proxy_headers:
        forwarded = [
            value.decode("latin-1")
            for key, value in scope.get("headers") or []
            if key == b"x-forwarded-for"
        ]
        hop = last_forwarded_hop(forwarded)
        if hop:
            return hop
    client = scope.get("client")
    return client[0] if client else UNKNOWN_IP


def client_ip(request: Request) -> str:
    return client_ip_from_scope(request.scope)
