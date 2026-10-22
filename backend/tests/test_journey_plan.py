"""Journey plan content, checklist steps and the private calendar feed token. DB-free."""

import hashlib
import re
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api.journey import STEP_KEY_PATTERN
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.journey import JourneyGoal, JourneyProfile
from app.rate_limit import limiter
from app.services import catalog
from app.services import journey as svc

from .conftest import make_user

ADULT_YEAR = date.today().year - 30


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    limiter.reset()
    monkeypatch.setattr(get_settings(), "feature_journey", "on")
    monkeypatch.setattr(get_settings(), "allow_minors", False)
    yield
    limiter.reset()
    app.dependency_overrides.clear()


@pytest.fixture
def user(override_user):
    u = make_user()
    override_user(u)
    return u


@pytest.fixture
def consented(monkeypatch):
    state = {"active": True}

    async def _active(db, user_id, purpose):
        return MagicMock() if state["active"] else None

    monkeypatch.setattr("app.services.consents.active_consent", _active)
    return state


def _db(existing=None) -> MagicMock:
    db = MagicMock()
    db.get = AsyncMock(return_value=existing)
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    app.dependency_overrides[get_db] = lambda: db
    return db


def _profile(user_id, goal="master", **kw) -> JourneyProfile:
    return JourneyProfile(
        user_id=user_id,
        goal=goal,
        birth_year=kw.get("birth_year", ADULT_YEAR),
        is_minor=kw.get("is_minor", False),
        completed_steps=kw.get("completed_steps", []),
        calendar_token_hash=kw.get("calendar_token_hash"),
    )


def _item(day: date, levels=("master",), title="Item") -> catalog.CalendarItem:
    return catalog.CalendarItem(
        uid=f"x-{title}@pathwiseprep.com",
        day=day,
        kind="scholarship",
        title=title,
        ref_kind="scholarship",
        ref_id="1",
        url="https://example.org",
        source_url="https://example.org/source",
        verified_at=datetime(2026, 10, 1, tzinfo=UTC),
        levels=levels,
    )


# ── Content ──────────────────────────────────────────────────────────────────


def test_every_goal_has_a_plan() -> None:
    assert set(svc.PLANS) == {g.value for g in JourneyGoal}


def test_plan_content_is_bilingual_and_well_formed() -> None:
    keys = []
    for goal, stages in svc.PLANS.items():
        for stage in stages:
            assert stage.en.strip() and stage.vi.strip()
            for step in stage.steps:
                keys.append(step.key)
                assert re.match(STEP_KEY_PATTERN, step.key) and len(step.key) <= 60
                assert step.en.strip() and step.vi.strip() and step.en != step.vi
                for text in (stage.en, stage.vi, step.en, step.vi):
                    assert "\u2014" not in text and "\u2013" not in text
                assert step.href is None or step.href.startswith("/")
    assert len(keys) == len(set(keys))


# ── GET /journey/plan ────────────────────────────────────────────────────────


async def test_plan_without_profile_is_empty(client, user, consented, monkeypatch) -> None:
    _db()
    body = (await client.get("/journey/plan")).json()
    assert body["goal"] is None and body["stages"] == [] and body["next_actions"] == []
    assert body["deadlines"] == [] and body["version"] == svc.PLAN_VERSION


async def test_plan_next_three_and_shortlist_deadlines(
    client, user, consented, monkeypatch
) -> None:
    _db(_profile(user.id, completed_steps=["master.route", "master.english", "phd.vet"]))
    shortlist = AsyncMock(return_value=[_item(date(2026, 12, 1), title="Mine")])
    general = AsyncMock()
    monkeypatch.setattr(catalog, "load_user_calendar", shortlist)
    monkeypatch.setattr(catalog, "load_calendar", general)
    body = (await client.get("/journey/plan")).json()
    assert body["goal"] == "master"
    assert body["completed_steps"] == ["master.english", "master.route"]
    assert [a["key"] for a in body["next_actions"]] == [
        "master.funding_plan",
        "master.gre",
        "master.longlist",
    ]
    assert body["next_actions"][0]["title"]["vi"]
    assert body["deadlines_source"] == "shortlist"
    assert [d["title"] for d in body["deadlines"]] == ["Mine"]
    assert shortlist.call_args.args[1] == user.id
    general.assert_not_called()


async def test_plan_falls_back_to_general_deadlines_for_the_level(
    client, user, consented, monkeypatch
) -> None:
    _db(_profile(user.id, goal="phd"))
    monkeypatch.setattr(catalog, "load_user_calendar", AsyncMock(return_value=[]))
    general = [
        _item(date(2026, 11, 1), levels=("master",), title="Master only"),
        _item(date(2026, 11, 2), levels=("master", "phd"), title="Both"),
        _item(date(2026, 11, 3), levels=(), title="Event"),
    ]
    monkeypatch.setattr(catalog, "load_calendar", AsyncMock(return_value=general))
    body = (await client.get("/journey/plan")).json()
    assert body["deadlines_source"] == "general"
    assert [d["title"] for d in body["deadlines"]] == ["Both", "Event"]


async def test_ai_skills_plan_has_no_deadlines(client, user, consented, monkeypatch) -> None:
    _db(_profile(user.id, goal="ai_skills"))
    loader = AsyncMock()
    monkeypatch.setattr(catalog, "load_user_calendar", loader)
    body = (await client.get("/journey/plan")).json()
    assert body["next_actions"][0]["key"] == "ai.day1"
    assert body["deadlines"] == [] and body["deadlines_source"] is None
    loader.assert_not_called()


async def test_minor_plan_has_no_goal_content(client, user, consented) -> None:
    _db(_profile(user.id, goal=None, birth_year=date.today().year - 15, is_minor=True))
    body = (await client.get("/journey/plan")).json()
    assert body["goal"] is None and body["stages"] == []


# ── POST /journey/plan/steps/{key} ───────────────────────────────────────────


async def test_mark_step_done_and_undone(client, user, consented) -> None:
    row = _profile(user.id, completed_steps=["master.route"])
    db = _db(row)
    resp = await client.post("/journey/plan/steps/master.gre", json={"done": True})
    assert resp.status_code == 200
    assert row.completed_steps == ["master.route", "master.gre"]
    resp = await client.post("/journey/plan/steps/master.route", json={"done": False})
    assert resp.json() == {"completed_steps": ["master.gre"]}
    assert db.commit.await_count == 2


async def test_step_from_another_goal_is_unknown(client, user, consented) -> None:
    db = _db(_profile(user.id))
    resp = await client.post("/journey/plan/steps/phd.vet", json={"done": True})
    assert resp.status_code == 404
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("key", ["MASTER.route", "master", "master.route;drop", "a." + "b" * 70])
async def test_step_key_is_validated(client, user, consented, key) -> None:
    _db(_profile(user.id))
    assert (await client.post(f"/journey/plan/steps/{key}", json={"done": True})).status_code in (
        404,
        422,
    )


async def test_step_requires_profile_consent_and_adult(client, user, consented) -> None:
    _db()
    resp = await client.post("/journey/plan/steps/master.route", json={"done": True})
    assert (resp.status_code, resp.json()["detail"]) == (404, "journey_profile_missing")

    _db(_profile(user.id, goal=None, is_minor=True, birth_year=date.today().year - 15))
    resp = await client.post("/journey/plan/steps/master.route", json={"done": True})
    assert (resp.status_code, resp.json()["detail"]) == (403, "minor_blocked")

    consented["active"] = False
    db = _db(_profile(user.id))
    resp = await client.post("/journey/plan/steps/master.route", json={"done": True})
    assert (resp.status_code, resp.json()["detail"]) == (403, "journey_profile_consent_required")
    db.commit.assert_not_awaited()


async def test_step_body_is_strict(client, user, consented) -> None:
    _db(_profile(user.id))
    resp = await client.post("/journey/plan/steps/master.route", json={"done": True, "x": 1})
    assert resp.status_code == 422


# ── Calendar feed token ──────────────────────────────────────────────────────


async def test_calendar_token_is_returned_once_and_only_its_hash_stored(
    client, user, consented
) -> None:
    row = _profile(user.id, calendar_token_hash="0" * 64)
    db = _db(row)
    resp = await client.post("/journey/calendar-token")
    assert resp.status_code == 200
    token = resp.json()["token"]
    assert re.match(r"^[A-Za-z0-9_-]{43}$", token)
    assert resp.json()["path"] == f"/catalog/calendar.ics?token={token}"
    assert row.calendar_token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in row.calendar_token_hash
    db.commit.assert_awaited_once()

    second = (await client.post("/journey/calendar-token")).json()["token"]
    assert second != token
    assert row.calendar_token_hash == svc.hash_token(second)


async def test_calendar_token_refused_for_minor_or_without_consent(client, user, consented) -> None:
    _db(_profile(user.id, goal=None, is_minor=True, birth_year=date.today().year - 15))
    assert (await client.post("/journey/calendar-token")).status_code == 403
    consented["active"] = False
    _db(_profile(user.id))
    assert (await client.post("/journey/calendar-token")).status_code == 403


def _token_db(row) -> MagicMock:
    db = _db()
    result = MagicMock()
    result.scalar_one_or_none.return_value = row
    db.execute = AsyncMock(return_value=result)
    return db


@pytest.mark.parametrize("token", ["", "short", "a" * 65, "x" * 40 + "!", "../../etc/passwd"])
async def test_malformed_token_never_queries(token, consented) -> None:
    db = _token_db(None)
    assert await svc.profile_for_calendar_token(db, token) is None
    db.execute.assert_not_called()


async def test_token_lookup_uses_the_hash(consented) -> None:
    token = "A" * 43
    row = _profile(make_user().id, calendar_token_hash=svc.hash_token(token))
    db = _token_db(row)
    assert await svc.profile_for_calendar_token(db, token) is row
    stmt = db.execute.call_args.args[0]
    params = stmt.compile().params
    assert svc.hash_token(token) in params.values()
    assert token not in params.values()


async def test_token_for_minor_or_withdrawn_consent_is_rejected(consented) -> None:
    token = "B" * 43
    minor = _profile(
        make_user().id, goal=None, is_minor=True, calendar_token_hash=svc.hash_token(token)
    )
    assert await svc.profile_for_calendar_token(_token_db(minor), token) is None
    consented["active"] = False
    adult = _profile(make_user().id, calendar_token_hash=svc.hash_token(token))
    assert await svc.profile_for_calendar_token(_token_db(adult), token) is None


async def test_ics_feed_with_bad_token_is_404(client, consented) -> None:
    _token_db(None)
    resp = await client.get("/catalog/calendar.ics", params={"token": "C" * 43})
    assert resp.status_code == 404
    resp = await client.get("/catalog/calendar.ics", params={"token": "bad"})
    assert resp.status_code == 404


async def test_ics_feed_with_token_returns_private_calendar(client, consented, monkeypatch) -> None:
    token = "D" * 43
    owner = make_user()
    _token_db(_profile(owner.id, calendar_token_hash=svc.hash_token(token)))
    loader = AsyncMock(return_value=[_item(date(2026, 12, 1), title="Shortlisted deadline")])
    monkeypatch.setattr(catalog, "load_user_calendar", loader)
    resp = await client.get("/catalog/calendar.ics", params={"token": token})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/calendar")
    assert resp.headers["cache-control"] == "private, no-store"
    assert "SUMMARY:Shortlisted deadline" in resp.text
    assert loader.call_args.args[1] == owner.id


async def test_ics_token_feed_is_off_with_the_pillar(client, consented, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "feature_journey", "off")
    token = "E" * 43
    db = _token_db(_profile(make_user().id, calendar_token_hash=svc.hash_token(token)))
    resp = await client.get("/catalog/calendar.ics", params={"token": token})
    assert resp.status_code == 404
    db.execute.assert_not_called()
