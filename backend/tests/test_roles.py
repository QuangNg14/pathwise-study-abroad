"""Role grants: has_role semantics, require_role and the admin role endpoints (DB-free)."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.auth.clerk import get_current_user, is_user_admin, require_role
from app.database import get_db
from app.main import app
from app.models.user import User, UserTier
from app.models.user_role import Role, UserRole
from app.services.roles import bypasses_limits, has_role, role_summary

from .conftest import make_user


def _with_roles(*grants: tuple[str, str], **kwargs) -> User:
    user = make_user(**kwargs)
    user.roles = [UserRole(role=role, scope=scope) for role, scope in grants]
    return user


# ── has_role ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("role", list(Role))
def test_admin_grant_implies_every_role(role: Role) -> None:
    admin = _with_roles(("admin", ""))
    assert has_role(admin, role)
    assert has_role(admin, role, scope="system-design")


@pytest.mark.parametrize("role", list(Role))
def test_legacy_is_admin_implies_every_role(role: Role) -> None:
    assert has_role(make_user(is_admin=True), role)


def test_admin_emails_setting_grants_admin() -> None:
    user = make_user(email="Owner@Example.com")
    with patch("app.services.roles.get_settings") as settings:
        settings.return_value.admin_emails = "someone@x.com, owner@example.com"
        assert has_role(user, Role.admin)
        assert is_user_admin(user)


def test_no_grants_means_no_roles() -> None:
    user = make_user()
    assert not any(has_role(user, role) for role in Role)
    assert not has_role(None, Role.content_moderator)
    assert role_summary(user) == []


def test_scoped_pillar_expert() -> None:
    expert = _with_roles(("pillar_expert", "system-design"))
    assert has_role(expert, Role.pillar_expert)
    assert has_role(expert, Role.pillar_expert, scope="system-design")
    assert has_role(expert, Role.pillar_expert, scope=" System-Design ")
    assert not has_role(expert, Role.pillar_expert, scope="behavioral")
    assert not has_role(expert, Role.pillar_expert, scope="")
    assert not has_role(expert, Role.admin)


def test_global_grant_covers_every_scope() -> None:
    expert = _with_roles(("pillar_expert", ""))
    assert has_role(expert, Role.pillar_expert, scope="behavioral")


def test_scoped_admin_row_is_not_admin() -> None:
    user = _with_roles(("admin", "x"))
    assert not has_role(user, Role.admin)
    assert not has_role(user, Role.content_moderator)


def test_moderator_is_not_admin_but_bypasses_limits() -> None:
    mod = _with_roles(("content_moderator", ""))
    assert has_role(mod, Role.content_moderator)
    assert not has_role(mod, Role.admin)
    assert not has_role(mod, Role.data_moderator)
    assert bypasses_limits(mod)
    assert not bypasses_limits(_with_roles(("pillar_expert", "x")))


def test_role_summary_reports_legacy_admin() -> None:
    user = _with_roles(("pillar_expert", "dsa"), is_admin=True)
    assert role_summary(user) == [
        {"role": "admin", "scope": ""},
        {"role": "pillar_expert", "scope": "dsa"},
    ]


# ── require_role ─────────────────────────────────────────────────────────────

_probe = FastAPI()


@_probe.get("/moderate")
async def _moderate(user: User = Depends(require_role(Role.content_moderator))) -> dict:
    return {"ok": True}


@_probe.get("/pillars/{pillar}")
async def _pillar(
    user: User = Depends(require_role(Role.pillar_expert, scope_param="pillar")),
) -> dict:
    return {"ok": True}


async def _probe_get(user: User, path: str) -> int:
    _probe.dependency_overrides[get_current_user] = lambda: user
    try:
        async with AsyncClient(transport=ASGITransport(app=_probe), base_url="http://t") as c:
            return (await c.get(path)).status_code
    finally:
        _probe.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("grants", "status"),
    [
        ((), 403),
        ((("data_moderator", ""),), 403),
        ((("content_moderator", ""),), 200),
        ((("admin", ""),), 200),
    ],
)
async def test_require_role(grants, status: int) -> None:
    assert await _probe_get(_with_roles(*grants), "/moderate") == status


@pytest.mark.parametrize(
    ("grants", "path", "status"),
    [
        ((("pillar_expert", "dsa"),), "/pillars/dsa", 200),
        ((("pillar_expert", "dsa"),), "/pillars/behavioral", 403),
        ((("pillar_expert", ""),), "/pillars/behavioral", 200),
        ((("admin", ""),), "/pillars/behavioral", 200),
        ((), "/pillars/dsa", 403),
    ],
)
async def test_require_role_scope_param(grants, path: str, status: int) -> None:
    assert await _probe_get(_with_roles(*grants), path) == status


def test_require_role_rejects_unknown_role() -> None:
    with pytest.raises(ValueError):
        require_role("superuser")


# ── Admin role endpoints ─────────────────────────────────────────────────────


@pytest.fixture
def as_user():
    def _apply(user: User, db: MagicMock | None = None) -> MagicMock:
        db = db or MagicMock()
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_db] = lambda: db
        return db

    yield _apply
    app.dependency_overrides.clear()


def _db(*, get=None, rowcount: int = 1, scalars: list | None = None) -> MagicMock:
    result = MagicMock()
    result.rowcount = rowcount
    result.scalars.return_value.all.return_value = scalars or []
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.get = AsyncMock(return_value=get)
    db.commit = AsyncMock()
    return db


async def test_grant_role_inserts_idempotently(client, as_user) -> None:
    admin = _with_roles(("admin", ""))
    target = make_user()
    db = as_user(admin, _db(get=target))
    resp = await client.post(
        f"/admin/users/{target.id}/roles", json={"role": "pillar_expert", "scope": " DSA "}
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "user_id": str(target.id),
        "role": "pillar_expert",
        "scope": "dsa",
        "granted": True,
    }
    sql = str(db.execute.await_args.args[0].compile())
    assert "INSERT INTO user_roles" in sql
    assert "ON CONFLICT (user_id, role, scope) DO NOTHING" in sql
    params = db.execute.await_args.args[0].compile().params
    assert params["granted_by"] == admin.id
    db.commit.assert_awaited_once()


async def test_grant_role_unknown_user_404(client, as_user) -> None:
    as_user(make_user(is_admin=True), _db(get=None))
    resp = await client.post(f"/admin/users/{uuid.uuid4()}/roles", json={"role": "admin"})
    assert resp.status_code == 404


async def test_grant_rejects_scoped_admin_and_unknown_role(client, as_user) -> None:
    as_user(make_user(is_admin=True), _db(get=make_user()))
    uid = uuid.uuid4()
    scoped = await client.post(f"/admin/users/{uid}/roles", json={"role": "admin", "scope": "x"})
    assert scoped.status_code == 400
    bogus = await client.post(f"/admin/users/{uid}/roles", json={"role": "superuser"})
    assert bogus.status_code == 422


async def test_grant_role_requires_admin(client, as_user) -> None:
    db = as_user(_with_roles(("content_moderator", "")), _db(get=make_user()))
    resp = await client.post(f"/admin/users/{uuid.uuid4()}/roles", json={"role": "admin"})
    assert resp.status_code == 403
    db.execute.assert_not_awaited()


async def test_revoke_role(client, as_user) -> None:
    db = as_user(make_user(is_admin=True), _db(rowcount=1))
    uid = uuid.uuid4()
    resp = await client.delete(f"/admin/users/{uid}/roles/pillar_expert", params={"scope": "DSA"})
    assert resp.status_code == 200
    assert resp.json()["revoked"] is True
    stmt = db.execute.await_args.args[0]
    assert "DELETE FROM user_roles" in str(stmt.compile())
    assert stmt.compile().params["scope_1"] == "dsa"


async def test_revoke_missing_grant_404(client, as_user) -> None:
    as_user(make_user(is_admin=True), _db(rowcount=0))
    resp = await client.delete(f"/admin/users/{uuid.uuid4()}/roles/data_moderator")
    assert resp.status_code == 404


async def test_admin_cannot_revoke_own_admin(client, as_user) -> None:
    admin = _with_roles(("admin", ""))
    db = as_user(admin, _db())
    db.execute.return_value.scalar_one_or_none.return_value = admin
    resp = await client.delete(f"/admin/users/{admin.id}/roles/admin")
    assert resp.status_code == 400
    db.commit.assert_not_awaited()


async def test_list_users_returns_admin_fields(client, as_user) -> None:
    found = _with_roles(("content_moderator", ""), email="mod@test.local")
    count = MagicMock()
    count.scalar_one.return_value = 1
    rows = MagicMock()
    rows.scalars.return_value.all.return_value = [found]
    bans = MagicMock()
    bans.scalars.return_value.all.return_value = []
    db = _db()
    db.execute = AsyncMock(side_effect=[count, rows, bans])
    as_user(make_user(is_admin=True), db)
    resp = await client.get("/admin/users", params={"email": "MOD_"})
    assert resp.status_code == 200
    assert resp.json() == {
        "items": [
            {
                "id": str(found.id),
                "email": "mod@test.local",
                "name": None,
                "tier": "free",
                "tier_expires_at": None,
                "access_level": "free",
                "credits_remaining": 10,
                "points_lifetime": 0,
                "has_contributed": False,
                "is_admin": False,
                "banned": False,
                "created_at": None,
                "roles": [
                    {
                        "role": "content_moderator",
                        "scope": "",
                        "source": "grant",
                        "granted_by": None,
                        "granted_at": None,
                    }
                ],
            }
        ],
        "total": 1,
        "limit": 25,
        "offset": 0,
    }
    params = db.execute.await_args_list[1].args[0].compile().params
    assert "%mod\\_%" in params.values()


def _tier_db(target: User | None) -> MagicMock:
    db = _db()
    db.execute.return_value.scalar_one_or_none.return_value = target
    return db


async def test_set_tier_with_expiry(client, as_user) -> None:
    target = make_user()
    db = as_user(make_user(is_admin=True), _tier_db(target))
    expires = (datetime.now(UTC) + timedelta(days=30)).replace(microsecond=0)
    resp = await client.put(
        f"/admin/users/{target.id}/tier", json={"tier": "max", "expires_at": expires.isoformat()}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "max" and body["access_level"] == "max"
    assert datetime.fromisoformat(body["tier_expires_at"]) == expires
    assert target.tier == UserTier.max and target.tier_expires_at == expires
    db.commit.assert_awaited_once()


async def test_set_tier_free_clears_expiry(client, as_user) -> None:
    target = make_user(tier=UserTier.pro)
    target.tier_expires_at = datetime.now(UTC) + timedelta(days=3)
    as_user(make_user(is_admin=True), _tier_db(target))
    resp = await client.put(f"/admin/users/{target.id}/tier", json={"tier": "free"})
    assert resp.status_code == 200
    assert target.tier == UserTier.free and target.tier_expires_at is None


@pytest.mark.parametrize(
    "expires_at", [(datetime.now(UTC) - timedelta(days=1)).isoformat(), "2030-01-01T00:00:00"]
)
async def test_set_tier_rejects_past_or_naive_expiry(client, as_user, expires_at) -> None:
    db = as_user(make_user(is_admin=True), _tier_db(make_user()))
    resp = await client.put(
        f"/admin/users/{uuid.uuid4()}/tier", json={"tier": "pro", "expires_at": expires_at}
    )
    assert resp.status_code == 422
    db.commit.assert_not_awaited()


async def test_set_tier_unknown_user_and_non_admin(client, as_user) -> None:
    as_user(make_user(is_admin=True), _tier_db(None))
    assert (
        await client.put(f"/admin/users/{uuid.uuid4()}/tier", json={"tier": "pro"})
    ).status_code == 404
    db = as_user(_with_roles(("content_moderator", "")), _tier_db(make_user()))
    assert (
        await client.put(f"/admin/users/{uuid.uuid4()}/tier", json={"tier": "pro"})
    ).status_code == 403
    db.execute.assert_not_awaited()


async def test_content_moderator_can_list_contributions(client, as_user) -> None:
    total = MagicMock()
    total.fetchone.return_value = (0,)
    empty = MagicMock()
    empty.fetchall.return_value = []
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[total, empty, empty])
    as_user(_with_roles(("content_moderator", "")), db)
    resp = await client.get("/admin/contributions")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


async def test_data_moderator_cannot_review_contributions(client, as_user) -> None:
    as_user(_with_roles(("data_moderator", "")), _db())
    resp = await client.post(f"/admin/contributions/{uuid.uuid4()}/review", json={"action": "x"})
    assert resp.status_code == 403


async def test_admin_me_reports_roles(client, as_user) -> None:
    as_user(_with_roles(("content_moderator", "")), _db())
    resp = await client.get("/admin/me")
    assert resp.json()["is_admin"] is False
    assert resp.json()["can_review_contributions"] is True
    assert resp.json()["roles"] == [{"role": "content_moderator", "scope": ""}]
