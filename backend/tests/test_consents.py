"""Consent capture (B4.4) and the server-side AI consent gate (B4.2). DB-free."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.database import get_db
from app.main import app
from app.models.consent import ConsentPurpose, UserConsent
from app.rate_limit import limiter
from app.services import consents
from app.services.usage_service import UsageService

from .conftest import make_user


def _fake_db(*, consent=None, credits_after: int | None = None, history=None) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = consent
    result.scalars.return_value.all.return_value = history or []
    result.fetchone.return_value = None if credits_after is None else (credits_after,)
    result.rowcount = 1
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    return db


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def signed_in(override_user, monkeypatch):
    def _apply(db: MagicMock, **user_kwargs):
        user = make_user(**user_kwargs)
        override_user(user)
        app.dependency_overrides[get_db] = lambda: db
        monkeypatch.setattr(UsageService, "month_to_date_cost", AsyncMock(return_value=0.0))
        return user

    return _apply


# ── AI gate ──────────────────────────────────────────────────────────────────

_AI_CALLS = [
    (f"/practice/problems/{uuid.uuid4()}/submit", {"answer": "two pointers"}),
]


@pytest.mark.parametrize(("path", "body"), _AI_CALLS, ids=[p for p, _ in _AI_CALLS])
async def test_ai_routes_403_until_consent(client, signed_in, monkeypatch, path, body) -> None:
    sdk = MagicMock(side_effect=AssertionError("LLM must not be called"))
    monkeypatch.setattr("anthropic.AsyncAnthropic", sdk)
    db = _fake_db(consent=None, credits_after=5)
    signed_in(db)
    resp = await client.post(path, json=body)
    assert resp.status_code == 403, resp.text
    assert resp.json() == {"detail": "ai_consent_required"}
    sdk.assert_not_called()
    db.commit.assert_not_awaited()


async def test_mock_interview_ask_403_until_consent(client, signed_in, monkeypatch) -> None:
    from app.services.interview_service import InterviewService

    factory = MagicMock()
    monkeypatch.setattr("anthropic.AsyncAnthropic", factory)
    session = SimpleNamespace(
        track_slug="swe-coding-patterns",
        problem_id=uuid.uuid4(),
        current_phase_key=None,
        status="in_progress",
    )
    monkeypatch.setattr(InterviewService, "_fetch_session", AsyncMock(return_value=session))
    db = _fake_db(consent=None, credits_after=5)
    signed_in(db)
    resp = await client.post(
        f"/mock-interview/sessions/{uuid.uuid4()}/ask", json={"message": "constraints?"}
    )
    assert resp.status_code == 403, resp.text
    assert resp.json() == {"detail": "ai_consent_required"}
    factory.return_value.messages.create.assert_not_called()
    db.commit.assert_not_awaited()


async def test_upload_parse_is_gated(monkeypatch) -> None:
    from fastapi import HTTPException

    from app.services.ai_gate import charge_ai_feature

    db = _fake_db(consent=None, credits_after=5)
    with pytest.raises(HTTPException) as exc:
        await charge_ai_feature(db, make_user(), "resume_parse")
    assert exc.value.status_code == 403
    assert exc.value.detail == "ai_consent_required"


# ── /me/consents ─────────────────────────────────────────────────────────────


async def test_get_consents_reports_policy_version_and_state(client, signed_in) -> None:
    user_id = uuid.uuid4()
    row = UserConsent(
        id=uuid.uuid4(),
        user_id=user_id,
        purpose="terms",
        policy_version=consents.POLICY_VERSION,
        granted=True,
        withdrawn_at=None,
    )
    signed_in(_fake_db(history=[row]))
    resp = await client.get("/me/consents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["policy_version"] == consents.POLICY_VERSION
    assert data["active"]["terms"] is True
    assert data["active"]["ai_processing"] is False
    assert set(data["signup_required"]) == {"terms", "cross_border_transfer"}


async def test_grant_records_evidence(client, signed_in) -> None:
    db = _fake_db()
    user = signed_in(db)
    resp = await client.post(
        "/me/consents",
        json={"purposes": ["terms", "cross_border_transfer", "ai_processing"]},
        headers={"User-Agent": "pytest-agent"},
    )
    assert resp.status_code == 200, resp.text
    rows = [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], UserConsent)]
    assert sorted(r.purpose for r in rows) == ["ai_processing", "cross_border_transfer", "terms"]
    for r in rows:
        assert r.user_id == user.id
        assert r.policy_version == consents.POLICY_VERSION
        assert r.granted is True and r.granted_at is not None and r.withdrawn_at is None
        assert r.user_agent == "pytest-agent"
        assert r.ip_hash and len(r.ip_hash) == 64
    db.commit.assert_awaited()


async def test_grant_rejects_unknown_purpose(client, signed_in) -> None:
    signed_in(_fake_db())
    resp = await client.post("/me/consents", json={"purposes": ["sell_my_data"]})
    assert resp.status_code == 422


async def test_marketing_grant_starts_double_opt_in(client, signed_in, monkeypatch) -> None:
    import app.api.me as me

    outcome = SimpleNamespace(should_send=True, subscriber=SimpleNamespace())
    subscribe = AsyncMock(return_value=outcome)
    send = AsyncMock()
    monkeypatch.setattr(me.newsletter_service, "subscribe", subscribe)
    monkeypatch.setattr(me, "send_confirmation_email", send)
    user = signed_in(_fake_db(), email="ada@example.com")

    resp = await client.post("/me/consents", json={"purposes": ["marketing_email"]})
    assert resp.status_code == 200
    subscribe.assert_awaited_once()
    assert subscribe.await_args.kwargs["email"] == "ada@example.com"
    assert subscribe.await_args.kwargs["user_id"] == user.id
    send.assert_awaited_once_with("ada@example.com", outcome.subscriber)


async def test_withdraw_marketing_unsubscribes(client, signed_in, monkeypatch) -> None:
    import app.api.me as me

    unsubscribe = AsyncMock()
    monkeypatch.setattr(me.newsletter_service, "unsubscribe_by_email", unsubscribe)
    db = _fake_db()
    signed_in(db, email="ada@example.com")

    resp = await client.delete("/me/consents/marketing_email")
    assert resp.status_code == 200
    unsubscribe.assert_awaited_once()
    statement = db.execute.await_args_list[0].args[0]
    assert "UPDATE user_consents SET withdrawn_at" in str(statement)


async def test_withdraw_guardian_link_ends_open_links(client, signed_in, monkeypatch) -> None:
    import app.api.me as me

    withdraw_all = AsyncMock()
    monkeypatch.setattr(me.guardian, "withdraw_all_links", withdraw_all)
    user = signed_in(_fake_db())

    resp = await client.delete("/me/consents/guardian_link")
    assert resp.status_code == 200
    withdraw_all.assert_awaited_once()
    assert withdraw_all.await_args.args[1] is user


async def test_withdraw_unknown_purpose_404(client, signed_in) -> None:
    signed_in(_fake_db())
    resp = await client.delete("/me/consents/everything")
    assert resp.status_code == 404


def test_ip_is_hashed_not_stored() -> None:
    digest = consents.hash_ip("203.0.113.9")
    assert digest and "203.0.113.9" not in digest
    assert consents.hash_ip(None) is None


def test_purposes_match_migration_check() -> None:
    from pathlib import Path

    # 056 is the latest migration that redefines user_consents_purpose_check.
    migration = next(
        (Path(__file__).resolve().parent.parent / "alembic" / "versions").glob("056_*.py")
    ).read_text(encoding="utf-8")
    for purpose in ConsentPurpose:
        assert f"'{purpose.value}'" in migration
