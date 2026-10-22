"""Journey profile: pillar gate, minor gate (birth year first) and journey_profile consent.
DB-free."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.consent import ConsentPurpose
from app.models.journey import JourneyProfile
from app.rate_limit import limiter
from app.services import journey as svc

from .conftest import make_user

THIS_YEAR = date.today().year
ADULT_YEAR = THIS_YEAR - 25
MINOR_YEAR = THIS_YEAR - 16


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


def _db(existing: JourneyProfile | None = None) -> MagicMock:
    db = MagicMock()
    db.get = AsyncMock(return_value=existing)
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    app.dependency_overrides[get_db] = lambda: db
    return db


@pytest.fixture
def consent(monkeypatch):
    """Controls the journey_profile consent lookup and records grants."""
    state = {"active": False}
    grant = AsyncMock(return_value=(MagicMock(), True))

    async def _active(db, user_id, purpose):
        assert purpose == ConsentPurpose.journey_profile
        return MagicMock() if state["active"] else None

    monkeypatch.setattr("app.services.consents.active_consent", _active)
    monkeypatch.setattr("app.services.consents.grant", grant)
    state["grant"] = grant
    return state


def _adult_row(user_id, **kw) -> JourneyProfile:
    return JourneyProfile(
        user_id=user_id,
        goal=kw.get("goal", "master"),
        birth_year=kw.get("birth_year", ADULT_YEAR),
        is_minor=False,
        stage="preparing",
        target_countries=["US"],
        intake_term="fall_2027",
        fields=["Computer science"],
        budget_band="25k_50k",
        completed_steps=kw.get("completed_steps", []),
        calendar_token_hash=kw.get("calendar_token_hash"),
    )


# ── Pillar gate ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/journey/profile"),
        ("PUT", "/journey/profile"),
        ("GET", "/journey/plan"),
        ("POST", "/journey/plan/steps/master.route"),
        ("POST", "/journey/calendar-token"),
    ],
)
async def test_gated_routes_hide_while_pillar_off(client, user, monkeypatch, method, path) -> None:
    monkeypatch.setattr(get_settings(), "feature_journey", "off")
    db = _db()
    resp = await client.request(method, path, json={"birth_year": ADULT_YEAR, "done": True})
    assert resp.status_code == 404
    db.get.assert_not_called()


async def test_staff_state_admits_admin_only(client, override_user, monkeypatch, consent) -> None:
    monkeypatch.setattr(get_settings(), "feature_journey", "staff")
    _db()
    override_user(make_user())
    assert (await client.get("/journey/profile")).status_code == 404
    override_user(make_user(is_admin=True))
    assert (await client.get("/journey/profile")).status_code == 200


async def test_features_route_still_works(client) -> None:
    resp = await client.get("/journey/features")
    assert resp.status_code == 200
    assert resp.json()["pillars"]["journey"] is True


# ── Minor gate ───────────────────────────────────────────────────────────────


async def test_minor_birth_year_only_is_stored(client, user, consent) -> None:
    db = _db()
    resp = await client.put("/journey/profile", json={"birth_year": MINOR_YEAR})
    assert resp.status_code == 200
    assert resp.json()["profile"] == {"birth_year": MINOR_YEAR, "is_minor": True}
    row = db.add.call_args.args[0]
    assert (row.birth_year, row.is_minor, row.goal) == (MINOR_YEAR, True, None)
    assert row.target_countries == [] and row.fields == [] and row.calendar_token_hash is None
    db.commit.assert_awaited_once()
    consent["grant"].assert_not_called()


@pytest.mark.parametrize(
    "extra",
    [
        {"goal": "undergrad"},
        {"stage": "exploring"},
        {"target_countries": ["US"]},
        {"intake_term": "fall_2027"},
        {"fields": ["Biology"]},
        {"budget_band": "lt_10k"},
    ],
)
async def test_minor_any_other_field_is_refused(client, user, consent, extra) -> None:
    db = _db()
    resp = await client.put(
        "/journey/profile", json={"birth_year": MINOR_YEAR, "consent": True, **extra}
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "minor_blocked"
    row = db.add.call_args.args[0]
    assert row.goal is None and row.stage is None and row.budget_band is None
    assert row.target_countries == [] and row.fields == [] and row.intake_term is None
    consent["grant"].assert_not_called()


async def test_turning_an_adult_profile_into_a_minor_clears_it(client, user, consent) -> None:
    existing = _adult_row(user.id, completed_steps=["master.route"], calendar_token_hash="a" * 64)
    db = _db(existing)
    resp = await client.put("/journey/profile", json={"birth_year": MINOR_YEAR})
    assert resp.status_code == 200
    assert existing.is_minor is True and existing.goal is None
    assert existing.completed_steps == [] and existing.calendar_token_hash is None
    db.add.assert_not_called()


async def test_minor_row_is_locked(client, user, consent) -> None:
    consent["active"] = True
    minor = JourneyProfile(user_id=user.id, birth_year=MINOR_YEAR, is_minor=True, goal=None)
    db = _db(minor)
    resp = await client.put("/journey/profile", json={"birth_year": ADULT_YEAR, "goal": "master"})
    assert resp.status_code == 403
    assert resp.json()["detail"] == "minor_blocked"
    resp = await client.put("/journey/profile", json={"birth_year": MINOR_YEAR})
    assert resp.status_code == 200
    db.commit.assert_not_awaited()
    assert minor.goal is None


async def test_minor_get_profile_shows_only_the_gate(client, user, consent) -> None:
    _db(JourneyProfile(user_id=user.id, birth_year=MINOR_YEAR, is_minor=True, goal=None))
    body = (await client.get("/journey/profile")).json()
    assert body["profile"] == {"birth_year": MINOR_YEAR, "is_minor": True}
    assert body["minors_allowed"] is False


@pytest.mark.parametrize(
    ("years_ago", "minor"), [(16, True), (17, True), (18, True), (19, False), (40, False)]
)
def test_birth_year_is_judged_conservatively(years_ago, minor) -> None:
    today = date(2026, 10, 17)
    assert svc.may_be_minor(2026 - years_ago, today) is minor


@pytest.mark.parametrize(("linked", "status"), [(True, 200), (False, 403)])
async def test_minors_flag_needs_an_active_guardian_link(
    client, user, consent, monkeypatch, linked, status
) -> None:
    from app.services import guardian

    monkeypatch.setattr(get_settings(), "allow_minors", True)
    monkeypatch.setattr(guardian, "has_active_link", AsyncMock(return_value=linked))
    db = _db()
    resp = await client.put(
        "/journey/profile", json={"birth_year": MINOR_YEAR, "consent": True, "goal": "undergrad"}
    )
    assert resp.status_code == status
    row = db.add.call_args.args[0]
    assert row.is_minor is True
    assert row.goal == ("undergrad" if linked else None)


# ── Consent gate ─────────────────────────────────────────────────────────────


async def test_adult_without_consent_is_refused(client, user, consent) -> None:
    db = _db()
    resp = await client.put("/journey/profile", json={"birth_year": ADULT_YEAR, "goal": "master"})
    assert resp.status_code == 403
    assert resp.json()["detail"] == "journey_profile_consent_required"
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


async def test_ticking_consent_records_it_and_saves(client, user, consent) -> None:
    db = _db()
    resp = await client.put(
        "/journey/profile",
        json={
            "birth_year": ADULT_YEAR,
            "consent": True,
            "goal": "phd",
            "stage": "preparing",
            "target_countries": ["us", "DE", "us"],
            "intake_term": "fall_2027",
            "fields": [" Computer\x00 science "],
            "budget_band": "need_full_funding",
        },
        headers={"User-Agent": "pytest"},
    )
    assert resp.status_code == 200, resp.text
    grant = consent["grant"]
    grant.assert_awaited_once()
    assert grant.call_args.args[1:] == (user.id, ConsentPurpose.journey_profile)
    assert grant.call_args.kwargs["user_agent"] == "pytest"
    row = db.add.call_args.args[0]
    assert (row.goal, row.stage, row.is_minor) == ("phd", "preparing", False)
    assert row.target_countries == ["US", "DE"]
    assert row.fields == ["Computer science"]
    assert resp.json()["profile"]["goal"] == "phd"


async def test_existing_consent_allows_partial_update(client, user, consent) -> None:
    consent["active"] = True
    existing = _adult_row(user.id)
    db = _db(existing)
    resp = await client.put(
        "/journey/profile", json={"birth_year": ADULT_YEAR, "stage": "applying"}
    )
    assert resp.status_code == 200
    assert (existing.stage, existing.goal) == ("applying", "master")
    db.commit.assert_awaited_once()
    consent["grant"].assert_not_called()


async def test_goal_is_required_for_a_new_adult_profile(client, user, consent) -> None:
    db = _db()
    resp = await client.put("/journey/profile", json={"birth_year": ADULT_YEAR, "consent": True})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "goal_required"
    consent["grant"].assert_not_called()
    db.add.assert_not_called()


async def test_signup_consents_are_required_for_adults(client, user, consent, monkeypatch) -> None:
    async def _missing(db, user_id):
        return [ConsentPurpose.terms]

    monkeypatch.setattr("app.services.consents.missing_signup_consents", _missing)
    _db()
    resp = await client.put(
        "/journey/profile", json={"birth_year": ADULT_YEAR, "consent": True, "goal": "master"}
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "consent_required"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"goal": "master"},
        {"birth_year": 1800},
        {"birth_year": ADULT_YEAR, "goal": "astronaut"},
        {"birth_year": ADULT_YEAR, "is_minor": False},
        {"birth_year": ADULT_YEAR, "target_countries": ["USA"]},
        {"birth_year": ADULT_YEAR, "target_countries": ["US"] * 11},
        {"birth_year": ADULT_YEAR, "intake_term": "next year"},
        {"birth_year": ADULT_YEAR, "fields": ["x" * 81]},
        {"birth_year": ADULT_YEAR, "budget_band": "rich"},
        {"birth_year": ADULT_YEAR, "stage": "x" * 41},
    ],
)
async def test_profile_validation(client, user, consent, body) -> None:
    db = _db()
    assert (await client.put("/journey/profile", json=body)).status_code == 422
    db.get.assert_not_called()


async def test_get_profile_without_row(client, user, consent) -> None:
    _db()
    body = (await client.get("/journey/profile")).json()
    assert body == {"profile": None, "consent": False, "minors_allowed": False}


async def test_put_profile_is_rate_limited() -> None:
    assert limiter._route_limits.get("app.api.journey.put_profile")
