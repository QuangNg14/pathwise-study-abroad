"""Migration 021 and lazy expiry of time-limited Pro access (DB-free)."""

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request

from app.auth import clerk
from app.models.user import UserTier
from tests.conftest import make_user

MIGRATION = (
    Path(__file__).resolve().parent.parent / "alembic" / "versions" / "021_user_tier_expires_at.py"
)


def _request() -> Request:
    return Request({"type": "http", "headers": [], "client": ("203.0.113.5", 4321)})


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_021", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_021_chain_and_sql() -> None:
    module = _load_migration()
    assert module.revision == "021"
    assert module.down_revision == "020"
    assert module.ADD_COLUMN == (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS tier_expires_at TIMESTAMPTZ NULL"
    )
    assert "DROP COLUMN IF EXISTS tier_expires_at" in module.DROP_COLUMN


def _db_returning(user: object) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = user
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    return db


async def _resolve(user: object, db: MagicMock) -> object:
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")
    with patch("app.auth.clerk._verify_token", new=AsyncMock(return_value={"sub": "u"})):
        return await clerk.get_current_user(request=_request(), credentials=creds, db=db)


@pytest.mark.parametrize("tier", [UserTier.pro, UserTier.max])
async def test_expired_payos_access_downgrades_on_request(tier: UserTier) -> None:
    user = make_user(tier=tier)
    user.tier_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db = _db_returning(user)
    assert await _resolve(user, db) is user
    assert user.tier == UserTier.free
    assert user.tier_expires_at is None
    db.commit.assert_awaited_once()
    assert db.execute.await_count == 1


@pytest.mark.parametrize(
    ("tier", "expires_at"),
    [
        (UserTier.pro, datetime.now(UTC) + timedelta(days=3)),
        (UserTier.pro, None),
        (UserTier.max, datetime.now(UTC) + timedelta(days=3)),
        (UserTier.pathwise, datetime.now(UTC) - timedelta(days=3)),
    ],
)
async def test_active_or_open_ended_access_is_untouched(
    tier: UserTier, expires_at: datetime | None
) -> None:
    user = make_user(tier=tier)
    user.tier_expires_at = expires_at
    db = _db_returning(user)
    await _resolve(user, db)
    assert user.tier == tier
    assert user.tier_expires_at == expires_at
    db.commit.assert_not_awaited()
