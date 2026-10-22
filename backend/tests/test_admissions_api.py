"""Admissions studio API: pillar and auth gates, the minors gate on every write, Common App
limits and caps, ownership and reorder. DB-free: FakeDB answers statements from a queue."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from app.auth.clerk import get_current_user
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.admissions import Activity, Honor
from app.rate_limit import limiter

from .conftest import make_user


def res(*, one_or_none=None, scalars=(), one=None, rows=()) -> MagicMock:
    r = MagicMock()
    r.scalar_one_or_none.return_value = one_or_none
    r.scalars.return_value.all.return_value = list(scalars)
    r.scalars.return_value.first.return_value = scalars[0] if scalars else None
    r.one.return_value = one
    r.all.return_value = list(rows)
    return r


class FakeDB:
    def __init__(self, *results: MagicMock):
        self.results = list(results)
        self.sql: list[str] = []
        self.added: list = []
        self.add = MagicMock(side_effect=self.added.append)
        self.flush = AsyncMock()
        self.commit = AsyncMock()
        self.refresh = AsyncMock()
        self.delete = AsyncMock()
        self.rollback = AsyncMock()

    async def execute(self, stmt, params=None):
        self.sql.append(" ".join(str(stmt.compile(dialect=postgresql.dialect())).split()))
        return self.results.pop(0) if self.results else res()


ME = make_user()
ACTIVITY = {"category": "research", "role": "Lead", "org": "Lab", "grades": [11, 12]}
HONOR = {"title": "HSG Quoc gia", "level": "national", "grades": [12]}


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def gate(monkeypatch):
    """Pillar on; minors gate and journey consent controllable per test (default: allowed)."""
    monkeypatch.setattr(get_settings(), "feature_undergrad", "on")
    monkeypatch.setattr(get_settings(), "allow_minors", False)
    state = {"status": "adult", "consent": True}

    async def _status(db, user):
        return state["status"]

    async def _consent(db, user_id, purpose):
        return SimpleNamespace(id=uuid.uuid4()) if state["consent"] else None

    monkeypatch.setattr("app.services.guardian.minor_status", _status)
    monkeypatch.setattr("app.services.admissions.active_consent", _consent)
    monkeypatch.setattr("app.api.admissions.active_consent", _consent)
    yield state
    app.dependency_overrides.clear()


def serve(db: FakeDB, user=ME) -> FakeDB:
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db
    return db


def _owned_activity(**kw) -> Activity:
    values = {
        "id": uuid.uuid4(),
        "user_id": ME.id,
        "category": "research",
        "role": "",
        "org": "",
        "grades": [],
        "desc_150": "",
        "position": 0,
    }
    values.update(kw)
    return Activity(**values)


# ── Gates ────────────────────────────────────────────────────────────────────


async def test_pillar_off_hides_admissions(client, gate, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "feature_undergrad", "off")
    serve(FakeDB())
    assert (await client.get("/admissions/activities")).status_code == 404
    assert (await client.post("/admissions/activities", json=ACTIVITY)).status_code == 404


async def test_anonymous_is_401(client, gate) -> None:
    assert (await client.get("/admissions/status")).status_code == 401
    assert (await client.post("/admissions/honors", json=HONOR)).status_code == 401


WRITES = [
    ("POST", "/admissions/activities", ACTIVITY),
    ("PUT", f"/admissions/activities/{uuid.uuid4()}", ACTIVITY),
    ("PATCH", "/admissions/activities/order", {"ids": [str(uuid.uuid4())]}),
    ("POST", "/admissions/honors", HONOR),
    ("PUT", f"/admissions/honors/{uuid.uuid4()}", HONOR),
    (
        "POST",
        "/admissions/school-list/suggest",
        {"gpa_band": "8_to_9", "budget_band": "30k_50k"},
    ),
]

MATRIX = [
    ("unknown", False, "birth_year_required"),
    ("unknown", True, "birth_year_required"),
    ("adult", False, None),
    ("adult", True, None),
    ("minor_blocked", False, "minor_blocked"),
    ("minor_blocked", True, "minor_blocked"),
    ("minor_linked", False, "adults_only"),
    ("minor_linked", True, None),
]


@pytest.mark.parametrize(("status", "allow_minors", "detail"), MATRIX)
@pytest.mark.parametrize(("method", "path", "body"), WRITES, ids=lambda v: str(v)[:40])
async def test_minor_gate_on_every_write(
    client, gate, monkeypatch, method, path, body, status, allow_minors, detail
) -> None:
    gate["status"] = status
    monkeypatch.setattr(get_settings(), "allow_minors", allow_minors)
    db = serve(FakeDB(res(one=(0, None))))
    resp = await client.request(method, path, json=body)
    if detail:
        assert resp.status_code == 403
        assert resp.json()["detail"] == detail
        assert db.sql == [] and db.added == []
        db.commit.assert_not_awaited()
    else:
        assert resp.status_code != 403, resp.text


async def test_writes_need_journey_consent(client, gate) -> None:
    gate["consent"] = False
    db = serve(FakeDB())
    resp = await client.post("/admissions/activities", json=ACTIVITY)
    assert resp.status_code == 403
    assert resp.json()["detail"] == "journey_consent_required"
    assert db.added == []


async def test_delete_is_never_gated(client, gate) -> None:
    gate["status"] = "minor_blocked"
    row = _owned_activity()
    db = serve(FakeDB(res(one_or_none=row)))
    resp = await client.delete(f"/admissions/activities/{row.id}")
    assert resp.status_code == 204
    db.delete.assert_awaited_once_with(row)
    db.commit.assert_awaited()


@pytest.mark.parametrize(
    ("status", "allow_minors", "consent", "reason"),
    [
        ("unknown", False, True, "birth_year_required"),
        ("minor_blocked", False, True, "minor_blocked"),
        ("minor_linked", False, True, "adults_only"),
        ("minor_linked", True, True, None),
        ("adult", False, False, "journey_consent_required"),
        ("adult", False, True, None),
    ],
)
async def test_status_reports_gate(
    client, gate, monkeypatch, status, allow_minors, consent, reason
) -> None:
    gate.update(status=status, consent=consent)
    monkeypatch.setattr(get_settings(), "allow_minors", allow_minors)
    serve(FakeDB())
    body = (await client.get("/admissions/status")).json()
    assert body["minor_status"] == status
    assert body["blocked_reason"] == reason
    assert body["can_write"] is (reason is None)
    assert body["limits"]["activities"] == 10 and body["limits"]["honors"] == 5
    assert "research" in body["categories"] and body["grade_levels"] == [9, 10, 11, 12, 13]


# ── Common App limits ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "override",
    [
        {"role": "x" * 51},
        {"org": "x" * 101},
        {"desc_150": "x" * 151},
        {"grades": [8]},
        {"grades": [9, 10, 11, 12, 13, 9]},
        {"hours_week": 169},
        {"hours_week": -1},
        {"weeks_year": 53},
        {"category": "hobby"},
        {"impact_metric": "x" * 201},
        {"user_id": str(uuid.uuid4())},
    ],
    ids=lambda v: next(iter(v)),
)
async def test_activity_limits_rejected(client, gate, override) -> None:
    db = serve(FakeDB())
    resp = await client.post("/admissions/activities", json={**ACTIVITY, **override})
    assert resp.status_code == 422
    assert db.added == []


async def test_activity_at_limits_is_accepted_and_cleaned(client, gate) -> None:
    # NFD input: 150 base letters plus combining marks still counts as 150 characters.
    nfd_desc = "e\u0302" * 150
    db = serve(FakeDB(res(one=(9, 11))))
    body = {
        **ACTIVITY,
        "role": "R" * 50,
        "org": "Câu lạc bộ\x00 Robotics\n  Hà Nội",
        "desc_150": nfd_desc,
        "grades": [13, 9, 9],
        "hours_week": 168,
        "weeks_year": 52,
    }
    resp = await client.post("/admissions/activities", json=body)
    assert resp.status_code == 201, resp.text
    row = db.added[0]
    assert row.user_id == ME.id
    assert row.position == 12
    assert row.org == "Câu lạc bộ Robotics Hà Nội"
    assert row.desc_150 == "\u00ea" * 150
    assert row.grades == [9, 13]
    assert row.category == "research"


async def test_activity_cap_is_10(client, gate) -> None:
    db = serve(FakeDB(res(one=(10, 9))))
    resp = await client.post("/admissions/activities", json=ACTIVITY)
    assert resp.status_code == 409 and resp.json()["detail"] == "activity_limit"
    assert db.added == []
    assert "activities.user_id = " in db.sql[0]


@pytest.mark.parametrize(
    "override",
    [{"title": "x" * 101}, {"title": "  "}, {"level": "state"}, {"grades": [14]}],
    ids=lambda v: next(iter(v)),
)
async def test_honor_limits_rejected(client, gate, override) -> None:
    serve(FakeDB())
    resp = await client.post("/admissions/honors", json={**HONOR, **override})
    assert resp.status_code == 422


async def test_honor_cap_is_5(client, gate) -> None:
    db = serve(FakeDB(res(one=(5, 4))))
    resp = await client.post("/admissions/honors", json=HONOR)
    assert resp.status_code == 409 and resp.json()["detail"] == "honor_limit"
    assert db.added == []


async def test_honor_create(client, gate) -> None:
    db = serve(FakeDB(res(one=(0, None))))
    resp = await client.post("/admissions/honors", json={**HONOR, "title": "x" * 100})
    assert resp.status_code == 201
    row = db.added[0]
    assert isinstance(row, Honor) and row.position == 0 and row.level == "national"
    assert resp.json()["title"] == "x" * 100


# ── Ownership ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path", "body", "detail"),
    [
        ("PUT", "/admissions/activities/{id}", ACTIVITY, "activity_not_found"),
        ("DELETE", "/admissions/activities/{id}", None, "activity_not_found"),
        ("PUT", "/admissions/honors/{id}", HONOR, "honor_not_found"),
        ("DELETE", "/admissions/honors/{id}", None, "honor_not_found"),
    ],
)
async def test_other_users_rows_are_404(client, gate, method, path, body, detail) -> None:
    db = serve(FakeDB(res(one_or_none=None)))
    resp = await client.request(method, path.format(id=uuid.uuid4()), json=body)
    assert resp.status_code == 404 and resp.json()["detail"] == detail
    table = "honors" if "honors" in path else "activities"
    assert f"{table}.user_id = " in db.sql[0]
    db.delete.assert_not_awaited()
    db.commit.assert_not_awaited()


async def test_update_owned_activity(client, gate) -> None:
    row = _owned_activity(role="Old")
    db = serve(FakeDB(res(one_or_none=row)))
    resp = await client.put(
        f"/admissions/activities/{row.id}", json={**ACTIVITY, "desc_150": "Built a robot"}
    )
    assert resp.status_code == 200
    assert row.role == "Lead" and row.desc_150 == "Built a robot"
    db.commit.assert_awaited()


async def test_list_activities_scoped_to_caller(client, gate) -> None:
    rows = [_owned_activity(position=0), _owned_activity(position=1)]
    db = serve(FakeDB(res(scalars=rows)))
    body = (await client.get("/admissions/activities")).json()
    assert [i["id"] for i in body["items"]] == [str(r.id) for r in rows]
    assert body["limit"] == 10
    assert "activities.user_id = " in db.sql[0]
    assert "ORDER BY activities.position" in db.sql[0]


# ── Reorder ──────────────────────────────────────────────────────────────────


async def test_reorder_sets_positions(client, gate) -> None:
    a, b, c = _owned_activity(position=0), _owned_activity(position=1), _owned_activity(position=2)
    serve(FakeDB(res(scalars=[a, b, c])))
    resp = await client.patch(
        "/admissions/activities/order", json={"ids": [str(c.id), str(a.id), str(b.id)]}
    )
    assert resp.status_code == 200
    assert (c.position, a.position, b.position) == (0, 1, 2)


async def test_reorder_with_foreign_id_is_404(client, gate) -> None:
    a = _owned_activity()
    db = serve(FakeDB(res(scalars=[a])))
    resp = await client.patch(
        "/admissions/activities/order", json={"ids": [str(a.id), str(uuid.uuid4())]}
    )
    assert resp.status_code == 404 and resp.json()["detail"] == "activity_not_found"
    assert a.position == 0
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("ids", ["missing", "duplicate"])
async def test_reorder_must_list_each_activity_once(client, gate, ids) -> None:
    a, b = _owned_activity(position=0), _owned_activity(position=1)
    serve(FakeDB(res(scalars=[a, b])))
    order = [str(b.id)] if ids == "missing" else [str(b.id), str(b.id)]
    resp = await client.patch("/admissions/activities/order", json={"ids": order})
    assert resp.status_code == 422 and resp.json()["detail"] == "order_mismatch"
    assert (a.position, b.position) == (0, 1)
