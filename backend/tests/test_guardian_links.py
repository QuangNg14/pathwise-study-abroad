"""Guardian links and the minors gate: status matrix, invite codes, acceptance, withdrawal,
read-only overview and router gating. DB-free: FakeDB answers statements from a queue."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.auth.clerk import get_current_user
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.journey import GuardianLink, JourneyProfile
from app.rate_limit import limiter
from app.services import guardian

from .conftest import make_user

NOW = datetime.now(UTC)
THIS_YEAR = NOW.year


def res(*, one_or_none=None, scalars=(), first=None, rows=(), scalar=None) -> MagicMock:
    r = MagicMock()
    r.scalar_one_or_none.return_value = one_or_none
    r.scalars.return_value.all.return_value = list(scalars)
    r.scalars.return_value.first.return_value = scalars[0] if scalars else None
    r.first.return_value = first
    r.all.return_value = list(rows)
    r.scalar.return_value = scalar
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

    def ran(self, fragment: str) -> bool:
        return any(fragment in s for s in self.sql)


def profile(birth_year: int | None, *, is_minor: bool = False) -> JourneyProfile:
    return JourneyProfile(
        user_id=uuid.uuid4(), goal="undergrad", birth_year=birth_year, is_minor=is_minor
    )


def link(**kw) -> GuardianLink:
    values = {
        "id": uuid.uuid4(),
        "guardian_user_id": uuid.uuid4(),
        "student_user_id": None,
        "status": "pending",
        "permissions": dict(guardian.DEFAULT_PERMISSIONS),
        "invite_expires_at": NOW + timedelta(days=3),
        "invite_code_hash": "x" * 64,
    }
    values.update(kw)
    return GuardianLink(**values)


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def consent_calls(monkeypatch):
    calls: dict[str, list] = {"grant": [], "withdraw": []}

    async def _grant(db, user_id, purpose, *, ip=None, user_agent=None):
        calls["grant"].append((user_id, purpose.value))
        return SimpleNamespace(id=uuid.uuid4()), True

    async def _withdraw(db, user_id, purpose):
        calls["withdraw"].append((user_id, purpose.value))

    monkeypatch.setattr("app.services.consents.grant", _grant)
    monkeypatch.setattr("app.services.consents.withdraw", _withdraw)
    return calls


# ── Minors gate ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (None, None),
        (profile(None), None),
        (profile(THIS_YEAR - 30), False),
        (profile(THIS_YEAR - 18), False),
        (profile(THIS_YEAR - 17), True),
        (profile(THIS_YEAR - 30, is_minor=True), True),
        (profile(THIS_YEAR - 18, is_minor=True), True),
    ],
)
def test_is_minor_uses_birth_year_and_flag(row, expected) -> None:
    assert guardian.is_minor(row) is expected


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ((res(one_or_none=None),), "unknown"),
        ((res(one_or_none=profile(None)),), "unknown"),
        ((res(one_or_none=profile(THIS_YEAR - 25)),), "adult"),
        ((res(one_or_none=profile(THIS_YEAR - 15)), res()), "minor_blocked"),
        ((res(one_or_none=profile(THIS_YEAR - 15)), res(scalars=[link()])), "minor_linked"),
    ],
)
async def test_minor_status_matrix(results, expected) -> None:
    db = FakeDB(*results)
    assert await guardian.minor_status(db, make_user()) == expected


async def test_active_link_requires_both_consents_in_force() -> None:
    db = FakeDB(res(one_or_none=profile(THIS_YEAR - 15)), res())
    await guardian.minor_status(db, make_user())
    link_sql = db.sql[1]
    assert "guardian_links.status = %(status_1)s" in link_sql
    assert link_sql.count("withdrawn_at IS NULL") == 2
    assert "verified_at IS NOT NULL" in link_sql


@pytest.mark.parametrize(
    ("status", "allow_minors", "reason"),
    [
        ("unknown", False, "birth_year_required"),
        ("unknown", True, "birth_year_required"),
        ("adult", False, None),
        ("adult", True, None),
        ("minor_blocked", False, "minor_blocked"),
        ("minor_blocked", True, "minor_blocked"),
        ("minor_linked", False, "adults_only"),
        ("minor_linked", True, None),
    ],
)
async def test_require_collection_allowed_matrix(monkeypatch, status, allow_minors, reason) -> None:
    async def _status(db, user):
        return status

    monkeypatch.setattr(guardian, "minor_status", _status)
    monkeypatch.setattr(get_settings(), "allow_minors", allow_minors)
    if reason is None:
        assert await guardian.require_collection_allowed(FakeDB(), make_user()) == status
    else:
        with pytest.raises(HTTPException) as exc:
            await guardian.require_collection_allowed(FakeDB(), make_user())
        assert exc.value.status_code == 403
        assert exc.value.detail == reason


# ── Invite codes ─────────────────────────────────────────────────────────────


def test_invite_code_format_and_hash() -> None:
    code = guardian.generate_invite_code()
    assert len(code) == 14 and code.count("-") == 2
    assert not set(code.replace("-", "")) & set("01OI")
    normalized = code.replace("-", "")
    assert guardian.hash_invite_code(code) == hashlib.sha256(normalized.encode()).hexdigest()
    assert guardian.hash_invite_code(f" {code.lower()} ") == guardian.hash_invite_code(code)
    assert guardian.generate_invite_code() != code


async def test_invite_stores_only_hash_and_expires_in_7_days(consent_calls) -> None:
    user = make_user()
    db = FakeDB(res(one_or_none=profile(THIS_YEAR - 45)))
    before = datetime.now(UTC)
    row, code = await guardian.create_invite(db, user, confirm_adult=False)
    after = datetime.now(UTC)
    assert row in db.added
    assert row.invite_code_hash == guardian.hash_invite_code(code)
    assert code not in str(vars(row))
    assert row.status == "pending" and row.student_user_id is None
    assert row.permissions == {"view_progress": True, "view_deadlines": True}
    assert before + timedelta(days=7) <= row.invite_expires_at <= after + timedelta(days=7)
    assert consent_calls["grant"] == [(user.id, "guardian_link")]
    assert row.guardian_consent_id is not None


async def test_invite_refuses_minor_guardian(consent_calls) -> None:
    db = FakeDB(res(one_or_none=profile(THIS_YEAR - 16)))
    with pytest.raises(HTTPException) as exc:
        await guardian.create_invite(db, make_user(), confirm_adult=True)
    assert exc.value.detail == "guardian_must_be_adult"
    assert not db.added and not consent_calls["grant"]


async def test_invite_without_birth_year_needs_adult_confirmation(consent_calls) -> None:
    with pytest.raises(HTTPException) as exc:
        await guardian.create_invite(FakeDB(res()), make_user(), confirm_adult=False)
    assert exc.value.status_code == 403
    assert exc.value.detail == "adult_confirmation_required"

    db = FakeDB(res())
    row, _ = await guardian.create_invite(
        db, make_user(), confirm_adult=True, permissions={"view_deadlines": False}
    )
    assert row.permissions == {"view_progress": True, "view_deadlines": False}


# ── Accept ───────────────────────────────────────────────────────────────────

CODE = "ABCD-EFGH-JKLM"


async def test_accept_links_student_and_clears_code(consent_calls) -> None:
    student = make_user()
    pending = link()
    db = FakeDB(res(one_or_none=pending), res(first=None))
    accepted = await guardian.accept_invite(db, student, CODE.lower())
    assert accepted.status == "active"
    assert accepted.student_user_id == student.id
    assert accepted.verified_method == "invite_code"
    assert accepted.verified_at is not None
    assert accepted.invite_code_hash is None
    assert accepted.student_consent_id is not None
    assert consent_calls["grant"] == [(student.id, "guardian_link")]
    assert "guardian_links.invite_code_hash = " in db.sql[0]
    assert "FOR UPDATE" in db.sql[0]


async def test_accept_looks_up_by_hash_not_code(monkeypatch, consent_calls) -> None:
    captured = {}
    real = guardian.hash_invite_code

    def _spy(code: str) -> str:
        captured["code"] = code
        return real(code)

    monkeypatch.setattr(guardian, "hash_invite_code", _spy)
    db = FakeDB(res(one_or_none=None))
    with pytest.raises(HTTPException) as exc:
        await guardian.accept_invite(db, make_user(), CODE)
    assert exc.value.status_code == 404 and exc.value.detail == "invite_not_found"
    assert captured["code"] == "ABCDEFGHJKLM"
    assert CODE not in db.sql[0] and "ABCDEFGHJKLM" not in db.sql[0]


async def test_accept_rejects_malformed_code_without_query(consent_calls) -> None:
    db = FakeDB()
    with pytest.raises(HTTPException) as exc:
        await guardian.accept_invite(db, make_user(), "short")
    assert exc.value.status_code == 404
    assert not db.sql


async def test_accept_rejects_expired_code(consent_calls) -> None:
    db = FakeDB(res(one_or_none=link(invite_expires_at=NOW - timedelta(minutes=1))))
    with pytest.raises(HTTPException) as exc:
        await guardian.accept_invite(db, make_user(), CODE)
    assert exc.value.status_code == 410 and exc.value.detail == "invite_expired"
    assert not consent_calls["grant"]


async def test_accept_refuses_self_link(consent_calls) -> None:
    user = make_user()
    db = FakeDB(res(one_or_none=link(guardian_user_id=user.id)))
    with pytest.raises(HTTPException) as exc:
        await guardian.accept_invite(db, user, CODE)
    assert exc.value.status_code == 400 and exc.value.detail == "self_link"
    assert not consent_calls["grant"]


async def test_accept_refuses_duplicate_active_link(consent_calls) -> None:
    db = FakeDB(res(one_or_none=link()), res(first=(uuid.uuid4(),)))
    with pytest.raises(HTTPException) as exc:
        await guardian.accept_invite(db, make_user(), CODE)
    assert exc.value.status_code == 409


# ── Withdrawal ───────────────────────────────────────────────────────────────


def _active_link(guardian_id: uuid.UUID, student_id: uuid.UUID) -> GuardianLink:
    return link(
        guardian_user_id=guardian_id,
        student_user_id=student_id,
        status="active",
        invite_code_hash=None,
        verified_at=NOW,
        verified_method="invite_code",
    )


@pytest.mark.parametrize("caller", ["guardian", "student"])
async def test_withdraw_by_either_party_deletes_minor_journey_data(consent_calls, caller) -> None:
    parent, child = make_user(), make_user()
    row = _active_link(parent.id, child.id)
    db = FakeDB(
        res(one_or_none=row),
        res(one_or_none=profile(THIS_YEAR - 15)),
        res(),  # no other active link covers the student
        res(),  # DELETE activities
        res(),  # DELETE honors
        res(),  # UPDATE journey_profiles
        res(first=None),  # caller has no other open link
    )
    who = parent if caller == "guardian" else child
    out = await guardian.withdraw_link(db, who, row.id)
    assert out.status == "withdrawn" and out.withdrawn_at is not None
    assert db.ran("DELETE FROM activities WHERE activities.user_id = ")
    assert db.ran("DELETE FROM honors WHERE honors.user_id = ")
    update = next(s for s in db.sql if s.startswith("UPDATE journey_profiles"))
    for cleared in ("stage=", "target_countries=", "fields=", "budget_band=", "intake_term="):
        assert cleared in update
    assert "birth_year" not in update and "is_minor" not in update
    assert consent_calls["withdraw"] == [(who.id, "guardian_link")]


async def test_withdraw_keeps_adult_student_data(consent_calls) -> None:
    parent, student = make_user(), make_user()
    row = _active_link(parent.id, student.id)
    db = FakeDB(res(one_or_none=row), res(one_or_none=profile(THIS_YEAR - 20)), res(first=None))
    await guardian.withdraw_link(db, parent, row.id)
    assert not db.ran("DELETE FROM")


async def test_withdraw_keeps_data_while_another_guardian_link_is_active(consent_calls) -> None:
    parent, child = make_user(), make_user()
    row = _active_link(parent.id, child.id)
    other = _active_link(uuid.uuid4(), child.id)
    db = FakeDB(
        res(one_or_none=row),
        res(one_or_none=profile(THIS_YEAR - 15)),
        res(scalars=[other]),
        res(first=(uuid.uuid4(),)),
    )
    await guardian.withdraw_link(db, parent, row.id)
    assert not db.ran("DELETE FROM")
    assert consent_calls["withdraw"] == []


async def test_withdraw_unknown_or_foreign_link_is_404(consent_calls) -> None:
    db = FakeDB(res(one_or_none=None))
    with pytest.raises(HTTPException) as exc:
        await guardian.withdraw_link(db, make_user(), uuid.uuid4())
    assert exc.value.status_code == 404
    assert "guardian_links.guardian_user_id = " in db.sql[0]
    assert "guardian_links.student_user_id = " in db.sql[0]


async def test_withdraw_pending_invite_only_cancels_it(consent_calls) -> None:
    parent = make_user()
    row = link(guardian_user_id=parent.id)
    db = FakeDB(res(one_or_none=row), res(first=None))
    out = await guardian.withdraw_link(db, parent, row.id)
    assert out.status == "withdrawn" and out.invite_code_hash is None
    assert not db.ran("DELETE FROM")


# ── Overview ─────────────────────────────────────────────────────────────────


async def test_overview_requires_active_link() -> None:
    db = FakeDB(res())
    with pytest.raises(HTTPException) as exc:
        await guardian.student_overview(db, make_user(), uuid.uuid4())
    assert exc.value.status_code == 404
    assert "guardian_links.status = " in db.sql[0]
    assert db.sql[0].count("withdrawn_at IS NULL") == 2


async def test_overview_requires_view_progress() -> None:
    parent, child = make_user(), make_user()
    row = _active_link(parent.id, child.id)
    row.permissions = {"view_progress": False, "view_deadlines": True}
    with pytest.raises(HTTPException) as exc:
        await guardian.student_overview(FakeDB(res(scalars=[row])), parent, child.id)
    assert exc.value.status_code == 403 and exc.value.detail == "permission_denied"


async def test_overview_is_counts_and_deadlines_only() -> None:
    parent, child = make_user(), make_user()
    row = _active_link(parent.id, child.id)
    future = (NOW + timedelta(days=30)).date().isoformat()
    past = (NOW - timedelta(days=30)).date().isoformat()
    db = FakeDB(
        res(scalars=[row]),
        res(scalar=4),
        res(scalar=2),
        res(scalar=3),
        res(scalar=6),
        res(
            rows=[
                (
                    "BSc Computer Science",
                    "Example University",
                    [{"name": "EA", "deadline": future}, {"name": "Old", "deadline": past}],
                )
            ]
        ),
    )
    out = await guardian.student_overview(db, parent, child.id)
    assert out["counts"] == {
        "activities": 4,
        "honors": 2,
        "application_documents": 3,
        "shortlist_items": 6,
    }
    assert out["deadlines"] == [
        {
            "program": "BSc Computer Science",
            "institution": "Example University",
            "round": "EA",
            "deadline": future,
        }
    ]
    every_sql = " ".join(db.sql)
    assert "document_versions" not in every_sql
    assert "body" not in every_sql and "prompt_text" not in every_sql
    assert "application_documents.title" not in every_sql
    assert "SELECT count(*) AS count_1 FROM application_documents" in every_sql


async def test_overview_omits_deadlines_without_permission() -> None:
    parent, child = make_user(), make_user()
    row = _active_link(parent.id, child.id)
    row.permissions = {"view_progress": True, "view_deadlines": False}
    db = FakeDB(res(scalars=[row]), res(scalar=0), res(scalar=0), res(scalar=0), res(scalar=0))
    out = await guardian.student_overview(db, parent, child.id)
    assert out["deadlines"] is None
    assert not db.ran("programs.rounds")


# ── Router ───────────────────────────────────────────────────────────────────


@pytest.fixture
def pillar(monkeypatch):
    def _set(state: str) -> None:
        monkeypatch.setattr(get_settings(), "feature_undergrad", state)

    _set("on")
    yield _set
    app.dependency_overrides.clear()


def _serve(user, db) -> None:
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db


async def test_guardian_routes_hidden_when_pillar_off(client, pillar) -> None:
    pillar("off")
    _serve(make_user(), FakeDB())
    assert (await client.get("/guardian/links")).status_code == 404
    assert (await client.post("/guardian/accept", json={"code": CODE})).status_code == 404


async def test_guardian_routes_reject_anonymous(client, pillar) -> None:
    assert (await client.get("/guardian/links")).status_code == 401
    assert (await client.post("/guardian/invite", json={})).status_code == 401


async def test_invite_endpoint_shows_code_once(client, pillar, consent_calls) -> None:
    db = FakeDB(res(one_or_none=profile(THIS_YEAR - 40)))
    _serve(make_user(), db)
    resp = await client.post("/guardian/invite", json={})
    assert resp.status_code == 201
    body = resp.json()
    assert resp.headers["cache-control"] == "no-store"
    assert db.added[0].invite_code_hash == guardian.hash_invite_code(body["code"])
    db.commit.assert_awaited()


async def test_invite_endpoint_rejects_unknown_fields(client, pillar) -> None:
    _serve(make_user(), FakeDB())
    resp = await client.post("/guardian/invite", json={"confirm_adult": True, "role": "admin"})
    assert resp.status_code == 422


async def test_links_endpoint_lists_both_sides(client, pillar) -> None:
    me = make_user()
    as_guardian = _active_link(me.id, uuid.uuid4())
    as_student = _active_link(uuid.uuid4(), me.id)
    expired = link(guardian_user_id=me.id, invite_expires_at=NOW - timedelta(days=1))
    db = FakeDB(
        res(
            rows=[
                (as_guardian, me.email, "kid@test.local"),
                (as_student, "parent@test.local", me.email),
                (expired, me.email, None),
            ]
        )
    )
    _serve(me, db)
    items = (await client.get("/guardian/links")).json()["items"]
    assert [i["role"] for i in items] == ["guardian", "student", "guardian"]
    assert items[0]["counterpart_email"] == "kid@test.local"
    assert items[1]["counterpart_email"] == "parent@test.local"
    assert items[2]["status"] == "expired"
    assert "invite_code_hash" not in str(items)
