import ipaddress
import socket

import httpx
import pytest

from app.services import safe_http
from app.services.safe_http import UnsafeFetchError, is_public_ip, safe_get_text

PUBLIC_IP = "93.184.216.34"


def _dns(mapping: dict[str, list[str]]):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host not in mapping:
            raise socket.gaierror("not found")
        out = []
        for ip in mapping[host]:
            family = socket.AF_INET6 if ":" in ip else socket.AF_INET
            out.append((family, socket.SOCK_STREAM, 6, "", (ip, port)))
        return out

    return fake_getaddrinfo


@pytest.fixture
def transport(monkeypatch):
    seen: list[httpx.Request] = []
    routes: dict[str, httpx.Response] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        key = f"{request.headers['host']}{request.url.raw_path.decode()}"
        return routes.get(key, httpx.Response(404))

    real_client = httpx.AsyncClient

    def client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(safe_http.httpx, "AsyncClient", client_factory)
    return routes, seen


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.3.4",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "240.0.0.1",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "2002:7f00:1::",
    ],
)
def test_non_public_ips_rejected(ip):
    assert not is_public_ip(ipaddress.ip_address(ip))


def test_public_ip_allowed():
    assert is_public_ip(ipaddress.ip_address(PUBLIC_IP))
    assert is_public_ip(ipaddress.ip_address("2606:4700:4700::1111"))


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "gopher://example.com/",
        "ftp://example.com/",
        "http://user:pw@example.com/",
        "http://example.com:8080/",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "not a url",
    ],
)
async def test_blocked_urls(url, monkeypatch, transport):
    monkeypatch.setattr(socket, "getaddrinfo", _dns({"example.com": [PUBLIC_IP]}))
    with pytest.raises(UnsafeFetchError):
        await safe_get_text(url)
    assert transport[1] == []


async def test_hostname_resolving_to_private_ip_rejected(monkeypatch, transport):
    monkeypatch.setattr(socket, "getaddrinfo", _dns({"internal.example.com": ["10.1.2.3"]}))
    with pytest.raises(UnsafeFetchError):
        await safe_get_text("https://internal.example.com/")
    assert transport[1] == []


async def test_mixed_dns_answer_rejected(monkeypatch, transport):
    monkeypatch.setattr(
        socket, "getaddrinfo", _dns({"mixed.example.com": [PUBLIC_IP, "127.0.0.1"]})
    )
    with pytest.raises(UnsafeFetchError):
        await safe_get_text("https://mixed.example.com/")


async def test_fetch_public_page_pins_ip(monkeypatch, transport):
    routes, seen = transport
    monkeypatch.setattr(socket, "getaddrinfo", _dns({"jobs.example.com": [PUBLIC_IP]}))
    routes["jobs.example.com/posting/1"] = httpx.Response(200, text="<h1>Engineer</h1>")

    body = await safe_get_text("https://jobs.example.com/posting/1")

    assert body == "<h1>Engineer</h1>"
    assert seen[0].url.host == PUBLIC_IP
    assert seen[0].headers["host"] == "jobs.example.com"


async def test_redirect_to_private_host_rejected(monkeypatch, transport):
    routes, seen = transport
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        _dns({"jobs.example.com": [PUBLIC_IP], "evil.example.com": ["169.254.169.254"]}),
    )
    routes["jobs.example.com/r"] = httpx.Response(
        302, headers={"location": "http://evil.example.com/latest/meta-data/"}
    )

    with pytest.raises(UnsafeFetchError):
        await safe_get_text("https://jobs.example.com/r")
    assert len(seen) == 1


async def test_redirect_followed_when_public(monkeypatch, transport):
    routes, seen = transport
    monkeypatch.setattr(
        socket, "getaddrinfo", _dns({"a.example.com": [PUBLIC_IP], "b.example.com": [PUBLIC_IP]})
    )
    routes["a.example.com/start"] = httpx.Response(
        301, headers={"location": "https://b.example.com/final"}
    )
    routes["b.example.com/final"] = httpx.Response(200, text="ok")

    assert await safe_get_text("https://a.example.com/start") == "ok"
    assert len(seen) == 2


async def test_redirect_loop_capped(monkeypatch, transport):
    routes, seen = transport
    monkeypatch.setattr(socket, "getaddrinfo", _dns({"a.example.com": [PUBLIC_IP]}))
    routes["a.example.com/loop"] = httpx.Response(302, headers={"location": "/loop"})

    with pytest.raises(UnsafeFetchError):
        await safe_get_text("https://a.example.com/loop", max_redirects=3)
    assert len(seen) == 4


async def test_oversized_body_rejected(monkeypatch, transport):
    routes, _ = transport
    monkeypatch.setattr(socket, "getaddrinfo", _dns({"big.example.com": [PUBLIC_IP]}))
    routes["big.example.com/"] = httpx.Response(200, content=b"x" * 2048)

    with pytest.raises(UnsafeFetchError):
        await safe_get_text("https://big.example.com/", max_bytes=1024)


async def test_error_message_is_generic(monkeypatch, transport):
    monkeypatch.setattr(socket, "getaddrinfo", _dns({}))
    with pytest.raises(UnsafeFetchError) as exc:
        await safe_get_text("https://nowhere.example.com/")
    assert str(exc.value) == "Could not fetch that URL."
