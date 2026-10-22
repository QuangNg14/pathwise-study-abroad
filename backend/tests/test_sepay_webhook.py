import hashlib
import hmac
from types import SimpleNamespace
from unittest.mock import patch

from app.services.sepay import SePayService

SECRET = "test-secret"
BODY = b'{"id": 1, "transferType": "in", "transferAmount": 50000, "content": "HR0123456789abcdef"}'
NOW = 1_800_000_000


def _service() -> SePayService:
    with patch("app.services.sepay.get_settings") as get_settings:
        get_settings.return_value = SimpleNamespace(
            sepay_webhook_secret=SECRET, sepay_base_url="https://example.test", sepay_api_token=""
        )
        return SePayService()


def _sign(ts: int, body: bytes = BODY, secret: str = SECRET) -> str:
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256)
    return f"sha256={digest.hexdigest()}"


def test_valid_signature_within_window_is_accepted() -> None:
    assert _service().verify_webhook(BODY, _sign(NOW), str(NOW), now=NOW + 10)


def test_missing_signature_or_timestamp_is_rejected() -> None:
    service = _service()
    assert not service.verify_webhook(BODY, "", str(NOW), now=NOW)
    assert not service.verify_webhook(BODY, _sign(NOW), "", now=NOW)


def test_tampered_body_wrong_secret_or_bad_format_is_rejected() -> None:
    service = _service()
    assert not service.verify_webhook(BODY + b" ", _sign(NOW), str(NOW), now=NOW)
    assert not service.verify_webhook(BODY, _sign(NOW, secret="other"), str(NOW), now=NOW)
    assert not service.verify_webhook(BODY, _sign(NOW).removeprefix("sha256="), str(NOW), now=NOW)
    assert not service.verify_webhook(BODY, _sign(NOW), "not-a-number", now=NOW)


def test_replayed_request_outside_window_is_rejected() -> None:
    assert not _service().verify_webhook(BODY, _sign(NOW), str(NOW), now=NOW + 301)


def test_empty_secret_never_verifies() -> None:
    service = _service()
    service.settings.sepay_webhook_secret = ""
    assert not service.verify_webhook(BODY, _sign(NOW, secret=""), str(NOW), now=NOW)


async def test_unsigned_webhook_is_rejected_before_any_db_access(client) -> None:
    from app.database import get_db
    from app.main import app

    class _UntouchableSession:
        def __getattr__(self, name: str):
            raise AssertionError(f"database must not be touched for an unsigned webhook: {name}")

    app.dependency_overrides[get_db] = lambda: _UntouchableSession()
    try:
        with patch("app.api.billing.settings") as settings:
            settings.sepay_enabled = True
            settings.sepay_webhook_secret = SECRET
            response = await client.post("/billing/sepay/webhook", content=BODY)
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 401
