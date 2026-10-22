"""Server-side PostHog events: env-gated, consent-gated per request, no PII."""

import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import analytics


@pytest.fixture
def sent(monkeypatch) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []

    async def fake_send(payload: dict[str, Any]) -> None:
        payloads.append(payload)

    monkeypatch.setattr(analytics, "_send", fake_send)
    return payloads


@pytest.fixture
def key(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "posthog_api_key", "phc_test")


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(analytics.AnalyticsConsentMiddleware)

    @app.post("/act")
    async def act() -> dict[str, bool]:
        analytics.capture("user_clerk_1", "ai_call", {"feature": "resume_parse"})
        await asyncio.sleep(0)
        return {"consent": analytics.has_consent()}

    return app


def test_consent_header_enables_capture(key, sent) -> None:
    resp = TestClient(_app()).post("/act", headers={"X-Analytics-Consent": "granted"})
    assert resp.json() == {"consent": True}
    (payload,) = sent
    assert payload["api_key"] == "phc_test"
    assert payload["distinct_id"] == "user_clerk_1"
    assert payload["event"] == "ai_call"
    assert payload["properties"]["feature"] == "resume_parse"
    assert payload["properties"]["$lib"] == "pathwise-api"


@pytest.mark.parametrize("headers", [{}, {"X-Analytics-Consent": "denied"}])
def test_no_consent_no_capture(key, sent, headers) -> None:
    resp = TestClient(_app()).post("/act", headers=headers)
    assert resp.json() == {"consent": False}
    assert sent == []


def test_no_key_no_capture(sent, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "posthog_api_key", "")
    TestClient(_app()).post("/act", headers={"X-Analytics-Consent": "granted"})
    assert sent == []


async def test_missing_distinct_id_or_loop_is_noop(key, sent) -> None:
    token = analytics._consent.set(True)
    try:
        analytics.capture(None, "signup")
        await asyncio.sleep(0)
    finally:
        analytics._consent.reset(token)
    assert sent == []


def test_capture_outside_event_loop_is_noop(key, sent) -> None:
    token = analytics._consent.set(True)
    try:
        analytics.capture("u", "signup")
    finally:
        analytics._consent.reset(token)
    assert sent == []


async def test_send_failure_is_swallowed(key, monkeypatch) -> None:
    class Boom:
        async def __aenter__(self):
            raise OSError("down")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(analytics.httpx, "AsyncClient", lambda **_: Boom())
    await analytics._send({"event": "x"})


@pytest.mark.parametrize(
    ("reference", "feature"),
    [("resume_parse:abc", "resume_parse"), ("0f8fad5b-d9cb-469f-a165-70867728950e", None)],
)
async def test_spend_credits_emits_ai_call_without_ids(monkeypatch, reference, feature) -> None:
    from app.models.credit_transaction import CreditAction
    from app.services import ai_gate

    from .conftest import make_user

    class FakeDB:
        async def execute(self, _stmt):
            return type("R", (), {"fetchone": lambda self: (5,)})()

        def add(self, _obj) -> None:
            pass

        async def commit(self) -> None:
            pass

    events: list[tuple] = []
    monkeypatch.setattr(ai_gate.analytics, "capture", lambda *a: events.append(a))
    user = make_user()
    await ai_gate.spend_credits(FakeDB(), user, CreditAction.suggest_content, 1, reference)
    assert events == [(user.clerk_id, "ai_call", {"action": "suggest_content", "feature": feature})]
