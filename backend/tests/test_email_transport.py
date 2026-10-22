"""Email transport selection, the Resend HTTP transport, and the transactional touchpoints."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.services import account_service, usage_service
from app.services.newsletter.transport import (
    ResendTransport,
    SmtpTransport,
    TransportError,
    get_transport,
)


def _settings(**overrides) -> SimpleNamespace:
    base = dict(
        resend_api_key="",
        email_from="",
        newsletter_from_email="",
        newsletter_from_name="Pathwise Prep",
        smtp_host="smtp.test",
        smtp_port=587,
        smtp_user="",
        smtp_password="",
        alert_email="ops@example.test",
        public_site_url="https://www.example.test/",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _resend(handler, **kwargs) -> tuple[ResendTransport, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = httpx.Client(transport=httpx.MockTransport(wrapped))
    transport = ResendTransport(
        api_key="re_test", from_email="hello@mail.example.test", client=client, **kwargs
    )
    return transport, seen


# ── Selection ────────────────────────────────────────────────────────────────


def test_resend_selected_when_key_set() -> None:
    t = get_transport(_settings(resend_api_key="re_x", email_from="a@mail.example.test"))
    assert isinstance(t, ResendTransport)
    assert t.sender == "Pathwise Prep <a@mail.example.test>"


def test_resend_falls_back_to_newsletter_from_and_keeps_full_mailbox() -> None:
    t = get_transport(_settings(resend_api_key="re_x", newsletter_from_email="n@example.test"))
    assert isinstance(t, ResendTransport) and t.sender.endswith("<n@example.test>")
    full = "Team <team@example.test>"
    assert get_transport(_settings(resend_api_key="re_x", email_from=full)).sender == full


def test_resend_without_sender_is_a_config_error() -> None:
    with pytest.raises(TransportError):
        get_transport(_settings(resend_api_key="re_x"))


def test_smtp_remains_default() -> None:
    t = get_transport(_settings(smtp_user="u@example.test", smtp_password="p"))
    assert isinstance(t, SmtpTransport)
    with pytest.raises(TransportError):
        get_transport(_settings())


# ── Resend transport ─────────────────────────────────────────────────────────


def test_resend_send_payload_with_unsubscribe_headers() -> None:
    transport, seen = _resend(lambda r: httpx.Response(200, json={"id": "e1"}))
    result = transport.send(
        to="x@example.test",
        subject="S",
        html="<p>h</p>",
        text="t",
        unsubscribe_url="https://api.example.test/u?t=1",
        unsubscribe_mailto="unsub@example.test",
    )
    assert result.ok
    (req,) = seen
    assert req.headers["authorization"] == "Bearer re_test"
    body = httpx.Response(200, content=req.content).json()
    assert body["to"] == ["x@example.test"] and body["text"] == "t"
    assert body["headers"]["List-Unsubscribe"] == (
        "<https://api.example.test/u?t=1>, <mailto:unsub@example.test>"
    )
    assert body["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_transactional_send_has_no_unsubscribe_headers() -> None:
    transport, seen = _resend(lambda r: httpx.Response(200, json={"id": "e1"}))
    assert transport.send(to="x@example.test", subject="S", html="h", text="t").ok
    assert "headers" not in httpx.Response(200, content=seen[0].content).json()


@pytest.mark.parametrize("status", [401, 403])
def test_auth_failures_raise(status: int) -> None:
    transport, _ = _resend(lambda r: httpx.Response(status, json={"message": "no"}))
    with pytest.raises(TransportError):
        transport.send(to="x@example.test", subject="S", html="h", text="t")


def test_per_recipient_errors_return_result() -> None:
    transport, _ = _resend(lambda r: httpx.Response(422, json={"message": "bad to"}))
    result = transport.send(to="bad", subject="S", html="h", text="t")
    assert not result.ok and "422" in (result.error or "")


def test_rate_limit_retries(monkeypatch) -> None:
    monkeypatch.setattr("app.services.newsletter.transport.time.sleep", lambda _s: None)
    codes = iter([429, 200])
    transport, seen = _resend(
        lambda r: httpx.Response(next(codes), headers={"retry-after": "1"}, json={})
    )
    assert transport.send(to="x@example.test", subject="S", html="h", text="t").ok
    assert len(seen) == 2


def test_network_error_returns_result() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    transport, _ = _resend(boom)
    result = transport.send(to="x@example.test", subject="S", html="h", text="t")
    assert not result.ok and result.error == "ConnectError"


def test_smtp_message_omits_unsubscribe_for_transactional() -> None:
    smtp = SmtpTransport(host="h", port=587, user="u@example.test", password="p", from_email="")
    msg = smtp._message(
        to="x@example.test",
        subject="S",
        html="h",
        text="t",
        unsubscribe_url=None,
        unsubscribe_mailto=None,
    )
    assert "List-Unsubscribe" not in msg
    bulk = smtp._message(
        to="x@example.test",
        subject="S",
        html="h",
        text="t",
        unsubscribe_url="https://u",
        unsubscribe_mailto=None,
    )
    assert bulk["List-Unsubscribe"] == "<https://u>"


# ── Touchpoints ──────────────────────────────────────────────────────────────


class RecordingTransport:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(ok=True, error=None)


def test_usage_alert_email_uses_transport(monkeypatch) -> None:
    rec = RecordingTransport()
    monkeypatch.setattr(usage_service, "get_transport", lambda _s: rec)
    usage_service._send_email(_settings(), "budget <90%>")
    (mail,) = rec.sent
    assert mail["to"] == "ops@example.test" and mail["text"] == "budget <90%>"
    assert "&lt;90%&gt;" in mail["html"]
    assert "unsubscribe_url" not in mail


def test_usage_alert_email_swallows_config_errors(monkeypatch) -> None:
    def no_transport(_s):
        raise TransportError("not configured")

    monkeypatch.setattr(usage_service, "get_transport", no_transport)
    usage_service._send_email(_settings(), "m")


def test_deletion_confirmation_sent_without_unsubscribe(monkeypatch) -> None:
    rec = RecordingTransport()
    monkeypatch.setattr(account_service, "get_transport", lambda _s: rec)
    account_service.send_deletion_confirmation("gone@example.test")
    (mail,) = rec.sent
    assert mail["to"] == "gone@example.test"
    assert "deleted" in mail["subject"].lower()
    assert "unsubscribe_url" not in mail


def test_deletion_confirmation_skips_quietly_without_transport(monkeypatch) -> None:
    def no_transport(_s):
        raise TransportError("not configured")

    monkeypatch.setattr(account_service, "get_transport", no_transport)
    account_service.send_deletion_confirmation("gone@example.test")
