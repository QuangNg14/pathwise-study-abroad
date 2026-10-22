"""Outbound fetch of user-supplied URLs with SSRF protections."""

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_REDIRECTS = 5
_ALLOWED_SCHEMES = {"http": 80, "https": 443}


class UnsafeFetchError(Exception):
    """Raised for any blocked or failed fetch. Message is safe to show users."""

    def __init__(self, message: str = "Could not fetch that URL.") -> None:
        super().__init__(message)


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped or ip.sixtofour
        if mapped is not None:
            return is_public_ip(mapped)
        if ip.teredo is not None:
            return False
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


async def _resolve_public(host: str, port: int) -> str:
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not is_public_ip(literal):
            raise UnsafeFetchError()
        return str(literal)

    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise UnsafeFetchError() from exc
    addrs = {str(info[4][0]) for info in infos}
    if not addrs:
        raise UnsafeFetchError()
    # Every record must be public: a mixed answer could be used to pivot inward.
    for addr in addrs:
        if not is_public_ip(ipaddress.ip_address(addr.split("%", 1)[0])):
            raise UnsafeFetchError()
    return sorted(addrs)[0]


async def _validated_target(url: str) -> tuple[httpx.URL, str]:
    """Return the URL rewritten to a vetted IP, plus the original host."""
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in _ALLOWED_SCHEMES or not parts.hostname or parts.username or parts.password:
        raise UnsafeFetchError()
    try:
        port = parts.port or _ALLOWED_SCHEMES[scheme]
    except ValueError as exc:
        raise UnsafeFetchError() from exc
    if port != _ALLOWED_SCHEMES[scheme]:
        raise UnsafeFetchError()
    host = parts.hostname
    ip = await _resolve_public(host, port)
    # Connect to the vetted IP so a second DNS lookup cannot rebind to an internal address.
    pinned = httpx.URL(url).copy_with(host=ip)
    return pinned, host


async def safe_get_text(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
) -> str:
    """GET ``url`` and return its body as text, enforcing SSRF and size limits."""
    current = url
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        for _ in range(max_redirects + 1):
            pinned, host = await _validated_target(current)
            req_headers = dict(headers or {})
            req_headers["Host"] = httpx.URL(current).netloc.decode("ascii")
            try:
                async with client.stream(
                    "GET",
                    pinned,
                    headers=req_headers,
                    extensions={"sni_hostname": host},
                ) as resp:
                    if resp.is_redirect:
                        location = resp.headers.get("location")
                        if not location:
                            raise UnsafeFetchError()
                        current = urljoin(current, location)
                        continue
                    if resp.status_code >= 400:
                        raise UnsafeFetchError()
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise UnsafeFetchError()
                    body = bytearray()
                    async for chunk in resp.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            raise UnsafeFetchError()
                    return bytes(body).decode(resp.charset_encoding or "utf-8", errors="replace")
            except httpx.HTTPError as exc:
                raise UnsafeFetchError() from exc
    raise UnsafeFetchError()
