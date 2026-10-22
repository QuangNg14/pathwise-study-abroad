"""SePay webhook deliveries grant credits exactly once per payment."""

import hashlib
import hmac
import json
import time
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.sepay_transaction import SePayTransaction
from app.models.user import User

SECRET = "integration-secret"


@pytest.fixture(autouse=True)
def _sepay_on(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "sepay_enabled", True)
    monkeypatch.setattr(settings, "sepay_webhook_secret", SECRET)


async def _deliver(client: AsyncClient, payload: dict) -> int:
    body = json.dumps(payload).encode()
    ts = int(time.time())
    digest = hmac.new(SECRET.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    response = await client.post(
        "/billing/sepay/webhook",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-SePay-Signature": f"sha256={digest}",
            "X-SePay-Timestamp": str(ts),
        },
    )
    return response.status_code


async def test_replayed_and_duplicate_deliveries_grant_credits_once(
    client: AsyncClient, api_db: AsyncSession
) -> None:
    db = api_db
    user = User(
        clerk_id=f"user_{uuid.uuid4().hex}",
        email=f"{uuid.uuid4().hex}@example.test",
        credits_remaining=0,
    )
    db.add(user)
    await db.flush()
    code = "HR" + uuid.uuid4().hex[:16].upper()
    db.add(
        SePayTransaction(
            user_id=user.id, payment_code=code, amount_vnd=50_000, credits=100, plan_id="starter"
        )
    )
    await db.commit()

    sepay_id = str(uuid.uuid4().int % 10**9)
    transfer = {"id": sepay_id, "transferType": "in", "transferAmount": 50_000, "content": code}
    assert await _deliver(client, transfer) == 200
    assert await _deliver(client, transfer) == 200
    # A second bank notification for the same code (new SePay id) finds no pending payment.
    assert await _deliver(client, {**transfer, "id": sepay_id + "1"}) == 200

    credits = (
        await db.execute(select(User.credits_remaining).where(User.id == user.id))
    ).scalar_one()
    grants = (
        await db.execute(
            select(func.count())
            .select_from(CreditTransaction)
            .where(
                CreditTransaction.user_id == user.id,
                CreditTransaction.action == CreditAction.pack_purchase,
            )
        )
    ).scalar_one()
    status = (
        await db.execute(
            select(SePayTransaction.status).where(SePayTransaction.payment_code == code)
        )
    ).scalar_one()
    assert (credits, grants, status) == (100, 1, "completed")
