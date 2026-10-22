"""First sign-in provisioning in get_current_user against the real users schema."""

import uuid
from unittest.mock import AsyncMock, patch

from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.auth import clerk
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import SIGNUP_CREDITS, User, UserTier


def _request() -> Request:
    return Request({"type": "http", "headers": [], "client": ("203.0.113.5", 4321)})


async def _sign_in(db: AsyncSession, clerk_id: str, email: str) -> User:
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")
    payload = {"sub": clerk_id, "email": email}
    with patch("app.auth.clerk._verify_token", new=AsyncMock(return_value=payload)):
        return await clerk.get_current_user(request=_request(), credentials=creds, db=db)


async def _count(db: AsyncSession, model: type, *where: object) -> int:
    return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


async def test_first_sign_in_creates_one_user_with_signup_bonus(db: AsyncSession) -> None:
    clerk_id = f"user_{uuid.uuid4().hex}"
    email = f"{uuid.uuid4().hex}@example.test"

    first = await _sign_in(db, clerk_id, email)
    again = await _sign_in(db, clerk_id, email)

    assert again.id == first.id
    assert await _count(db, User, User.clerk_id == clerk_id) == 1
    bonus = SIGNUP_CREDITS[UserTier.free]
    assert first.credits_remaining == bonus
    grants = await _count(
        db,
        CreditTransaction,
        CreditTransaction.user_id == first.id,
        CreditTransaction.action == CreditAction.signup_bonus,
    )
    assert grants == (1 if bonus else 0)


async def test_new_clerk_identity_relinks_the_account_with_the_same_email(
    db: AsyncSession,
) -> None:
    email = f"{uuid.uuid4().hex}@example.test"
    original = await _sign_in(db, f"user_{uuid.uuid4().hex}", email)
    new_clerk_id = f"user_{uuid.uuid4().hex}"

    relinked = await _sign_in(db, new_clerk_id, email.upper())

    assert relinked.id == original.id
    assert relinked.clerk_id == new_clerk_id
    assert await _count(db, User, func.lower(User.email) == email) == 1
