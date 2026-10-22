"""LLM route gating: credit charge (402), monthly budget kill switch (503), refunds and
rate-limit storage. DB-free: get_db is overridden with a fake session and the Anthropic
clients are mocked, so nothing reaches Postgres or a provider."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.database import get_db
from app.main import app
from app.services.usage_service import UsageService

from .conftest import make_user


def _fake_db(*, credits_after: int | None) -> MagicMock:
    """Session whose conditional credit UPDATE returns ``credits_after`` (None = insufficient)."""
    result = MagicMock()
    result.fetchone.return_value = None if credits_after is None else (credits_after,)
    result.scalars.return_value.all.return_value = [SimpleNamespace(id=uuid.uuid4())]
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.rollback = AsyncMock()
    return db


@pytest.fixture
def gated(override_user, monkeypatch):
    """Signed-in free user, fake DB, and a controllable month-to-date spend."""

    def _apply(*, credits_after: int | None, spend: float = 0.0) -> MagicMock:
        override_user(make_user())
        db = _fake_db(credits_after=credits_after)
        app.dependency_overrides[get_db] = lambda: db
        monkeypatch.setattr(UsageService, "month_to_date_cost", AsyncMock(return_value=spend))
        # Consent is covered in test_consents; here the user has already granted it.
        monkeypatch.setattr(
            "app.services.ai_gate.active_consent", AsyncMock(return_value=SimpleNamespace())
        )
        return db

    return _apply


def _llm_client(monkeypatch, target: str) -> MagicMock:
    client = MagicMock()
    client.messages.create = AsyncMock(side_effect=AssertionError("LLM must not be called"))
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(target, factory)
    return factory


_OUTREACH_BODY = {
    "message_type": "cold_email",
    "target_name": "Ada Lovelace",
    "target_role": "Engineer",
    "target_company": "Contoso",
    "your_name": "Sam",
    "your_one_liner": "CS senior",
}


def _assert_insufficient(resp) -> None:
    assert resp.status_code == 402, resp.text
    assert resp.json()["detail"]["error"] == "insufficient_credits"


# ── (a) insufficient credits -> 402 ──────────────────────────────────────────


async def test_mock_interview_submit_insufficient_credits(client, gated, monkeypatch) -> None:
    from app.services.interview_phases import phases_for_track
    from app.services.interview_service import InterviewService

    gated(credits_after=None)
    factory = _llm_client(monkeypatch, "anthropic.AsyncAnthropic")
    track = "swe-coding-patterns"
    session = SimpleNamespace(
        track_slug=track, problem_id=uuid.uuid4(), current_phase_key=None, status="in_progress"
    )
    monkeypatch.setattr(InterviewService, "_fetch_session", AsyncMock(return_value=session))

    phase_key = phases_for_track(track)[0].key
    resp = await client.post(
        f"/mock-interview/sessions/{uuid.uuid4()}/phases/{phase_key}/submit",
        json={"answer": "my approach"},
    )
    _assert_insufficient(resp)
    factory.return_value.messages.create.assert_not_awaited()


async def test_mock_interview_ask_insufficient_credits(client, gated, monkeypatch) -> None:
    from app.services.interview_service import InterviewService

    gated(credits_after=None)
    factory = _llm_client(monkeypatch, "anthropic.AsyncAnthropic")
    session = SimpleNamespace(
        track_slug="swe-coding-patterns",
        problem_id=uuid.uuid4(),
        current_phase_key=None,
        status="in_progress",
    )
    monkeypatch.setattr(InterviewService, "_fetch_session", AsyncMock(return_value=session))

    resp = await client.post(
        f"/mock-interview/sessions/{uuid.uuid4()}/ask", json={"message": "constraints?"}
    )
    _assert_insufficient(resp)
    factory.return_value.messages.create.assert_not_awaited()


async def test_profile_extract_insufficient_credits(client, gated, monkeypatch) -> None:
    gated(credits_after=None)
    import fitz

    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "resume")
    pdf = doc.tobytes()
    doc.close()
    monkeypatch.setattr("app.services.profile_service._parse_pdf", lambda _b: "resume text")
    factory = _llm_client(monkeypatch, "anthropic.AsyncAnthropic")
    resp = await client.post(
        "/profile/extract",
        files={"file": ("resume.pdf", pdf, "application/pdf")},
    )
    _assert_insufficient(resp)
    factory.assert_not_called()


# ── (b) budget exhausted -> 503, provider never called ───────────────────────


@pytest.mark.parametrize(
    ("provider", "setting"),
    [("anthropic", "anthropic_monthly_budget_usd"), ("openai", "openai_monthly_budget_usd")],
)
async def test_ensure_ai_budget_threshold(monkeypatch, provider, setting) -> None:
    from app.config import get_settings
    from app.services.ai_gate import ensure_ai_budget

    budget = getattr(get_settings(), setting)
    db = MagicMock()

    monkeypatch.setattr(UsageService, "month_to_date_cost", AsyncMock(return_value=budget - 0.01))
    await ensure_ai_budget(db, provider)

    monkeypatch.setattr(UsageService, "month_to_date_cost", AsyncMock(return_value=budget))
    with pytest.raises(HTTPException) as exc:
        await ensure_ai_budget(db, provider)
    assert exc.value.status_code == 503


# ── Refund when the provider call fails ──────────────────────────────────────


async def test_stream_refunds_when_not_completed() -> None:
    from app.models.credit_transaction import CreditAction
    from app.services.ai_gate import SSE_DONE, CreditCharge, refund_unless_completed

    async def failed_stream():
        yield 'data: {"error": "boom"}\n\n'

    async def ok_stream():
        yield 'data: {"text": "hi"}\n\n'
        yield SSE_DONE

    charge = CreditCharge(uuid.uuid4(), CreditAction.suggest_content, 1, "linkedin_optimize")

    db = _fake_db(credits_after=None)
    _ = [c async for c in refund_unless_completed(failed_stream(), db, charge)]
    assert db.add.call_args.args[0].delta == 1

    db = _fake_db(credits_after=None)
    _ = [c async for c in refund_unless_completed(ok_stream(), db, charge)]
    db.add.assert_not_called()


# ── (c) rate limiting ────────────────────────────────────────────────────────


def test_limiter_uses_configured_storage_uri() -> None:
    from app.config import get_settings
    from app.rate_limit import limiter

    assert limiter._storage_uri == get_settings().rate_limit_storage_uri


def test_rate_limit_storage_uri_setting(monkeypatch) -> None:
    from app.config import Settings
    from app.rate_limit import create_limiter

    monkeypatch.delenv("RATE_LIMIT_STORAGE_URI", raising=False)
    assert Settings(_env_file=None).rate_limit_storage_uri == "memory://"  # type: ignore[call-arg]
    monkeypatch.setenv("RATE_LIMIT_STORAGE_URI", "redis://cache.internal:6379/0")
    uri = Settings(_env_file=None).rate_limit_storage_uri  # type: ignore[call-arg]
    assert uri == "redis://cache.internal:6379/0"
    assert create_limiter("memory://")._storage_uri == "memory://"


@pytest.mark.parametrize(
    "route",
    [
        "app.api.practice.submit_problem",
        "app.api.mock_interview.submit_phase",
        "app.api.mock_interview.ask_interviewer",
        "app.api.profile.extract_from_resume",
    ],
)
def test_llm_routes_are_rate_limited(route) -> None:
    from app.rate_limit import limiter

    assert limiter._route_limits.get(route), f"{route} has no rate limit"


def _jwt(sub: str) -> str:
    import base64
    import json

    def seg(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    header = {
        "alg": "RS256",
        "cat": "cl_B7d4PD111AAA",
        "kid": "ins_2abcdefghijklmnopqrstuvwxyz",
        "typ": "JWT",
    }
    return f"{seg(header)}.{seg({'sub': sub, 'sid': 'sess_1'})}.signature"


def test_rate_limit_key_is_per_user_even_when_jwt_headers_match() -> None:
    from starlette.requests import Request

    from app.rate_limit import _rate_limit_key

    def key(auth: str | None) -> str:
        headers = [(b"authorization", auth.encode())] if auth else []
        scope = {"type": "http", "headers": headers, "client": ("203.0.113.9", 1234)}
        return _rate_limit_key(Request(scope))

    alice, bob = key(f"Bearer {_jwt('user_alice')}"), key(f"Bearer {_jwt('user_bob')}")
    assert alice == "user:user_alice"
    assert bob == "user:user_bob"
    assert key("Bearer not-a-jwt").startswith("token:")
    assert "not-a-jwt" not in key("Bearer not-a-jwt")
    assert key(None) == "ip:203.0.113.9"


async def test_profile_extract_rejects_non_pdf_before_charge(client, gated, monkeypatch) -> None:
    gated(credits_after=5)
    factory = _llm_client(monkeypatch, "anthropic.AsyncAnthropic")
    resp = await client.post(
        "/profile/extract",
        files={"file": ("resume.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")},
    )
    assert resp.status_code == 422
    factory.assert_not_called()
