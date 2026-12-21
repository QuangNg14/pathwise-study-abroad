"""Public catalog serves only verified rows; admin curation is role-gated. DB-free."""

import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from app.database import get_db
from app.main import app
from app.models.catalog import CalendarEvent, Institution, Program, Scholarship
from app.models.user_role import UserRole
from app.rate_limit import limiter
from app.services import catalog as svc

from .conftest import make_user

VERIFIED = datetime(2026, 10, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _reset():
    limiter.reset()
    yield
    limiter.reset()
    app.dependency_overrides.clear()


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))


def _db(*results) -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock(side_effect=list(results) or None)
    db.commit = AsyncMock()
    db.get = AsyncMock(return_value=None)
    app.dependency_overrides[get_db] = lambda: db
    return db


def _scalars(rows) -> MagicMock:
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    return result


def _tuples(rows) -> MagicMock:
    result = MagicMock()
    result.tuples.return_value.all.return_value = rows
    return result


def _scholarship(**kw) -> Scholarship:
    return Scholarship(
        id=kw.get("id", uuid.uuid4()),
        slug=kw.get("slug", "chevening"),
        name=kw.get("name", "Chevening Scholarships"),
        provider="FCDO",
        countries=["GB"],
        levels=["master"],
        fields=[],
        coverage="full",
        next_deadline=kw.get("next_deadline", date(2026, 11, 4)),
        url="https://www.chevening.org/scholarships/",
        source_url="https://www.chevening.org/scholarships/",
        verified_at=kw.get("verified_at", VERIFIED),
    )


def _institution() -> Institution:
    return Institution(
        id=uuid.uuid4(), name="Purdue University", country="US", verified_at=VERIFIED
    )


def _program(inst: Institution, rounds) -> Program:
    return Program(
        id=uuid.uuid4(),
        institution_id=inst.id,
        level="master",
        name="MS Computer Science",
        rounds=rounds,
        url="https://www.cs.purdue.edu/graduate/",
        source_url="https://www.cs.purdue.edu/graduate/admission/",
        verified_at=VERIFIED,
    )


# ── Verified-only WHERE clauses ──────────────────────────────────────────────


def test_scholarship_query_is_verified_only_with_every_filter() -> None:
    sql = _sql(
        svc.scholarships_query(
            country="GB",
            level="master",
            field="Engineering",
            coverage="full",
            upcoming_from=date(2026, 10, 17),
        )
    )
    assert "scholarships.verified_at IS NOT NULL" in sql
    assert "scholarships.countries @>" in sql and "scholarships.levels @>" in sql
    assert "cardinality(scholarships.fields)" in sql
    assert "scholarships.next_deadline >=" in sql
    assert "NULLS LAST" in sql
    assert "verified_at IS NOT NULL" in _sql(svc.scholarships_query())


def test_program_query_requires_program_and_institution_verified() -> None:
    sql = _sql(svc.programs_query(level="master", field="data", country="US"))
    assert "programs.verified_at IS NOT NULL" in sql
    assert "institutions.verified_at IS NOT NULL" in sql
    assert "programs.field ILIKE" in sql and "institutions.country =" in sql


def test_institution_query_is_verified_only_and_escapes_like() -> None:
    stmt = svc.institutions_query(q="50%_off", country="US")
    assert "institutions.verified_at IS NOT NULL" in _sql(stmt)
    assert "%50\\%\\_off%" in stmt.compile(dialect=postgresql.dialect()).params.values()


async def test_load_calendar_filters_every_source_by_verified_at() -> None:
    db = _db(_scalars([]), _tuples([]), _scalars([]))
    await svc.load_calendar(db, date(2026, 10, 17), date(2027, 10, 17))
    statements = [_sql(c.args[0]) for c in db.execute.call_args_list]
    assert len(statements) == 3
    assert "scholarships.verified_at IS NOT NULL" in statements[0]
    assert "programs.verified_at IS NOT NULL" in statements[1]
    assert "calendar_events.verified_at IS NOT NULL" in statements[2]


async def test_user_calendar_reads_only_the_owner_shortlist() -> None:
    owner = uuid.uuid4()
    sch_id = uuid.uuid4()
    shortlist = MagicMock()
    shortlist.tuples.return_value.all.return_value = [("scholarship", sch_id)]
    db = _db(shortlist, _scalars([_scholarship(id=sch_id)]))
    items = await svc.load_user_calendar(db, owner, date(2026, 10, 1), date(2027, 10, 1))
    first = db.execute.call_args_list[0].args[0]
    assert "shortlist_items.user_id =" in _sql(first)
    assert owner in first.compile().params.values()
    assert "scholarships.verified_at IS NOT NULL" in _sql(db.execute.call_args_list[1].args[0])
    assert [i.ref_id for i in items] == [str(sch_id)]


# ── Calendar merge ───────────────────────────────────────────────────────────


def test_calendar_items_merge_sorted_with_sources() -> None:
    inst = _institution()
    program = _program(
        inst,
        [
            {"name": "Fall 2027", "deadline": "2026-12-01"},
            {"name": "No date", "deadline": None},
            {"name": "Bad", "deadline": "soon"},
            "not a dict",
        ],
    )
    event = CalendarEvent(
        id=uuid.uuid4(),
        kind="test",
        title="IELTS results",
        starts_on=date(2026, 11, 20),
        source_url="https://ielts.org",
        verified_at=VERIFIED,
    )
    items = svc.merge_items(
        [
            *svc.scholarship_items([_scholarship(), _scholarship(next_deadline=None)]),
            *svc.program_items([(program, inst)]),
            *svc.event_items([event]),
        ],
        date(2026, 10, 17),
        date(2027, 10, 17),
    )
    assert [(i.day.isoformat(), i.kind) for i in items] == [
        ("2026-11-04", "scholarship"),
        ("2026-11-20", "test"),
        ("2026-12-01", "program_round"),
    ]
    assert all(i.source_url and i.verified_at for i in items)
    assert items[2].title == "Purdue University, MS Computer Science: Fall 2027"
    assert items[2].levels == ("master",)
    again = svc.program_items([(program, inst)])
    assert again[0].uid == items[2].uid


def test_merge_drops_items_outside_the_window() -> None:
    items = svc.scholarship_items([_scholarship(next_deadline=date(2025, 1, 1))])
    assert svc.merge_items(items, date(2026, 1, 1), date(2027, 1, 1)) == []


# ── Public endpoints ─────────────────────────────────────────────────────────


async def test_scholarships_endpoint_serves_verified_rows(client) -> None:
    db = _db(_scalars([_scholarship()]))
    resp = await client.get(
        "/catalog/scholarships", params={"country": "gb", "level": "master", "upcoming": "true"}
    )
    assert resp.status_code == 200
    item = resp.json()["items"][0]
    assert item["slug"] == "chevening" and item["verified_at"].startswith("2026-10-01")
    assert item["source_url"] and item["next_deadline"] == "2026-11-04"
    stmt = db.execute.call_args.args[0]
    assert "scholarships.verified_at IS NOT NULL" in _sql(stmt)
    assert ["GB"] in stmt.compile(dialect=postgresql.dialect()).params.values()
    assert resp.headers["cache-control"].startswith("public")


@pytest.mark.parametrize(
    "params",
    [
        {"level": "diploma"},
        {"coverage": "everything"},
        {"country": "USA"},
        {"limit": 500},
        {"field": "x" * 81},
    ],
)
async def test_scholarship_filters_are_validated(client, params) -> None:
    db = _db()
    assert (await client.get("/catalog/scholarships", params=params)).status_code == 422
    db.execute.assert_not_called()


async def test_programs_and_institutions_endpoints(client) -> None:
    inst = _institution()
    program = _program(inst, [{"name": "Fall 2027", "deadline": "2026-12-01"}])
    _db(_tuples([(program, inst)]))
    resp = await client.get("/catalog/programs", params={"level": "master", "country": "us"})
    assert resp.status_code == 200
    assert resp.json()["items"][0]["institution"]["name"] == "Purdue University"
    _db(_scalars([inst]))
    resp = await client.get("/catalog/institutions", params={"q": "purdue"})
    assert resp.json()["items"][0]["country"] == "US"
    assert (await client.get("/catalog/institutions", params={"q": "p"})).status_code == 422


async def test_calendar_endpoint_and_public_ics(client) -> None:
    # These endpoints filter by the current date, so a fixed deadline would expire.
    rows = [_scholarship(next_deadline=date.today() + timedelta(days=30))]
    _db(_scalars(rows), _tuples([]), _scalars([]))
    resp = await client.get("/catalog/calendar")
    assert resp.status_code == 200
    item = resp.json()["items"][0]
    assert set(item) >= {"date", "title", "source_url", "verified_at", "uid"}

    _db(_scalars(rows), _tuples([]), _scalars([]))
    resp = await client.get("/catalog/calendar.ics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/calendar")
    assert resp.headers["cache-control"] == "public, max-age=3600"
    assert resp.text.startswith("BEGIN:VCALENDAR\r\n")
    assert "SUMMARY:Chevening Scholarships" in resp.text


@pytest.mark.parametrize(
    "route",
    [
        "app.api.catalog.list_scholarships",
        "app.api.catalog.list_programs",
        "app.api.catalog.list_institutions",
        "app.api.catalog.calendar",
        "app.api.catalog.calendar_ics",
        "app.api.catalog.admin_verify",
        "app.api.catalog.admin_unverify",
    ],
)
def test_catalog_routes_are_rate_limited(route) -> None:
    assert limiter._route_limits.get(route)


# ── Admin curation ───────────────────────────────────────────────────────────

ADMIN_ROUTES = [
    ("GET", "/catalog/admin/pending"),
    ("POST", "/catalog/admin/scholarship/{id}/verify"),
    ("POST", "/catalog/admin/program/{id}/unverify"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
async def test_curation_requires_admin(client, override_user, method, path) -> None:
    db = _db()
    url = path.replace("{id}", str(uuid.uuid4()))
    assert (await client.request(method, url)).status_code in (401, 403)
    moderator = make_user()
    moderator.roles = [UserRole(role="content_moderator", scope="")]
    override_user(moderator)
    assert (await client.request(method, url)).status_code == 403
    override_user(make_user())
    assert (await client.request(method, url)).status_code == 403
    db.get.assert_not_called()
    db.execute.assert_not_called()


@pytest.mark.parametrize(
    ("kind", "model"),
    [
        ("scholarship", Scholarship),
        ("program", Program),
        ("institution", Institution),
        ("event", CalendarEvent),
    ],
)
async def test_admin_verify_publishes_and_unverify_hides(
    client, override_user, kind, model
) -> None:
    override_user(make_user(is_admin=True))
    row = model(id=uuid.uuid4(), verified_at=None, needs_review=True)
    db = _db()
    db.get = AsyncMock(return_value=row)
    resp = await client.post(f"/catalog/admin/{kind}/{row.id}/verify")
    assert resp.status_code == 200
    assert row.verified_at is not None and row.needs_review is False
    assert db.get.call_args.args[0] is model
    resp = await client.post(f"/catalog/admin/{kind}/{row.id}/unverify")
    assert resp.json()["verified_at"] is None and row.verified_at is None
    assert db.commit.await_count == 2


async def test_admin_verify_unknown_row_or_kind(client, override_user) -> None:
    override_user(make_user(is_admin=True))
    _db()
    missing = await client.post(f"/catalog/admin/scholarship/{uuid.uuid4()}/verify")
    assert missing.status_code == 404
    assert (await client.post(f"/catalog/admin/user/{uuid.uuid4()}/verify")).status_code == 422
    assert (await client.post("/catalog/admin/scholarship/not-a-uuid/verify")).status_code == 422


async def test_admin_pending_lists_unverified_and_flagged(client, override_user) -> None:
    override_user(make_user(is_admin=True))
    row = _scholarship(verified_at=None)
    row.needs_review = False
    db = _db(_scalars([row]), _scalars([]), _scalars([]), _scalars([]))
    resp = await client.get("/catalog/admin/pending")
    assert resp.status_code == 200
    assert resp.json()["items"][0]["kind"] == "scholarship"
    sql = _sql(db.execute.call_args_list[0].args[0])
    assert "scholarships.verified_at IS NULL OR scholarships.needs_review IS true" in sql
