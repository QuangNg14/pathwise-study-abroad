"""POST /journey/waitlist and the admin summary. DB-free."""

import base64
import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.dml import Insert

from app.auth.clerk import get_current_user_optional
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.user_role import UserRole
from app.rate_limit import limiter
from app.services.journey import WAITLIST_CONSENT_VERSION

from .conftest import make_user

VALID = {
    "email": "  Parent@Example.COM ",
    "pillar": "undergrad",
    "role": "parent",
    "is_adult_confirmed": True,
    "locale": "vi",
    "source": "study-abroad-landing",
}


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    limiter.reset()
    # The waitlist is a Phase 0 deliverable: it must work while every pillar is off.
    monkeypatch.setattr(get_settings(), "feature_journey", "off")
    yield
    limiter.reset()
    app.dependency_overrides.clear()


@pytest.fixture
def db() -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    app.dependency_overrides[get_db] = lambda: db
    return db


def _insert(db) -> Insert:
    stmt = db.execute.call_args.args[0]
    assert isinstance(stmt, Insert)
    return stmt


async def test_signup_is_stored_with_consent_version(client, db) -> None:
    resp = await client.post("/journey/waitlist", json=VALID)
    assert resp.status_code == 202
    assert resp.json() == {"status": "ok"}
    stmt = _insert(db)
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT DO NOTHING" in sql
    params = stmt.compile(dialect=postgresql.dialect()).params
    assert params["email"] == "parent@example.com"
    assert params["pillar"] == "undergrad" and params["role"] == "parent"
    assert params["is_adult_confirmed"] is True
    assert params["consent_version"] == WAITLIST_CONSENT_VERSION
    assert params["locale"] == "vi" and params["source"] == "study-abroad-landing"
    assert params["user_id"] is None
    db.commit.assert_awaited_once()


async def test_signed_in_user_is_linked(client, db) -> None:
    user = make_user()
    app.dependency_overrides[get_current_user_optional] = lambda: user
    assert (await client.post("/journey/waitlist", json=VALID)).status_code == 202
    params = _insert(db).compile(dialect=postgresql.dialect()).params
    assert params["user_id"] == user.id


async def test_repeat_signup_is_identical_and_never_reads(client, db) -> None:
    first = await client.post("/journey/waitlist", json=VALID)
    second = await client.post(
        "/journey/waitlist", json={**VALID, "email": "parent@example.com", "role": "student"}
    )
    assert (first.status_code, first.json()) == (second.status_code, second.json())
    # Idempotency lives in the unique (lower(email), pillar) index; no SELECT reveals existence.
    for call in db.execute.call_args_list:
        assert isinstance(call.args[0], Insert)


async def test_honeypot_gets_the_same_answer_but_stores_nothing(client, db) -> None:
    resp = await client.post("/journey/waitlist", json={**VALID, "website": "http://spam"})
    assert resp.status_code == 202
    assert resp.json() == {"status": "ok"}
    db.execute.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.parametrize(
    "patch",
    [
        {"is_adult_confirmed": False},
        {"is_adult_confirmed": None},
        {"email": "not-an-email"},
        {"email": ""},
        {"email": "a@" + "b" * 320 + ".com"},
        {"pillar": "research"},
        {"role": "teacher"},
        {"locale": "fr"},
        {"source": "x" * 101},
        {"birth_year": 2010},
    ],
)
async def test_waitlist_validation(client, db, patch) -> None:
    resp = await client.post("/journey/waitlist", json={**VALID, **patch})
    assert resp.status_code == 422
    db.execute.assert_not_called()


async def test_adult_confirmation_is_required(client, db) -> None:
    body = {k: v for k, v in VALID.items() if k != "is_adult_confirmed"}
    assert (await client.post("/journey/waitlist", json=body)).status_code == 422


async def test_waitlist_is_rate_limited(client, db) -> None:
    limits = limiter._route_limits.get("app.api.journey.join_waitlist")
    assert limits and len(limits) == 2
    for _ in range(5):
        assert (await client.post("/journey/waitlist", json=VALID)).status_code == 202
    assert (await client.post("/journey/waitlist", json=VALID)).status_code == 429


def _jwt(sub: str) -> str:
    claims = base64.urlsafe_b64encode(json.dumps({"sub": sub}).encode()).decode().rstrip("=")
    return f"e30.{claims}.sig"


async def test_waitlist_limit_is_per_ip_not_per_account(client, db) -> None:
    app.dependency_overrides[get_current_user_optional] = lambda: None
    for i in range(5):
        headers = {"Authorization": f"Bearer {_jwt(f'user_{i}')}"}
        resp = await client.post("/journey/waitlist", json=VALID, headers=headers)
        assert resp.status_code == 202
    headers = {"Authorization": f"Bearer {_jwt('user_new')}"}
    assert (await client.post("/journey/waitlist", json=VALID, headers=headers)).status_code == 429


def test_no_public_waitlist_counts() -> None:
    paths = {
        r.path
        for r in iter_route_contexts(app.routes)
        if isinstance(r.original_route, APIRoute) and r.path.startswith("/journey/waitlist")
    }
    assert paths == {"/journey/waitlist"}


# ── Admin summary ────────────────────────────────────────────────────────────


async def test_summary_requires_admin(client, override_user, db) -> None:
    assert (await client.get("/journey/admin/waitlist/summary")).status_code in (401, 403)
    moderator = make_user()
    moderator.roles = [UserRole(role="content_moderator", scope="")]
    override_user(moderator)
    assert (await client.get("/journey/admin/waitlist/summary")).status_code == 403
    db.execute.assert_not_called()


async def test_summary_counts_per_pillar_and_role(client, override_user, db) -> None:
    override_user(make_user(is_admin=True))
    result = MagicMock()
    result.all.return_value = [
        ("master", "student", 7),
        ("undergrad", "parent", 4),
        ("undergrad", "student", 1),
    ]
    db.execute = AsyncMock(return_value=result)
    resp = await client.get("/journey/admin/waitlist/summary")
    assert resp.status_code == 200
    assert resp.json() == {
        "total": 12,
        "by_pillar": {
            "master": {"student": 7, "parent": 0, "total": 7},
            "undergrad": {"student": 1, "parent": 4, "total": 5},
        },
    }
