"""Career pillar hub and expert workflow endpoints (DB-free)."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.auth.clerk import get_current_user, get_current_user_optional
from app.database import get_db
from app.main import app
from app.models.user import User, UserTier
from app.models.user_role import UserRole
from app.services import pillars as svc
from app.services.entitlements import entitlements_for

from .conftest import make_user

NOW = datetime(2026, 10, 15, tzinfo=UTC)
PILLAR = {"slug": "data", "name": "Data", "sort_order": 2}


def _entry(**overrides) -> dict:
    row = {
        "id": uuid.uuid4(),
        "pillar_slug": "data",
        "stage": "break_in",
        "title": "Pick one analytics stack",
        "summary": "Depth beats breadth.",
        "body_md": "Learn SQL first.",
        "min_level": "free",
        "status": "verified",
        "sort_order": 0,
        "author_id": None,
        "verifier_id": None,
        "verified_at": NOW,
        "review_note": None,
        "seed_key": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    row.update(overrides)
    return row


def _result(rows: list[dict] | None = None, first=None) -> MagicMock:
    result = MagicMock()
    result.mappings.return_value.all.return_value = rows or []
    result.mappings.return_value.first.return_value = (rows or [None])[0]
    result.first.return_value = first
    return result


def _db(*results: MagicMock) -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock(side_effect=list(results))
    db.commit = AsyncMock()
    return db


def _with_roles(*grants: tuple[str, str], **kwargs) -> User:
    user = make_user(**kwargs)
    user.roles = [UserRole(role=role, scope=scope) for role, scope in grants]
    return user


@pytest.fixture
def as_user():
    def _apply(user: User | None, db: MagicMock) -> MagicMock:
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_current_user_optional] = lambda: user
        app.dependency_overrides[get_db] = lambda: db
        return db

    yield _apply
    app.dependency_overrides.clear()


# ── Service helpers ──────────────────────────────────────────────────────────


def test_entry_level_defaults_to_free_for_unknown_or_anonymous() -> None:
    assert svc.entry_level({"min_level": "pro"}).name == "pro"
    assert svc.entry_level({"min_level": "bogus"}).name == "free"
    assert svc.entry_level({"min_level": "anonymous"}).name == "free"


def test_public_entry_gates_body_by_level() -> None:
    free = make_user()
    row = _entry(min_level="pro")
    locked = svc.public_entry(
        row, [{"kind": "track", "ref": "x", "label": ""}], free, entitlements_for(free)
    )
    assert locked["locked"] and locked["required_level"] == "pro"
    assert locked["body_md"] is None and locked["links"] == []
    pro = make_user(tier=UserTier.pro)
    opened = svc.public_entry(row, [], pro, entitlements_for(pro))
    assert not opened["locked"] and opened["body_md"] == "Learn SQL first."


def test_group_by_stage_keeps_every_stage_in_order() -> None:
    grouped = svc.group_by_stage([{"stage": "grow"}, {"stage": "break_in"}])
    assert [g["stage"] for g in grouped] == list(svc.STAGES)
    assert [len(g["entries"]) for g in grouped] == [1, 0, 0, 1]


def test_role_checks_respect_pillar_scope() -> None:
    expert = _with_roles(("pillar_expert", "data"))
    assert svc.can_edit(expert, "data") and svc.can_verify(expert, "data")
    assert not svc.can_edit(expert, "marketing")
    moderator = _with_roles(("content_moderator", ""))
    assert svc.can_edit(moderator, "marketing") and not svc.can_verify(moderator, "marketing")
    assert svc.can_verify(make_user(is_admin=True), "marketing")


def test_solution_review_tracks_follow_pillar_scopes() -> None:
    assert svc.solution_review_tracks(_with_roles(("pillar_expert", "data"))) == ["swe_data"]
    assert svc.solution_review_tracks(_with_roles(("pillar_expert", "marketing"))) == []
    assert svc.solution_review_tracks(_with_roles(("pillar_expert", ""))) is None
    assert svc.solution_review_tracks(_with_roles(("content_moderator", ""))) is None
    assert svc.solution_review_tracks(make_user(is_admin=True)) is None


def test_self_verification_blocked_except_admin() -> None:
    expert = _with_roles(("pillar_expert", "data"))
    assert svc.is_self_verification(expert, expert.id)
    assert not svc.is_self_verification(expert, uuid.uuid4())
    assert not svc.is_self_verification(expert, None)
    admin = make_user(is_admin=True)
    assert not svc.is_self_verification(admin, admin.id)


# ── Public hub ───────────────────────────────────────────────────────────────


async def test_list_pillars_aggregates_stage_counts(client, as_user) -> None:
    rows = [
        {
            "slug": "data",
            "name": "Data",
            "sort_order": 2,
            "stage": "break_in",
            "total": 3,
            "verified": 1,
        },
        {
            "slug": "data",
            "name": "Data",
            "sort_order": 2,
            "stage": "grow",
            "total": 1,
            "verified": 1,
        },
        {
            "slug": "marketing",
            "name": "Marketing",
            "sort_order": 5,
            "stage": None,
            "total": 0,
            "verified": 0,
        },
    ]
    db = as_user(None, _db(_result(rows)))
    resp = await client.get("/pillars")
    assert resp.status_code == 200
    data = resp.json()
    assert data["stages"] == list(svc.STAGES)
    first, second = data["pillars"]
    assert first["slug"] == "data" and first["entry_count"] == 4 and first["verified_count"] == 2
    assert first["stages"]["break_in"] == 3 and first["stages"]["get_interviews"] == 0
    assert second["entry_count"] == 0
    _, params = db.execute.await_args.args
    assert params["public"] == ["in_review", "verified"]


async def test_anonymous_gets_teaser_only(client, as_user) -> None:
    unverified = _entry(status="in_review", verified_at=None, stage="grow")
    rows = [_entry(), unverified]
    as_user(None, _db(_result([PILLAR]), _result(rows), _result([])))
    resp = await client.get("/pillars/data")
    assert resp.status_code == 200
    data = resp.json()
    assert data["can_edit"] is False and data["can_verify"] is False
    entries = [e for s in data["stages"] for e in s["entries"]]
    assert all(e["locked"] and e["body_md"] is None for e in entries)
    assert {e["required_level"] for e in entries} == {"free"}
    assert [e["verified"] for e in entries] == [True, False]


async def test_signed_in_user_sees_bodies_up_to_their_level(client, as_user) -> None:
    free_row, pro_row = _entry(), _entry(min_level="pro")
    links = [{"entry_id": free_row["id"], "kind": "track", "ref": "sql", "label": "SQL"}]
    as_user(make_user(), _db(_result([PILLAR]), _result([free_row, pro_row]), _result(links)))
    resp = await client.get("/pillars/data")
    entries = resp.json()["stages"][0]["entries"]
    assert entries[0]["body_md"] == "Learn SQL first." and entries[0]["links"][0]["ref"] == "sql"
    assert entries[1]["locked"] and entries[1]["required_level"] == "pro"


async def test_unknown_pillar_is_404(client, as_user) -> None:
    as_user(None, _db(_result([])))
    assert (await client.get("/pillars/nope")).status_code == 404


# ── Editor endpoints ─────────────────────────────────────────────────────────

NEW_ENTRY = {"stage": "break_in", "title": "Ship a portfolio", "body_md": "Do it."}


async def test_create_requires_editor_role_for_that_pillar(client, as_user) -> None:
    as_user(make_user(), _db())
    assert (await client.post("/pillars/data/entries", json=NEW_ENTRY)).status_code == 403
    as_user(_with_roles(("pillar_expert", "marketing")), _db())
    assert (await client.post("/pillars/data/entries", json=NEW_ENTRY)).status_code == 403


async def test_scoped_expert_creates_a_draft(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    entry_id = uuid.uuid4()
    created = _entry(id=entry_id, status="draft", author_id=expert.id, verified_at=None)
    db = as_user(
        expert,
        _db(
            _result([PILLAR]),
            _result(first=(entry_id,)),
            _result(),  # delete links
            _result(),  # insert link
            _result([created]),
            _result([]),
        ),
    )
    body = {**NEW_ENTRY, "links": [{"kind": "resource", "ref": "/library/resources/x"}]}
    resp = await client.post("/pillars/data/entries", json=body)
    assert resp.status_code == 201
    assert resp.json()["status"] == "draft" and resp.json()["author_id"] == str(expert.id)
    _, params = db.execute.await_args_list[1].args
    assert params["status"] == "draft" and params["author"] == expert.id
    db.commit.assert_awaited_once()


async def test_moderator_can_edit_but_not_verify(client, as_user) -> None:
    as_user(_with_roles(("content_moderator", "")), _db())
    resp = await client.post(f"/pillars/data/entries/{uuid.uuid4()}/verify")
    assert resp.status_code == 403


async def test_expert_cannot_verify_own_entry(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    row = _entry(status="in_review", author_id=expert.id)
    db = as_user(expert, _db(_result([row])))
    resp = await client.post(f"/pillars/data/entries/{row['id']}/verify")
    assert resp.status_code == 403
    db.commit.assert_not_awaited()


async def test_second_expert_verifies(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    row = _entry(status="in_review", author_id=uuid.uuid4(), verified_at=None)
    done = {**row, "status": "verified", "verifier_id": expert.id, "verified_at": NOW}
    db = as_user(
        expert,
        _db(_result([row]), _result(first=(row["id"],)), _result([done]), _result([])),
    )
    resp = await client.post(f"/pillars/data/entries/{row['id']}/verify")
    assert resp.status_code == 200 and resp.json()["verified"] is True
    stmt, params = db.execute.await_args_list[1].args
    assert "status = ANY(:from_statuses)" in str(stmt)
    assert params["from_statuses"] == ["in_review"] and params["verifier"] == expert.id


async def test_verify_from_wrong_status_is_409(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    row = _entry(status="draft", author_id=uuid.uuid4())
    as_user(expert, _db(_result([row]), _result(first=None), _result([row])))
    resp = await client.post(f"/pillars/data/entries/{row['id']}/verify")
    assert resp.status_code == 409


async def test_editing_verified_content_returns_it_to_review(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    row = _entry()
    db = as_user(
        expert,
        _db(_result([row]), _result(first=(row["id"],)), _result([row]), _result([])),
    )
    resp = await client.patch(f"/pillars/data/entries/{row['id']}", json={"title": "New title"})
    assert resp.status_code == 200
    stmt, params = db.execute.await_args_list[1].args
    assert "status = :in_review" in str(stmt) and "verifier_id = NULL" in str(stmt)
    assert "updated_at = :seen" in str(stmt) and params["title"] == "New title"


async def test_sort_only_edit_keeps_verification(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    row = _entry()
    db = as_user(
        expert,
        _db(_result([row]), _result(first=(row["id"],)), _result([row]), _result([])),
    )
    resp = await client.patch(f"/pillars/data/entries/{row['id']}", json={"sort_order": 3})
    assert resp.status_code == 200
    stmt, _ = db.execute.await_args_list[1].args
    assert "in_review" not in str(stmt)


async def test_stale_edit_is_409(client, as_user) -> None:
    expert = _with_roles(("pillar_expert", "data"))
    row = _entry()
    as_user(expert, _db(_result([row])))
    resp = await client.patch(
        f"/pillars/data/entries/{row['id']}",
        json={"title": "New title", "expected_updated_at": "2026-01-01T00:00:00Z"},
    )
    assert resp.status_code == 409


async def test_null_field_is_rejected(client, as_user) -> None:
    as_user(_with_roles(("pillar_expert", "data")), _db())
    resp = await client.patch(f"/pillars/data/entries/{uuid.uuid4()}", json={"title": None})
    assert resp.status_code == 400


async def test_reject_needs_a_note(client, as_user) -> None:
    as_user(_with_roles(("pillar_expert", "data")), _db())
    resp = await client.post(f"/pillars/data/entries/{uuid.uuid4()}/reject", json={})
    assert resp.status_code == 422
