"""Free beta mode: every checkout is refused before any provider call; tiers expose the flag."""

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api import billing
from app.auth.clerk import get_current_user_optional
from app.database import get_db
from app.main import app
from tests.conftest import make_user

SITE = "https://app.hireready.test"
REDIRECTS = {"success_url": f"{SITE}/billing?success=true", "cancel_url": f"{SITE}/billing"}


@pytest.fixture
def gateways_ready() -> Iterator[None]:
    with (
        patch.object(billing.settings, "public_site_url", SITE),
        patch.object(billing.settings, "stripe_secret_key", "sk_test_x"),
        patch.object(billing.settings, "payments_provider", "stripe"),
        patch.dict(billing.PLANS[0], {"stripe_price_id": "price_starter"}),
        patch.object(billing.settings, "sepay_enabled", True),
        patch.object(billing.settings, "sepay_bank_code", "Vietcombank"),
        patch.object(billing.settings, "sepay_account_number", "0123456789"),
        patch.object(billing.settings, "payos_enabled", True),
        patch.object(billing.settings, "payos_client_id", "c"),
        patch.object(billing.settings, "payos_api_key", "k"),
        patch.object(billing.settings, "payos_checksum_key", "ck"),
    ):
        yield


@pytest.fixture
def providers() -> Iterator[SimpleNamespace]:
    payos = MagicMock()
    payos.create_payment_request = AsyncMock(
        return_value={"checkoutUrl": "https://pay.payos.test/x", "paymentLinkId": "pl_1"}
    )
    payos.close = AsyncMock()
    with (
        patch(
            "app.api.billing.stripe.checkout.Session.create",
            return_value=SimpleNamespace(url="https://checkout.stripe.test/s"),
        ) as stripe_create,
        patch("app.api.billing.stripe.Customer.create") as customer_create,
        patch("app.api.billing.PayOSService", return_value=payos) as payos_cls,
    ):
        yield SimpleNamespace(
            stripe_create=stripe_create,
            customer_create=customer_create,
            payos_cls=payos_cls,
            payos=payos,
        )


@pytest.fixture
def db(override_user) -> Iterator[MagicMock]:
    user = make_user()
    user.stripe_customer_id = "cus_1"
    override_user(user)
    fake = MagicMock()
    fake.commit = AsyncMock()
    fake.flush = AsyncMock()
    fake.execute = AsyncMock()
    app.dependency_overrides[get_db] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_db, None)


CHECKOUTS = [
    ("/billing/checkout", {"plan_id": "starter", **REDIRECTS}),
    ("/billing/sepay/checkout", {"plan_id": "sepay_pro_monthly"}),
    ("/billing/payos/checkout", {"plan_id": "payos_pro_monthly", **REDIRECTS}),
]


@pytest.mark.parametrize(("path", "body"), CHECKOUTS)
async def test_checkout_blocked_in_beta(
    client, gateways_ready: None, providers: SimpleNamespace, db: MagicMock, path: str, body: dict
) -> None:
    with patch.object(billing.settings, "beta_mode", True):
        resp = await client.post(path, json=body)
    assert resp.status_code == 403
    assert resp.json()["detail"] == {
        "error": "beta_checkout_disabled",
        "message": "Payments open at launch. Everything in the beta is free.",
    }
    providers.stripe_create.assert_not_called()
    providers.customer_create.assert_not_called()
    providers.payos_cls.assert_not_called()
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


async def test_beta_blocks_checkout_even_when_gateway_unconfigured(client, db: MagicMock) -> None:
    with (
        patch.object(billing.settings, "beta_mode", True),
        patch.object(billing.settings, "stripe_secret_key", ""),
    ):
        resp = await client.post("/billing/checkout", json={"plan_id": "starter", **REDIRECTS})
    assert resp.status_code == 403


async def test_stripe_checkout_unchanged_when_beta_off(
    client, gateways_ready: None, providers: SimpleNamespace, db: MagicMock
) -> None:
    with patch.object(billing.settings, "beta_mode", False):
        resp = await client.post("/billing/checkout", json={"plan_id": "starter", **REDIRECTS})
    assert resp.status_code == 200
    assert resp.json()["checkout_url"] == "https://checkout.stripe.test/s"
    providers.stripe_create.assert_called_once()


async def test_sepay_checkout_unchanged_when_beta_off(
    client, gateways_ready: None, providers: SimpleNamespace, db: MagicMock
) -> None:
    with patch.object(billing.settings, "beta_mode", False):
        resp = await client.post("/billing/sepay/checkout", json={"plan_id": "sepay_pro_monthly"})
    assert resp.status_code == 200
    assert billing.SEPAY_CODE_RE.fullmatch(resp.json()["payment_code"])
    assert db.add.call_args.args[0].plan_id == "sepay_pro_monthly"


async def test_payos_checkout_unchanged_when_beta_off(
    client, gateways_ready: None, providers: SimpleNamespace, db: MagicMock
) -> None:
    with patch.object(billing.settings, "beta_mode", False):
        resp = await client.post(
            "/billing/payos/checkout", json={"plan_id": "payos_pro_monthly", **REDIRECTS}
        )
    assert resp.status_code == 200
    assert resp.json()["checkout_url"] == "https://pay.payos.test/x"
    providers.payos.create_payment_request.assert_awaited_once()
    assert db.add.call_args.args[0].plan_id == "payos_pro_monthly"


@pytest.mark.parametrize("beta", [True, False])
async def test_tiers_expose_beta_flag(client, beta: bool) -> None:
    app.dependency_overrides[get_current_user_optional] = lambda: None
    try:
        with patch.object(billing.settings, "beta_mode", beta):
            resp = await client.get("/billing/tiers?market=us")
    finally:
        app.dependency_overrides.pop(get_current_user_optional, None)
    assert resp.status_code == 200
    data = resp.json()
    assert data["beta"] is beta
    assert [t["id"] for t in data["tiers"]] == ["free", "pro", "max", "coaching"]
    pro = next(t for t in data["tiers"] if t["id"] == "pro")
    assert pro["prices"]["monthly"]["plan_id"] == "pro_monthly"


def test_beta_mode_defaults_off() -> None:
    assert type(billing.settings).model_fields["beta_mode"].default is False
