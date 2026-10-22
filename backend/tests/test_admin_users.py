"""Admin user management: list filters, PATCH /admin/users/{id}, scoped grants (DB-free)."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.auth.clerk import get_current_user
from app.database import get_db
from app.main import app
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import User, UserTier
from app.models.user_role import UserRole
from app.services.roles import admin_sources, role_details

from .conftest import make_user


def _with_roles(*grants: tuple[str, str], **kwargs) -> User:
    user = make_user(**kwargs)
    user.roles = [UserRole(role=role, scope=scope) for role, scope in grants]
    return user


@pytest.fixture
def as_user():
    def _apply(user: User, db: MagicMock) -> MagicMock:
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_db] = lambda: db
        return db

    yield _apply
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _no_discord():
    with patch("app.api.admin.discord.schedule_sync") as sync:
        yield sync


def _scalars(items: list) -> MagicMock:
    result = MagicMock()
    result.scalars.return_value.all.return_value = items
    return result


def _list_db(users: list[User], *, total: int | None = None, banned: list[str] = ()) -> MagicMock:
    count = MagicMock()
    count.scalar_one.return_value = len(users) if total is None else total
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[count, _scalars(users), _scalars(list(banned))])
    db.commit = AsyncMock()
    return db


def _patch_db(target: User | None, *, banned: list[str] = ()) -> MagicMock:
    loaded = MagicMock()
    loaded.scalar_one_or_none.return_value = target
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[loaded, _scalars(list(banned))])
    db.commit = AsyncMock()
    db.add = MagicMock()
    return db


def _sql(db: MagicMock, call: int) -> str:
    stmt = db.execute.await_args_list[call].args[0]
    return str(stmt.compile(compile_kwargs={"literal_binds": True}))


# ── role sources ─────────────────────────────────────────────────────────────


def test_role_details_flags_every_admin_source() -> None:
    granter = uuid.uuid4()
    user = make_user(is_admin=True, email="Owner@Example.com")
    user.roles = [
        UserRole(
            role="admin", scope="", granted_by=granter, created_at=datetime(2026, 1, 2, tzinfo=UTC)
        ),
        UserRole(role="pillar_expert", scope="data"),
    ]
    with patch("app.services.roles.get_settings") as settings:
        settings.return_value.admin_emails = "owner@example.com"
        assert admin_sources(user) == {"grant", "is_admin", "env"}
        details = role_details(user)
    assert [(d["role"], d["scope"], d["source"]) for d in details] == [
        ("admin", "", "grant"),
        ("pillar_expert", "data", "grant"),
        ("admin", "", "is_admin"),
        ("admin", "", "env"),
    ]
    assert details[0]["granted_by"] == str(granter)
    assert details[0]["granted_at"] == "2026-01-02T00:00:00+00:00"


# ── GET /admin/users ─────────────────────────────────────────────────────────


async def test_list_users_paginates_and_flags_bans(client, as_user) -> None:
    banned_user = make_user(email="b@test.local")
    other = make_user(email="o@test.local")
    db = as_user(
        make_user(is_admin=True),
        _list_db([banned_user, other], total=42, banned=[f"user:{banned_user.clerk_id}"]),
    )
    resp = await client.get("/admin/users", params={"q": "Ann", "limit": 2, "offset": 4})
    assert resp.status_code == 200
    body = resp.json()
    assert (body["total"], body["limit"], body["offset"]) == (42, 2, 4)
    assert [u["banned"] for u in body["items"]] == [True, False]
    listing = _sql(db, 1)
    assert "lower(users.email) LIKE lower('%ann%')" in listing
    assert "lower(user_profiles.full_name) LIKE lower('%ann%')" in listing
    assert "LIMIT 2 OFFSET 4" in listing
    ban_params = db.execute.await_args_list[2].args[0].compile().params
    assert ban_params["subject_1"] == [f"user:{banned_user.clerk_id}", f"user:{other.clerk_id}"]


async def test_list_users_without_filters_lists_everyone(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _list_db([]))
    resp = await client.get("/admin/users")
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "total": 0, "limit": 25, "offset": 0}
    assert "WHERE" not in _sql(db, 0)
    assert db.execute.await_count == 2  # no ban lookup for an empty page


async def test_list_users_role_and_tier_filters(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _list_db([]))
    resp = await client.get("/admin/users", params={"role": "pillar_expert", "tier": "pro"})
    assert resp.status_code == 200
    sql = _sql(db, 1)
    assert "EXISTS (SELECT user_roles.id" in sql
    assert "user_roles.role = 'pillar_expert'" in sql
    assert "users.tier = 'pro'" in sql


async def test_list_users_talent_pool_filter_requires_active_consent(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _list_db([]))
    resp = await client.get("/admin/users", params={"talent_pool": "true"})
    assert resp.status_code == 200
    sql = _sql(db, 1)
    assert "EXISTS (SELECT user_consents.id" in sql
    assert "user_consents.purpose = 'talent_pool'" in sql
    assert "user_consents.withdrawn_at IS NULL" in sql


async def test_list_users_admin_filter_includes_legacy_admins(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _list_db([]))
    with patch("app.services.roles.get_settings") as settings:
        settings.return_value.admin_emails = "Owner@Example.com"
        resp = await client.get("/admin/users", params={"role": "admin"})
    assert resp.status_code == 200
    sql = _sql(db, 1)
    assert "user_roles.scope = ''" in sql
    assert "users.is_admin IS true" in sql
    assert "lower(users.email) IN ('owner@example.com')" in sql


@pytest.mark.parametrize("params", [{"role": "superuser"}, {"tier": "gold"}, {"limit": 500}])
async def test_list_users_validates_params(client, as_user, params) -> None:
    as_user(make_user(is_admin=True), _list_db([]))
    assert (await client.get("/admin/users", params=params)).status_code == 422


@pytest.mark.parametrize("grants", [(("content_moderator", ""),), (("data_moderator", ""),), ()])
async def test_list_users_requires_admin(client, as_user, grants) -> None:
    db = as_user(_with_roles(*grants), _list_db([]))
    assert (await client.get("/admin/users")).status_code == 403
    db.execute.assert_not_awaited()


# ── PATCH /admin/users/{id} ──────────────────────────────────────────────────


def _credit_rows(db: MagicMock) -> list[CreditTransaction]:
    return [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], CreditTransaction)]


async def test_patch_sets_absolute_credits_with_audit_row(client, as_user, _no_discord) -> None:
    target = make_user()
    db = as_user(make_user(is_admin=True), _patch_db(target))
    resp = await client.patch(f"/admin/users/{target.id}", json={"credits": 25, "note": "bug comp"})
    assert resp.status_code == 200
    assert resp.json()["credits_remaining"] == 25
    assert target.credits_remaining == 25
    [row] = _credit_rows(db)
    assert (row.delta, row.action, row.reference_id) == (15, CreditAction.admin_grant, "bug comp")
    assert "FOR UPDATE" in str(db.execute.await_args_list[0].args[0])
    db.commit.assert_awaited_once()
    _no_discord.assert_not_called()


async def test_patch_adjusts_credits_by_delta(client, as_user) -> None:
    target = make_user()
    db = as_user(make_user(is_admin=True), _patch_db(target))
    resp = await client.patch(f"/admin/users/{target.id}", json={"credits_delta": -4})
    assert resp.status_code == 200
    assert target.credits_remaining == 6
    assert [r.delta for r in _credit_rows(db)] == [-4]


async def test_patch_unchanged_credits_writes_no_ledger_row(client, as_user) -> None:
    target = make_user()
    db = as_user(make_user(is_admin=True), _patch_db(target))
    resp = await client.patch(f"/admin/users/{target.id}", json={"credits": 10})
    assert resp.status_code == 200
    assert _credit_rows(db) == []


async def test_patch_rejects_negative_balance(client, as_user) -> None:
    target = make_user()
    db = as_user(make_user(is_admin=True), _patch_db(target))
    resp = await client.patch(f"/admin/users/{target.id}", json={"credits_delta": -11})
    assert resp.status_code == 400
    assert target.credits_remaining == 10
    db.commit.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"credits": 5, "credits_delta": 1},
        {"credits": -1},
        {"tier_expires_at": (datetime.now(UTC) + timedelta(days=3)).isoformat()},
        {"tier": "pro", "tier_expires_at": (datetime.now(UTC) - timedelta(days=1)).isoformat()},
        {"tier": "gold"},
    ],
)
async def test_patch_validates_body(client, as_user, body) -> None:
    db = as_user(make_user(is_admin=True), _patch_db(make_user()))
    assert (await client.patch(f"/admin/users/{uuid.uuid4()}", json=body)).status_code == 422
    db.execute.assert_not_awaited()


async def test_patch_sets_tier_and_admin_flag(client, as_user, _no_discord) -> None:
    target = make_user()
    as_user(make_user(is_admin=True), _patch_db(target))
    expires = (datetime.now(UTC) + timedelta(days=30)).replace(microsecond=0)
    resp = await client.patch(
        f"/admin/users/{target.id}",
        json={"tier": "max", "tier_expires_at": expires.isoformat(), "is_admin": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "max" and body["is_admin"] is True
    assert [r["source"] for r in body["roles"]] == ["is_admin"]
    assert target.tier == UserTier.max and target.tier_expires_at == expires
    _no_discord.assert_called_once_with(target.id)


async def test_patch_unknown_user_404(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _patch_db(None))
    resp = await client.patch(f"/admin/users/{uuid.uuid4()}", json={"is_admin": True})
    assert resp.status_code == 404
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("grants", [(("content_moderator", ""),), (("pillar_expert", ""),), ()])
async def test_patch_requires_admin(client, as_user, grants) -> None:
    db = as_user(_with_roles(*grants), _patch_db(make_user()))
    resp = await client.patch(f"/admin/users/{uuid.uuid4()}", json={"credits_delta": 5})
    assert resp.status_code == 403
    db.execute.assert_not_awaited()


async def test_patch_blocks_removing_own_last_admin_access(client, as_user) -> None:
    me = make_user(is_admin=True)
    db = as_user(me, _patch_db(me))
    resp = await client.patch(f"/admin/users/{me.id}", json={"is_admin": False})
    assert resp.status_code == 400
    assert "last admin access" in resp.json()["detail"]
    assert me.is_admin is True
    db.commit.assert_not_awaited()


async def test_patch_allows_clearing_own_flag_when_granted_admin(client, as_user) -> None:
    me = _with_roles(("admin", ""), is_admin=True)
    as_user(me, _patch_db(me))
    resp = await client.patch(f"/admin/users/{me.id}", json={"is_admin": False})
    assert resp.status_code == 200
    assert me.is_admin is False
    assert [r["source"] for r in resp.json()["roles"]] == ["grant"]


async def test_patch_can_demote_another_admin(client, as_user) -> None:
    other = make_user(is_admin=True)
    as_user(make_user(is_admin=True), _patch_db(other))
    resp = await client.patch(f"/admin/users/{other.id}", json={"is_admin": False})
    assert resp.status_code == 200
    assert other.is_admin is False


# ── Role grant scope and self-revoke ─────────────────────────────────────────


def _grant_db(*gets) -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock()
    db.get = AsyncMock(side_effect=list(gets))
    db.commit = AsyncMock()
    return db


async def test_grant_pillar_expert_to_known_pillar(client, as_user) -> None:
    admin = make_user(is_admin=True)
    target = make_user()
    db = as_user(admin, _grant_db(target, object()))
    resp = await client.post(
        f"/admin/users/{target.id}/roles", json={"role": "pillar_expert", "scope": " Data "}
    )
    assert resp.status_code == 200
    assert resp.json()["scope"] == "data"
    params = db.execute.await_args.args[0].compile().params
    assert (params["scope"], params["granted_by"]) == ("data", admin.id)


async def test_grant_rejects_unknown_pillar(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _grant_db(make_user(), None))
    resp = await client.post(
        f"/admin/users/{uuid.uuid4()}/roles", json={"role": "pillar_expert", "scope": "nope"}
    )
    assert resp.status_code == 400
    db.execute.assert_not_awaited()


@pytest.mark.parametrize("role", ["content_moderator", "data_moderator", "pathwise_team"])
async def test_grant_rejects_scope_on_unscoped_roles(client, as_user, role) -> None:
    db = as_user(make_user(is_admin=True), _grant_db(make_user()))
    resp = await client.post(
        f"/admin/users/{uuid.uuid4()}/roles", json={"role": role, "scope": "data"}
    )
    assert resp.status_code == 400
    db.execute.assert_not_awaited()


async def test_revoke_own_admin_grant_allowed_when_env_admin(client, as_user) -> None:
    me = _with_roles(("admin", ""), email="owner@example.com")
    loaded = MagicMock()
    loaded.scalar_one_or_none.return_value = me
    result = MagicMock()
    result.rowcount = 1
    db = as_user(me, MagicMock(execute=AsyncMock(side_effect=[loaded, result]), commit=AsyncMock()))
    with patch("app.services.roles.get_settings") as settings:
        settings.return_value.admin_emails = "owner@example.com"
        resp = await client.delete(f"/admin/users/{me.id}/roles/admin")
    assert resp.status_code == 200
    db.commit.assert_awaited_once()


async def test_revoke_own_scoped_role_is_not_guarded(client, as_user) -> None:
    me = _with_roles(("admin", ""), ("pillar_expert", "data"))
    result = MagicMock()
    result.rowcount = 1
    as_user(me, MagicMock(execute=AsyncMock(return_value=result), commit=AsyncMock()))
    resp = await client.delete(
        f"/admin/users/{me.id}/roles/pillar_expert", params={"scope": "data"}
    )
    assert resp.status_code == 200


async def test_revoke_own_admin_rechecks_sources_under_lock(client, as_user) -> None:
    me = _with_roles(("admin", ""), is_admin=True)
    fresh = _with_roles(("admin", ""))  # the flag was cleared concurrently
    db = as_user(me, _patch_db(fresh))
    resp = await client.delete(f"/admin/users/{me.id}/roles/admin")
    assert resp.status_code == 400
    assert "FOR UPDATE" in str(db.execute.await_args_list[0].args[0])
    db.commit.assert_not_awaited()
