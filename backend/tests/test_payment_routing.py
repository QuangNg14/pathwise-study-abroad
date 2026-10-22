"""Routing without Dodo: every market pays SePay in VND unless PAYMENTS_PROVIDER says otherwise."""

import uuid
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api import billing
from app.auth.clerk import get_current_user_optional
from app.database import get_db
from app.main import app
from app.models.user import User, UserTier

SITE = "https://app.hireready.test"


def _user() -> User:
    return User(
        id=uuid.uuid4(),
        clerk_id="test_user",
        email="u@test.local",
        tier=UserTier.free,
        credits_remaining=0,
    )


@pytest.fixture(autouse=True)
def routing() -> Iterator[None]:
    with (
        patch.object(billing.settings, "payments_provider", "sepay"),
        patch.object(billing.settings, "payments_usd_vnd_rate", 26_000),
        patch.object(billing.settings, "beta_mode", False),
        patch.object(billing.settings, "payos_enabled", False),
        patch.object(billing.settings, "stripe_secret_key", "sk_test_x"),
        patch.object(billing.settings, "dodo_api_key", ""),
    ):
        yield


@pytest.fixture
def sepay_ready() -> Iterator[None]:
    with (
        patch.object(billing.settings, "sepay_enabled", True),
        patch.object(billing.settings, "sepay_bank_code", "Vietcombank"),
        patch.object(billing.settings, "sepay_account_number", "0123456789"),
        patch.object(billing.settings, "sepay_account_name", "CEO NAME"),
    ):
        yield


@pytest.fixture
def sepay_missing() -> Iterator[None]:
    with (
        patch.object(billing.settings, "sepay_enabled", False),
        patch.object(billing.settings, "sepay_bank_code", ""),
        patch.object(billing.settings, "sepay_account_number", ""),
    ):
        yield


async def _get(client, path: str):
    app.dependency_overrides[get_current_user_optional] = lambda: None
    app.dependency_overrides[get_db] = lambda: MagicMock()
    try:
        return await client.get(path)
    finally:
        app.dependency_overrides.clear()


def test_provider_defaults_to_sepay() -> None:
    assert type(billing.settings).model_fields["payments_provider"].default == "sepay"


@pytest.mark.parametrize("market", ["vn", "us", "other"])
async def test_every_market_routes_to_sepay(client, sepay_ready: None, market: str) -> None:
    resp = await _get(client, f"/billing/market?market={market}")
    assert resp.json() | {"explicit": None} == {
        "market": market,
        "currency": "vnd",
        "gateway": "sepay",
        "explicit": None,
        "method": "bank",
        "methods": ["bank"],
    }


async def test_international_tiers_are_converted_usd_prices(client, sepay_ready: None) -> None:
    resp = await _get(client, "/billing/tiers?market=us")
    pro = next(t for t in resp.json()["tiers"] if t["id"] == "pro")["prices"]
    assert pro["monthly"] == {
        "plan_id": "sepay_intl_pro_monthly",
        "gateway": "sepay",
        "currency": "vnd",
        "renews": False,
        "months": 1,
        "credits": 300,
        "price": 312_000,
        "per_month": 312_000,
        "savings_percent": 0,
        "approx_usd": 12,
    }
    assert pro["quarterly"]["plan_id"] == "sepay_intl_pro_quarterly"
    assert pro["quarterly"]["price"] == 754_000


async def test_vietnam_keeps_local_vnd_prices(client, sepay_ready: None) -> None:
    resp = await _get(client, "/billing/tiers?market=vn")
    pro = next(t for t in resp.json()["tiers"] if t["id"] == "pro")["prices"]
    assert pro["monthly"]["plan_id"] == "sepay_pro_monthly"
    assert pro["monthly"]["price"] == 99_000
    assert "approx_usd" not in pro["monthly"]


async def test_sepay_plans_follow_market(client, sepay_ready: None) -> None:
    us = (await _get(client, "/billing/sepay/plans?market=us")).json()
    vn = (await _get(client, "/billing/sepay/plans?market=vn")).json()
    assert {p["id"] for p in us} == {p["id"] for p in billing.SEPAY_INTL_PLANS}
    assert {p["id"] for p in vn} == {p["id"] for p in billing.SEPAY_PLANS}
    starter = next(p for p in us if p["id"] == "sepay_intl_starter")
    assert (starter["label"], starter["price_vnd"], starter["credits"]) == ("Starter", 52_000, 50)


@pytest.mark.parametrize("market", ["vn", "us"])
async def test_missing_sepay_credentials_means_no_checkout(
    client, sepay_missing: None, market: str
) -> None:
    info = (await _get(client, f"/billing/market?market={market}")).json()
    assert (info["gateway"], info["currency"]) == ("none", "usd")
    resp = await _get(client, f"/billing/tiers?market={market}")
    pro = next(t for t in resp.json()["tiers"] if t["id"] == "pro")["prices"]
    assert {p["gateway"] for p in pro.values()} == {"none"}
    assert (await _get(client, "/billing/sepay/plans")).status_code == 503


async def test_stripe_checkout_disabled_under_sepay(client, override_user) -> None:
    override_user(_user())
    app.dependency_overrides[get_db] = lambda: MagicMock()
    with (
        patch.object(billing.settings, "public_site_url", SITE),
        patch("app.api.billing.stripe.checkout.Session.create") as create,
    ):
        resp = await client.post(
            "/billing/checkout",
            json={"plan_id": "starter", "success_url": f"{SITE}/b", "cancel_url": f"{SITE}/b"},
        )
    assert resp.status_code == 503
    assert resp.json()["detail"]["error"] == "stripe_checkout_disabled"
    create.assert_not_called()


async def test_stripe_provider_restores_usd_routing(client, sepay_ready: None) -> None:
    with patch.object(billing.settings, "payments_provider", "stripe"):
        us = (await _get(client, "/billing/market?market=us")).json()
        vn = (await _get(client, "/billing/market?market=vn")).json()
    assert (us["gateway"], us["currency"]) == ("stripe", "usd")
    assert (vn["gateway"], vn["currency"]) == ("sepay", "vnd")


async def test_international_sepay_checkout_charges_converted_price(
    client, override_user, sepay_ready: None
) -> None:
    override_user(_user())
    db = MagicMock()
    db.commit = AsyncMock()
    app.dependency_overrides[get_db] = lambda: db
    resp = await client.post("/billing/sepay/checkout", json={"plan_id": "sepay_intl_max_yearly"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["amount_vnd"] == 5_174_000
    assert "amount=5174000" in data["qr_url"]
    txn = db.add.call_args.args[0]
    assert (txn.plan_id, txn.amount_vnd, txn.credits) == (
        "sepay_intl_max_yearly",
        5_174_000,
        12_000,
    )
