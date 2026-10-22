"""Dodo Payments: webhook signatures, card routing, checkout/portal and entitlements (DB-free)."""

import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.api import billing
from app.auth.clerk import get_current_user_optional
from app.database import get_db
from app.main import app
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import User, UserTier
from app.services import dodo
from app.services.dodo import DodoClient, DodoError, verify_webhook

SITE = "https://app.hireready.test"
SECRET = "whsec_" + base64.b64encode(b"dodo-test-signing-key-32-bytes!!").decode()
PRODUCTS = {
    "starter": "pdt_starter",
    "popular": "pdt_popular",
    "power": "pdt_power",
    "pro_monthly": "pdt_pro_m",
    "pro_yearly": "pdt_pro_y",
    "max_monthly": "pdt_max_m",
    "max_yearly": "pdt_max_y",
}


def _sign(body: bytes, webhook_id: str = "msg_1", ts: int | None = None, secret: str = SECRET):
    ts = int(time.time()) if ts is None else ts
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signed = f"{webhook_id}.{ts}.".encode() + body
    sig = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return {
        "webhook-id": webhook_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": f"v1,{sig}",
        "content-type": "application/json",
    }


def _user(**kw) -> User:
    fields = {
        "id": uuid.uuid4(),
        "clerk_id": "test_user",
        "email": "buyer@test.local",
        "tier": UserTier.free,
        "credits_remaining": 0,
    }
    fields.update(kw)
    return User(**fields)


@pytest.fixture(autouse=True)
def settings_env() -> Iterator[None]:
    with (
        patch.object(billing.settings, "payments_provider", "sepay"),
        patch.object(billing.settings, "payments_usd_vnd_rate", 26_000),
        patch.object(billing.settings, "beta_mode", False),
        patch.object(billing.settings, "payos_enabled", False),
        patch.object(billing.settings, "sepay_enabled", True),
        patch.object(billing.settings, "sepay_bank_code", "Vietcombank"),
        patch.object(billing.settings, "sepay_account_number", "0123456789"),
        patch.object(billing.settings, "public_site_url", SITE),
        patch.object(billing.settings, "dodo_api_key", "dodo_test_key"),
        patch.object(billing.settings, "dodo_webhook_secret", SECRET),
        patch.object(billing.settings, "dodo_environment", "test_mode"),
        patch.object(billing.settings, "dodo_product_ids", PRODUCTS),
    ):
        yield
    app.dependency_overrides.clear()


# ── Standard Webhooks signature ──────────────────────────────────────────────


def test_signature_accepts_valid_and_rotated_secrets() -> None:
    body = b'{"type":"payment.succeeded"}'
    h = _sign(body)
    args = (body, h["webhook-id"], h["webhook-timestamp"])
    assert verify_webhook(SECRET, *args, h["webhook-signature"])
    rotated = f"v1,{base64.b64encode(b'x' * 32).decode()} {h['webhook-signature']}"
    assert verify_webhook(SECRET, *args, rotated)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b, h: (b + b" ", h),
        lambda b, h: (b, {**h, "webhook-id": "msg_2"}),
        lambda b, h: (b, {**h, "webhook-signature": h["webhook-signature"].replace("v1", "v2")}),
        lambda b, h: (b, {**h, "webhook-signature": ""}),
        lambda b, h: (b, {**h, "webhook-timestamp": "not-a-number"}),
    ],
)
def test_signature_rejects_tampering(mutate) -> None:
    body = b'{"type":"payment.succeeded"}'
    body, h = mutate(body, _sign(body))
    assert not verify_webhook(
        SECRET, body, h["webhook-id"], h["webhook-timestamp"], h["webhook-signature"]
    )


def test_signature_rejects_wrong_secret_and_stale_timestamp() -> None:
    body = b"{}"
    other = "whsec_" + base64.b64encode(b"another-key").decode()
    h = _sign(body, secret=other)
    assert not verify_webhook(
        SECRET, body, h["webhook-id"], h["webhook-timestamp"], h["webhook-signature"]
    )
    old = _sign(body, ts=int(time.time()) - 600)
    assert not verify_webhook(
        SECRET, body, old["webhook-id"], old["webhook-timestamp"], old["webhook-signature"]
    )
    assert not verify_webhook("whsec_%%%", body, h["webhook-id"], h["webhook-timestamp"], "v1,x")


# ── Routing ──────────────────────────────────────────────────────────────────


async def _get(client, path: str):
    app.dependency_overrides[get_current_user_optional] = lambda: None
    app.dependency_overrides[get_db] = lambda: MagicMock()
    return await client.get(path)


async def test_international_defaults_to_dodo_card(client) -> None:
    info = (await _get(client, "/billing/market?market=us")).json()
    assert info | {"explicit": None} == {
        "market": "us",
        "currency": "usd",
        "gateway": "dodo",
        "explicit": None,
        "method": "card",
        "methods": ["card", "bank"],
    }
    tiers = (await _get(client, "/billing/tiers?market=us")).json()["tiers"]
    pro = next(t for t in tiers if t["id"] == "pro")["prices"]
    assert set(pro) == {"monthly", "yearly"}  # quarterly has no Dodo product
    assert pro["monthly"] == {
        "plan_id": "dodo_pro_monthly",
        "gateway": "dodo",
        "currency": "usd",
        "renews": True,
        "months": 1,
        "credits": 300,
        "price": 12,
        "per_month": 12,
        "savings_percent": 0,
    }


async def test_international_can_choose_bank_transfer(client) -> None:
    info = (await _get(client, "/billing/market?market=us&method=bank")).json()
    assert (info["gateway"], info["currency"], info["method"]) == ("sepay", "vnd", "bank")
    tiers = (await _get(client, "/billing/tiers?market=us&method=bank")).json()["tiers"]
    pro = next(t for t in tiers if t["id"] == "pro")["prices"]
    assert pro["monthly"]["plan_id"] == "sepay_intl_pro_monthly"


async def test_vietnam_defaults_to_bank_and_can_choose_card(client) -> None:
    vn = (await _get(client, "/billing/market?market=vn")).json()
    assert (vn["gateway"], vn["method"], vn["methods"]) == ("sepay", "bank", ["card", "bank"])
    card = (await _get(client, "/billing/market?market=vn&method=card")).json()
    assert (card["gateway"], card["currency"]) == ("dodo", "usd")


async def test_without_dodo_keys_international_falls_back_to_sepay(client) -> None:
    with patch.object(billing.settings, "dodo_api_key", ""):
        info = (await _get(client, "/billing/market?market=us&method=card")).json()
        assert (info["gateway"], info["methods"]) == ("sepay", ["bank"])
        assert (await _get(client, "/billing/dodo/plans")).status_code == 503


def test_app_config_reports_dodo_for_international_markets() -> None:
    from app.api.app_config import build_app_config

    payments = build_app_config().payments
    assert (payments["us"].gateway, payments["us"].currency) == ("dodo", "usd")
    assert payments["vn"].gateway == "sepay"


async def test_dodo_plans_hide_product_ids(client) -> None:
    plans = (await _get(client, "/billing/dodo/plans")).json()
    assert {p["id"] for p in plans} == {f"dodo_{k}" for k in PRODUCTS}
    assert all("stripe_price_id" not in p and "pdt_" not in json.dumps(p) for p in plans)


# ── Checkout and portal ──────────────────────────────────────────────────────


def _checkout_body(plan_id: str) -> dict:
    return {
        "plan_id": plan_id,
        "success_url": f"{SITE}/billing?success=true",
        "cancel_url": f"{SITE}/pricing",
    }


async def test_checkout_creates_session_with_metadata(client, override_user) -> None:
    user = _user()
    override_user(user)
    create = AsyncMock(
        return_value={
            "session_id": "cks_1",
            "checkout_url": "https://test.checkout.dodopayments.com/s/1",
        }
    )
    with patch.object(DodoClient, "create_checkout_session", create):
        resp = await client.post("/billing/dodo/checkout", json=_checkout_body("dodo_max_yearly"))
    assert resp.status_code == 200
    assert resp.json() == {"checkout_url": "https://test.checkout.dodopayments.com/s/1"}
    kwargs = create.await_args.kwargs
    assert kwargs["product_id"] == "pdt_max_y"
    assert kwargs["metadata"] == {"user_id": str(user.id), "plan_id": "max_yearly"}
    assert kwargs["email"] == "buyer@test.local"
    assert kwargs["return_url"] == f"{SITE}/billing?success=true"


@pytest.mark.parametrize(
    "plan_id", ["max_yearly", "dodo_pro_quarterly", "dodo_bogus", "sepay_starter"]
)
async def test_checkout_rejects_unknown_or_unconfigured_plans(
    client, override_user, plan_id
) -> None:
    override_user(_user())
    with patch.object(DodoClient, "create_checkout_session", AsyncMock()) as create:
        resp = await client.post("/billing/dodo/checkout", json=_checkout_body(plan_id))
    assert resp.status_code == 400
    create.assert_not_awaited()


async def test_checkout_disabled_without_keys_and_in_beta(client, override_user) -> None:
    override_user(_user())
    with patch.object(billing.settings, "dodo_webhook_secret", ""):
        resp = await client.post("/billing/dodo/checkout", json=_checkout_body("dodo_starter"))
    assert resp.status_code == 503
    with patch.object(billing.settings, "beta_mode", True):
        resp = await client.post("/billing/dodo/checkout", json=_checkout_body("dodo_starter"))
    assert resp.status_code == 403


async def test_checkout_maps_dodo_errors_to_502(client, override_user) -> None:
    override_user(_user())
    with patch.object(
        DodoClient, "create_checkout_session", AsyncMock(side_effect=DodoError("boom"))
    ):
        resp = await client.post("/billing/dodo/checkout", json=_checkout_body("dodo_starter"))
    assert resp.status_code == 502


async def test_portal_requires_dodo_customer(client, override_user) -> None:
    override_user(_user())
    assert (await client.post("/billing/dodo/portal")).status_code == 404
    override_user(_user(dodo_customer_id="cus_1"))
    portal = AsyncMock(return_value="https://test.customer.dodopayments.com/p/1")
    with patch.object(DodoClient, "create_portal_session", portal):
        resp = await client.post("/billing/dodo/portal")
    assert resp.json() == {"url": "https://test.customer.dodopayments.com/p/1"}
    assert portal.await_args.args == ("cus_1", f"{SITE}/billing")


async def test_client_sends_documented_requests() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/checkouts":
            return httpx.Response(200, json={"session_id": "cks_1", "checkout_url": "https://c/1"})
        return httpx.Response(200, json={"link": "https://portal/1"})

    client = DodoClient(transport=httpx.MockTransport(handler))
    try:
        session = await client.create_checkout_session(
            product_id="pdt_1",
            email="a@b.c",
            name=None,
            return_url="https://r",
            cancel_url=None,
            metadata={"user_id": "u"},
        )
        link = await client.create_portal_session("cus_1", "https://back")
    finally:
        await client.close()
    assert session["checkout_url"] == "https://c/1" and link == "https://portal/1"
    assert str(seen[0].url) == "https://test.dodopayments.com/checkouts"
    assert seen[0].headers["authorization"].split(" ") == ["Bearer", "dodo_test_key"]
    assert json.loads(seen[0].content) == {
        "product_cart": [{"product_id": "pdt_1", "quantity": 1}],
        "customer": {"email": "a@b.c"},
        "return_url": "https://r",
        "metadata": {"user_id": "u"},
    }
    assert seen[1].url.path == "/customers/cus_1/customer-portal/session"
    assert seen[1].url.params["return_url"] == "https://back"


def test_live_environment_uses_live_host() -> None:
    with patch.object(billing.settings, "dodo_environment", "live_mode"):
        assert str(DodoClient()._client.base_url).startswith(dodo.BASE_URLS["live_mode"])


# ── Webhook entitlements ─────────────────────────────────────────────────────


def _result(scalar: object = None, scalars: list | None = None) -> MagicMock:
    res = MagicMock()
    res.scalar_one_or_none.return_value = scalar
    res.scalar_one.return_value = scalar
    res.scalars.return_value.all.return_value = scalars or []
    return res


def _db(user: User | None, execute_results: list | None = None) -> MagicMock:
    db = MagicMock()
    db.get = AsyncMock(return_value=user)
    db.commit = AsyncMock()
    db.execute = (
        AsyncMock(side_effect=execute_results)
        if execute_results is not None
        else AsyncMock(return_value=_result())
    )
    return db


async def _post(client, db: MagicMock, event: dict, webhook_id: str = "msg_1"):
    app.dependency_overrides[get_db] = lambda: db
    body = json.dumps(event).encode()
    with patch("app.api.billing.discord.schedule_sync"):
        return await client.post(
            "/billing/dodo/webhook", content=body, headers=_sign(body, webhook_id)
        )


def _payment(user: User, plan_id: str, **extra) -> dict:
    data = {
        "payload_type": "Payment",
        "payment_id": "pay_1",
        "customer": {"customer_id": "cus_1", "email": user.email},
        "metadata": {"user_id": str(user.id), "plan_id": plan_id},
        "total_amount": 1200,
        "currency": "USD",
        "checkout_session_id": "cks_1",
    }
    data.update(extra)
    return {"type": "payment.succeeded", "data": data}


def _added(db: MagicMock) -> list[CreditTransaction]:
    return [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], CreditTransaction)]


async def test_webhook_rejects_bad_signature(client) -> None:
    db = _db(_user())
    app.dependency_overrides[get_db] = lambda: db
    body = json.dumps(_payment(_user(), "starter")).encode()
    headers = _sign(body) | {"webhook-signature": "v1,AAAA"}
    resp = await client.post("/billing/dodo/webhook", content=body, headers=headers)
    assert resp.status_code == 401
    db.execute.assert_not_awaited()


async def test_pack_payment_grants_credits_and_links_customer(client) -> None:
    user = _user()
    db = _db(user)
    resp = await _post(client, db, _payment(user, "popular"))
    assert resp.status_code == 200
    (txn,) = _added(db)
    assert (txn.delta, txn.action, txn.reference_id) == (
        200,
        CreditAction.pack_purchase,
        "dodo:pay_1",
    )
    assert user.dodo_customer_id == "cus_1"
    assert user.tier == UserTier.free


async def test_payment_redelivery_is_idempotent(client) -> None:
    user = _user()
    db = _db(user, [_result(), _result(scalar=uuid.uuid4())])
    await _post(client, db, _payment(user, "popular"))
    assert _added(db) == []


async def test_subscription_payment_sets_tier_and_renewal_uses_renewal_action(client) -> None:
    user = _user(tier=UserTier.pro, tier_expires_at=datetime.now(UTC) + timedelta(days=3))
    db = _db(user)
    await _post(client, db, _payment(user, "max_monthly", subscription_id="sub_1"))
    assert (user.tier, user.tier_expires_at) == (UserTier.max, None)
    assert _added(db)[0].delta == 1000

    renewal = _payment(user, "max_monthly", subscription_id="sub_1", checkout_session_id=None)
    renewal["data"]["payment_id"] = "pay_2"
    db2 = _db(user)
    await _post(client, db2, renewal, "msg_2")
    (txn,) = _added(db2)
    assert (txn.action, txn.reference_id) == (CreditAction.subscription_renewal, "dodo:pay_2")


async def test_renewal_without_metadata_resolves_plan_from_subscription(client) -> None:
    user = _user(dodo_customer_id="cus_1")
    event = _payment(user, "x", subscription_id="sub_1", checkout_session_id=None)
    event["data"]["metadata"] = {}
    db = _db(user, [_result(scalar=user), _result(), _result(), _result()])
    with patch.object(
        DodoClient, "get_subscription", AsyncMock(return_value={"product_id": "pdt_pro_y"})
    ):
        await _post(client, db, event)
    (txn,) = _added(db)
    assert txn.delta == 3600
    assert user.tier == UserTier.pro


def _subscription(user: User, event_type: str, **extra) -> dict:
    data = {
        "payload_type": "Subscription",
        "subscription_id": "sub_1",
        "product_id": "pdt_pro_m",
        "status": "active",
        "customer": {"customer_id": "cus_1"},
        "metadata": {"user_id": str(user.id), "plan_id": "pro_monthly"},
        "next_billing_date": "2026-11-17T00:00:00Z",
        "cancel_at_next_billing_date": False,
    }
    data.update(extra)
    return {"type": event_type, "data": data}


async def test_subscription_active_grants_tier_without_credits(client) -> None:
    user = _user()
    db = _db(user)
    await _post(client, db, _subscription(user, "subscription.active"))
    assert (user.tier, user.tier_expires_at) == (UserTier.pro, None)
    assert _added(db) == []


async def test_cancel_at_period_end_keeps_access_until_next_billing_date(client) -> None:
    user = _user(tier=UserTier.pro)
    event = _subscription(
        user, "subscription.cancelled", status="cancelled", cancel_at_next_billing_date=True
    )
    await _post(client, _db(user), event)
    assert user.tier == UserTier.pro
    assert user.tier_expires_at == datetime(2026, 11, 17, tzinfo=UTC)


@pytest.mark.parametrize(
    "event_type", ["subscription.cancelled", "subscription.on_hold", "subscription.expired"]
)
async def test_immediate_cancel_and_failures_downgrade(client, event_type: str) -> None:
    user = _user(tier=UserTier.max)
    await _post(client, _db(user), _subscription(user, event_type, status="on_hold"))
    assert user.tier == UserTier.free


async def test_revoke_leaves_bank_transfer_pass_alone(client) -> None:
    expires = datetime.now(UTC) + timedelta(days=20)
    user = _user(tier=UserTier.pro, tier_expires_at=expires)
    await _post(client, _db(user), _subscription(user, "subscription.on_hold", status="on_hold"))
    assert (user.tier, user.tier_expires_at) == (UserTier.pro, expires)


async def test_refund_claws_back_the_payment_grant(client) -> None:
    user = _user(credits_remaining=150)
    grant = CreditTransaction(user_id=user.id, delta=200, reference_id="dodo:pay_1")
    db = _db(user, [_result(), _result(), _result(scalars=[grant]), _result(scalar=0), _result()])
    event = {
        "type": "refund.succeeded",
        "data": {"payload_type": "Refund", "payment_id": "pay_1", "is_partial": False},
    }
    await _post(client, db, event, "msg_r1")
    (txn,) = _added(db)
    assert (txn.delta, txn.reference_id) == (-150, "dodo:pay_1:msg_r1")


async def test_partial_refund_claws_back_proportionally(client) -> None:
    user = _user(credits_remaining=500)
    grant = CreditTransaction(user_id=user.id, delta=200, reference_id="dodo:pay_1")
    db = _db(user, [_result(), _result(), _result(scalars=[grant]), _result(scalar=0), _result()])
    event = {
        "type": "refund.succeeded",
        "data": {
            "payload_type": "Refund",
            "payment_id": "pay_1",
            "is_partial": True,
            "amount": 300,
        },
    }
    with patch.object(DodoClient, "get_payment", AsyncMock(return_value={"total_amount": 1200})):
        await _post(client, db, event, "msg_r2")
    assert _added(db)[0].delta == -50


async def test_account_deletion_cancels_active_dodo_subscriptions() -> None:
    from app.services.account_service import AccountDeletionService, DeletionReport

    service = AccountDeletionService(MagicMock())
    report = DeletionReport()
    with (
        patch.object(
            DodoClient, "list_active_subscription_ids", AsyncMock(return_value=["sub_1", "sub_2"])
        ) as listed,
        patch.object(DodoClient, "cancel_subscription", AsyncMock()) as cancel,
    ):
        await service._cancel_dodo_subscriptions(_user(dodo_customer_id="cus_1"), report)
        await service._cancel_dodo_subscriptions(_user(), report)
    listed.assert_awaited_once_with("cus_1")
    assert [c.args for c in cancel.await_args_list] == [("sub_1",), ("sub_2",)]
    assert report.warnings == []
