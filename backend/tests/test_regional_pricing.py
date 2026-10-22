"""Region-aware pricing: market resolution, per-market tiers, VND passes and US quarterly plans."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import stripe
from starlette.requests import Request

from app.api import billing
from app.auth.clerk import get_current_user_optional
from app.database import get_db
from app.main import app
from app.models.user import User, UserTier
from app.services.market import market_from_headers, resolve_market


def _request(headers: dict[str, str]) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw})


def _user(market: str | None = None) -> User:
    return User(
        id=uuid.uuid4(),
        clerk_id="test_user",
        email="u@test.local",
        tier=UserTier.free,
        credits_remaining=0,
        market=market,
    )


def _fake_db(results: list | None = None, user: User | None = None) -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock(side_effect=results or [])
    db.get = AsyncMock(return_value=user)
    db.commit = AsyncMock()
    return db


def _result(scalar: object = None) -> MagicMock:
    res = MagicMock()
    res.scalar_one_or_none.return_value = scalar
    return res


async def _get(client, path: str, user: User | None = None, **kwargs):
    app.dependency_overrides[get_db] = lambda: _fake_db()
    app.dependency_overrides[get_current_user_optional] = lambda: user
    try:
        return await client.get(path, **kwargs)
    finally:
        app.dependency_overrides.clear()


async def _post_stripe_event(client, event: dict, db: MagicMock) -> int:
    app.dependency_overrides[get_db] = lambda: db
    try:
        with (
            patch.object(billing.settings, "stripe_webhook_secret", "whsec_test"),
            patch(
                "app.api.billing.stripe.Webhook.construct_event",
                return_value=stripe.Event.construct_from(event, None),
            ),
        ):
            resp = await client.post(
                "/billing/webhook", content=b"{}", headers={"stripe-signature": "t=1,v1=x"}
            )
    finally:
        app.dependency_overrides.clear()
    return resp.status_code


@pytest.fixture(autouse=True)
def payos_ready():
    with (
        patch.object(billing.settings, "payments_provider", "stripe"),
        patch.object(billing.settings, "payos_enabled", True),
        patch.object(billing.settings, "payos_client_id", "c"),
        patch.object(billing.settings, "payos_api_key", "k"),
        patch.object(billing.settings, "payos_checksum_key", "ck"),
    ):
        yield


# ── Market resolution ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("headers", "market"),
    [
        ({}, "us"),
        ({"Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8"}, "vn"),
        ({"Accept-Language": "vi"}, "vn"),
        ({"Accept-Language": "en-US,en;q=0.9,vi;q=0.8"}, "us"),
        ({"CF-IPCountry": "VN", "Accept-Language": "en-US"}, "vn"),
        ({"X-Geo-Country": "vn"}, "vn"),
        ({"CF-IPCountry": "US", "Accept-Language": "en-GB"}, "us"),
    ],
)
def test_market_defaults_from_headers(headers: dict[str, str], market: str) -> None:
    assert market_from_headers(_request(headers)) == market


def test_explicit_market_wins_over_headers() -> None:
    vn_request = _request({"Accept-Language": "vi-VN", "CF-IPCountry": "VN"})
    assert resolve_market(vn_request, _user("us")) == "us"
    assert resolve_market(vn_request, _user("other")) == "other"
    assert resolve_market(vn_request, _user(None)) == "vn"
    assert resolve_market(vn_request, _user("us"), "vn") == "vn"
    assert resolve_market(_request({}), None, "bogus") == "us"


async def test_get_market_defaults_from_accept_language(client) -> None:
    resp = await _get(client, "/billing/market", headers={"Accept-Language": "vi-VN"})
    assert resp.status_code == 200
    assert resp.json() == {
        "market": "vn",
        "currency": "vnd",
        "gateway": "payos",
        "explicit": False,
        "method": "bank",
        "methods": ["bank"],
    }


async def test_get_market_uses_saved_choice(client) -> None:
    resp = await _get(
        client, "/billing/market", _user("other"), headers={"Accept-Language": "vi-VN"}
    )
    assert resp.json() == {
        "market": "other",
        "currency": "usd",
        "gateway": "stripe",
        "explicit": True,
        "method": "card",
        "methods": ["card"],
    }


async def test_set_market_saves_choice(client, override_user) -> None:
    user = _user()
    override_user(user)
    db = _fake_db()
    app.dependency_overrides[get_db] = lambda: db
    resp = await client.put("/billing/market", json={"market": "vn"})
    assert resp.status_code == 200
    assert resp.json()["market"] == "vn"
    assert resp.json()["currency"] == "vnd"
    assert user.market == "vn"
    db.commit.assert_awaited_once()

    resp = await client.put("/billing/market", json={"market": "us"})
    assert resp.json()["currency"] == "usd"
    assert user.market == "us"


async def test_set_market_rejects_unknown_market(client, override_user) -> None:
    override_user(_user())
    app.dependency_overrides[get_db] = lambda: _fake_db()
    resp = await client.put("/billing/market", json={"market": "eu"})
    assert resp.status_code == 422


# ── Tiers per market ─────────────────────────────────────────────────────────


def _priced(payload: dict) -> dict[str, dict]:
    return {t["id"]: t["prices"] for t in payload["tiers"] if t["prices"]}


async def test_vn_tiers_are_vnd_passes_including_season_pass(client) -> None:
    resp = await _get(client, "/billing/tiers", _user("vn"))
    prices = _priced(resp.json())
    assert set(prices) == {"pro", "max"}
    pro, mx = prices["pro"], prices["max"]
    assert list(pro) == ["monthly", "quarterly", "yearly"]
    assert {p["currency"] for t in prices.values() for p in t.values()} == {"vnd"}
    assert not any(p["renews"] for t in prices.values() for p in t.values())
    assert pro["quarterly"]["plan_id"] == "payos_pro_quarterly"
    assert (pro["quarterly"]["price"], mx["quarterly"]["price"]) == (249_000, 629_000)
    assert (pro["quarterly"]["months"], pro["quarterly"]["credits"]) == (3, 900)
    assert (pro["monthly"]["price"], pro["yearly"]["price"]) == (99_000, 790_000)
    assert (mx["monthly"]["price"], mx["yearly"]["price"]) == (249_000, 1_990_000)
    assert "price_usd" not in pro["monthly"]


async def test_vn_tiers_fall_back_to_sepay_only_without_payos(client) -> None:
    with (
        patch.object(billing.settings, "payos_enabled", False),
        patch.object(billing.settings, "sepay_enabled", True),
        patch.object(billing.settings, "sepay_bank_code", "Vietcombank"),
        patch.object(billing.settings, "sepay_account_number", "123"),
    ):
        resp = await _get(client, "/billing/tiers?market=vn")
        assert _priced(resp.json())["pro"]["quarterly"]["plan_id"] == "sepay_pro_quarterly"
        with patch.object(billing.settings, "payos_enabled", True):
            resp = await _get(client, "/billing/tiers?market=vn")
    assert _priced(resp.json())["pro"]["quarterly"]["plan_id"] == "payos_pro_quarterly"


async def test_vn_falls_back_to_usd_without_vnd_gateway(client) -> None:
    with (
        patch.object(billing.settings, "payos_enabled", False),
        patch.object(billing.settings, "sepay_enabled", False),
    ):
        market = await _get(client, "/billing/market?market=vn")
        resp = await _get(client, "/billing/tiers?market=vn")
    assert market.json()["currency"] == "usd"
    assert market.json()["gateway"] == "stripe"
    pro = _priced(resp.json())["pro"]
    assert pro["monthly"]["plan_id"] == "pro_monthly"
    assert pro["monthly"]["currency"] == "usd"


async def test_us_tiers_hide_quarterly_when_price_unset(client) -> None:
    with (
        patch.object(billing.settings, "stripe_price_pro_quarterly", ""),
        patch.object(billing.settings, "stripe_price_max_quarterly", ""),
    ):
        resp = await _get(client, "/billing/tiers", _user("us"))
        plans = await _get(client, "/billing/plans")
    prices = _priced(resp.json())
    assert list(prices["pro"]) == ["monthly", "yearly"]
    assert {p["currency"] for t in prices.values() for p in t.values()} == {"usd"}
    assert all(p["renews"] for t in prices.values() for p in t.values())
    assert prices["pro"]["monthly"]["plan_id"] == "pro_monthly"
    assert "pro_quarterly" not in {p["id"] for p in plans.json()}


async def test_us_tiers_show_quarterly_when_price_set(client) -> None:
    with (
        patch.object(billing.settings, "stripe_price_pro_quarterly", "price_pro_q"),
        patch.object(billing.settings, "stripe_price_max_quarterly", "price_max_q"),
    ):
        resp = await _get(client, "/billing/tiers?market=us", _user("vn"))
        plans = await _get(client, "/billing/plans")
    prices = _priced(resp.json())
    assert list(prices["pro"]) == ["monthly", "quarterly", "yearly"]
    assert prices["pro"]["quarterly"] | {"per_month": None} == {
        "plan_id": "pro_quarterly",
        "gateway": "stripe",
        "currency": "usd",
        "renews": True,
        "months": 3,
        "credits": 900,
        "price": 29,
        "per_month": None,
        "savings_percent": 19,
    }
    assert prices["max"]["quarterly"]["price"] == 69
    assert {"pro_quarterly", "max_quarterly"} <= {p["id"] for p in plans.json()}


async def test_other_market_is_priced_in_usd(client) -> None:
    resp = await _get(client, "/billing/tiers?market=other")
    assert _priced(resp.json())["max"]["yearly"]["currency"] == "usd"


# ── VND season pass ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("plan_id", "amount", "credits", "tier"),
    [
        ("payos_pro_quarterly", 249_000, 900, UserTier.pro),
        ("payos_max_quarterly", 629_000, 3000, UserTier.max),
    ],
)
async def test_season_pass_grants_92_days(
    client, plan_id: str, amount: int, credits: int, tier: UserTier
) -> None:
    user = _user()
    txn = SimpleNamespace(user_id=user.id, amount_vnd=amount, credits=credits, plan_id=plan_id)
    payos = MagicMock()
    payos.verify_webhook.return_value = True
    payos.parse_webhook_payload.return_value = {
        "order_code": "123",
        "amount_vnd": amount,
        "payment_link_id": "pl_1",
        "transaction_date": "2026-10-12",
    }
    payos.check_idempotency = AsyncMock(return_value=False)
    payos.find_pending_transaction = AsyncMock(return_value=txn)
    payos.mark_completed = AsyncMock()
    app.dependency_overrides[get_db] = lambda: _fake_db(user=user)
    try:
        with (
            patch.object(billing.settings, "payos_enabled", True),
            patch.object(billing.settings, "payos_checksum_key", "ck"),
            patch("app.api.billing.PayOSService", return_value=payos),
            patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits,
        ):
            resp = await client.post("/billing/payos/webhook", json={"data": {}})
    finally:
        app.dependency_overrides.clear()
    assert resp.json()["success"] is True
    assert add_credits.await_args.args[2] == credits
    assert user.tier == tier
    assert user.tier_expires_at is not None
    remaining = user.tier_expires_at - datetime.now(UTC)
    assert timedelta(days=91) < remaining <= timedelta(days=92)


# ── US quarterly Stripe plans ────────────────────────────────────────────────


async def test_quarterly_price_maps_to_tier_on_subscription_update(client) -> None:
    user = _user()
    db = _fake_db([_result(user)])
    event = {
        "id": "evt_sub_q",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "customer": "cus_1",
                "status": "active",
                "items": {"data": [{"price": {"id": "price_max_q"}}]},
            }
        },
    }
    with patch.object(billing.settings, "stripe_price_max_quarterly", "price_max_q"):
        assert await _post_stripe_event(client, event, db) == 200
    assert user.tier == UserTier.max
    assert user.tier_expires_at is None


async def test_quarterly_renewal_grants_quarter_credits(client) -> None:
    user = _user()
    db = _fake_db([_result(), _result(), _result(user)])
    event = {
        "id": "evt_inv_q",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_q",
                "customer": "cus_1",
                "billing_reason": "subscription_cycle",
                "lines": {"data": [{"price": {"id": "price_pro_q"}}]},
            }
        },
    }
    with (
        patch.object(billing.settings, "stripe_price_pro_quarterly", "price_pro_q"),
        patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits,
    ):
        assert await _post_stripe_event(client, event, db) == 200
    assert add_credits.await_args.args[2] == 900


async def test_quarterly_checkout_sets_plan_tier(client) -> None:
    user = _user()
    db = _fake_db([_result(user), _result(), _result()])
    event = {
        "id": "evt_cs_q",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_q",
                "mode": "subscription",
                "metadata": {
                    "user_id": str(user.id),
                    "plan_id": "pro_quarterly",
                    "credits": "900",
                },
            }
        },
    }
    with patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits:
        assert await _post_stripe_event(client, event, db) == 200
    assert add_credits.await_args.args[2] == 900
    assert user.tier == UserTier.pro
