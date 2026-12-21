"""First-sign-in provisioning in get_current_user (DB-free)."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.exc import IntegrityError
from starlette.requests import Request

from app.auth import clerk
from app.models.credit_transaction import CreditTransaction
from app.models.user import User
from tests.conftest import make_user


def _request() -> Request:
    return Request({"type": "http", "headers": [], "client": ("203.0.113.5", 4321)})


def _result(value: object) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


def _db(*lookups: object) -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[_result(v) for v in lookups])
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


async def _resolve(db: MagicMock, payload: dict) -> User:
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")
    with (
        patch("app.auth.clerk._verify_token", new=AsyncMock(return_value=payload)),
        patch("app.services.usage_service.UsageService") as usage,
    ):
        usage.return_value.track_new_user = AsyncMock()
        return await clerk.get_current_user(request=_request(), credentials=creds, db=db)


async def test_existing_clerk_id_is_returned_with_one_query() -> None:
    user = make_user()
    db = _db(user)
    assert await _resolve(db, {"sub": user.clerk_id, "email": user.email}) is user
    assert db.execute.await_count == 1
    db.commit.assert_not_awaited()


async def test_missing_email_claim_is_rejected_without_writing() -> None:
    db = _db(None)
    with pytest.raises(HTTPException) as exc:
        await _resolve(db, {"sub": "user_new"})
    assert exc.value.status_code == 401
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.parametrize("claim", [False, "false"])
async def test_unverified_email_cannot_relink_or_create_an_account(claim: object) -> None:
    db = _db(None)
    with pytest.raises(HTTPException) as exc:
        await _resolve(
            db, {"sub": "user_new", "email": "owner@example.com", "email_verified": claim}
        )
    assert exc.value.status_code == 401
    assert db.execute.await_count == 1
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


async def test_new_identity_creates_user_and_signup_bonus() -> None:
    db = _db(None, None)

    async def _assign_id() -> None:
        db.add.call_args_list[0].args[0].id = uuid.uuid4()

    db.flush = AsyncMock(side_effect=_assign_id)
    user = await _resolve(db, {"sub": "user_new", "email": "new@example.com"})
    assert user.clerk_id == "user_new"
    assert user.email == "new@example.com"
    assert user.id is not None
    added = [call.args[0] for call in db.add.call_args_list]
    assert any(isinstance(a, CreditTransaction) and a.user_id == user.id for a in added)
    db.commit.assert_awaited_once()


async def test_new_clerk_id_with_known_email_relinks_existing_account() -> None:
    existing = make_user(email="Owner@Example.com")
    existing.clerk_id = "user_dev_instance"
    db = _db(None, existing)
    user = await _resolve(db, {"sub": "user_prod_instance", "email": "owner@example.com"})
    assert user is existing
    assert existing.clerk_id == "user_prod_instance"
    db.add.assert_not_called()
    db.commit.assert_awaited_once()


async def test_concurrent_first_sign_in_returns_the_winning_row() -> None:
    winner = make_user(email="race@example.com")
    db = _db(None, None, winner)
    db.commit = AsyncMock(side_effect=IntegrityError("INSERT", {}, Exception("duplicate")))
    user = await _resolve(db, {"sub": "user_race", "email": "race@example.com"})
    assert user is winner
    db.rollback.assert_awaited_once()


async def test_flagged_signup_gets_no_welcome_credits() -> None:
    db = _db(None, None)

    async def _assign_id() -> None:
        db.add.call_args_list[0].args[0].id = uuid.uuid4()

    db.flush = AsyncMock(side_effect=_assign_id)
    record = AsyncMock()
    with (
        patch("app.auth.clerk.assess_signup", new=AsyncMock(return_value="ip_velocity")),
        patch("app.auth.clerk.record_signup", new=record),
    ):
        user = await _resolve(db, {"sub": "user_farm", "email": "farm@example.com"})
    assert user.credits_remaining == 0
    added = [call.args[0] for call in db.add.call_args_list]
    assert not any(isinstance(a, CreditTransaction) for a in added)
    record.assert_awaited_once_with(db, user, "203.0.113.5", "ip_velocity")
    db.commit.assert_awaited_once()
