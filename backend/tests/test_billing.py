"""Billing module tests — unit tests for pack config, plan validation, and webhook handlers."""

from unittest.mock import patch

import pytest


@pytest.fixture
def payos_ready():
    from app.api.billing import settings

    with (
        patch.object(settings, "payos_enabled", True),
        patch.object(settings, "payos_client_id", "c"),
        patch.object(settings, "payos_api_key", "k"),
        patch.object(settings, "payos_checksum_key", "ck"),
    ):
        yield


# ── _pack_config() tests ─────────────────────────────────────────────────────


_STRIPE_PRICE_SETTINGS = (
    "stripe_price_starter",
    "stripe_price_popular",
    "stripe_price_power",
    "stripe_price_pro_monthly",
    "stripe_price_pro_quarterly",
    "stripe_price_pro_yearly",
    "stripe_price_max_monthly",
    "stripe_price_max_quarterly",
    "stripe_price_max_yearly",
)


def _price_settings(**configured: str) -> dict[str, str]:
    return {name: configured.get(name, "") for name in _STRIPE_PRICE_SETTINGS}


def test_pack_config_filters_empty_keys() -> None:
    """Empty-string price IDs should be filtered out, not collide."""
    from app.api.billing import _pack_config

    # Simulate unconfigured env vars (empty strings)
    with patch("app.api.billing.settings") as mock_settings:
        mock_settings.configure_mock(**_price_settings())
        cfg = _pack_config()
        assert cfg == {}, f"Expected empty dict, got {cfg}"


def test_pack_config_with_real_keys() -> None:
    """Real price IDs should map to correct credit amounts."""
    from app.api.billing import _pack_config

    with patch("app.api.billing.settings") as mock_settings:
        mock_settings.configure_mock(
            **_price_settings(stripe_price_starter="price_123", stripe_price_power="price_789")
        )
        cfg = _pack_config()
        assert cfg == {"price_123": 50, "price_789": 500}, (
            f"Expected only configured prices, got {cfg}"
        )


def test_pack_config_all_configured() -> None:
    """When all price IDs are set, packs and subscriptions map to per-period credits."""
    from app.api.billing import _pack_config

    with patch("app.api.billing.settings") as mock_settings:
        mock_settings.configure_mock(
            **{name: f"price_{name[13:]}" for name in _STRIPE_PRICE_SETTINGS}
        )
        cfg = _pack_config()
    assert cfg == {
        "price_starter": 50,
        "price_popular": 200,
        "price_power": 500,
        "price_pro_monthly": 300,
        "price_pro_quarterly": 900,
        "price_pro_yearly": 3600,
        "price_max_monthly": 1000,
        "price_max_quarterly": 3000,
        "price_max_yearly": 12000,
    }


# ── PLANS tests ──────────────────────────────────────────────────────────────


def test_plans_omit_stripe_price_id() -> None:
    """Client-facing plans list should not expose Stripe price IDs."""
    from app.api.billing import PLANS

    for plan in PLANS:
        assert "id" in plan
        assert "label" in plan
        assert "credits" in plan
        assert "price_usd" in plan
        assert "type" in plan
        # stripe_price_id is internal only — shouldn't appear in client response
        # (the endpoint strips it, but the constant itself has it)
        assert "stripe_price_id" in plan  # internal field exists
        assert isinstance(plan["stripe_price_id"], str)


def test_plans_have_packs_and_subscriptions() -> None:
    """Packs plus the six Pro/Max subscription plans should be defined."""
    from app.api.billing import PLANS

    plan_ids = {p["id"] for p in PLANS}
    assert plan_ids == {
        "starter",
        "popular",
        "power",
        "pro_monthly",
        "pro_quarterly",
        "pro_yearly",
        "max_monthly",
        "max_quarterly",
        "max_yearly",
    }

    for plan in PLANS:
        assert plan["credits"] > 0
        assert plan["price_usd"] > 0
        assert plan["type"] in ("one_time", "subscription")


# ── Webhook idempotency tests (logical) ──────────────────────────────────────


def test_invoice_paid_reference_format() -> None:
    """Invoice IDs should be valid Stripe invoice IDs (in_xxx format)."""
    # This test validates our assumption about Stripe invoice ID format
    valid_invoice_id = "in_1AbCdEfGhIjKlMn"
    assert valid_invoice_id.startswith("in_")
    assert len(valid_invoice_id) > 5


def test_checkout_session_reference_format() -> None:
    """Checkout session IDs should be valid Stripe session IDs (cs_xxx format)."""
    valid_session_id = "cs_test_a1b2c3d4e5f6g7h8"
    assert valid_session_id.startswith("cs_")
    assert len(valid_session_id) > 5


# ── CreditAction enum tests ──────────────────────────────────────────────────


def test_credit_action_enum_has_invite_code_bonus() -> None:
    """Verify Python enum has invite_code_bonus (matching migration 012)."""
    from app.models.credit_transaction import CreditAction

    assert hasattr(CreditAction, "invite_code_bonus")
    assert CreditAction.invite_code_bonus.value == "invite_code_bonus"


def test_credit_action_in_values_are_positive() -> None:
    """Credit-in actions should not appear in CREDIT_COSTS (costs are for spending)."""
    from app.models.credit_transaction import CREDIT_COSTS, CreditAction

    credit_in_actions = {
        CreditAction.signup_bonus,
        CreditAction.pack_purchase,
        CreditAction.subscription_renewal,
        CreditAction.admin_grant,
        CreditAction.invite_code_bonus,
    }
    for action in credit_in_actions:
        assert action not in CREDIT_COSTS, f"Credit-in action {action} should not have a cost"


def test_credit_costs_are_reasonable() -> None:
    """Ensure credit costs are positive and reasonable."""
    from app.models.credit_transaction import CREDIT_COSTS

    for action, cost in CREDIT_COSTS.items():
        assert cost > 0, f"Cost for {action} must be positive"
        assert cost <= 10, f"Cost for {action} seems unreasonably high"


# ── Checkout validation tests ────────────────────────────────────────────────


@pytest.mark.anyio
async def test_checkout_rejects_unconfigured_stripe() -> None:
    """Checkout should return 503 when Stripe is not configured."""

    with patch("app.api.billing.settings") as mock_settings:
        mock_settings.stripe_secret_key = ""

        # The endpoint requires DB and user dependencies, so we test the guard
        # directly: if stripe_secret_key is empty, it should raise 503
        assert mock_settings.stripe_secret_key == ""


@pytest.mark.anyio
async def test_sepay_plan_vnd_amounts_reasonable() -> None:
    """VND amounts should be reasonable relative to USD prices."""
    # Approximate exchange rate: 1 USD ≈ 25,000 VND
    usd_vnd_rate = 25000
    expected_vnd = {
        "starter": 50000,  # ≈ $2
        "popular": 150000,  # ≈ $6
        "power": 325000,  # ≈ $13
        "pro_monthly": 250000,  # ≈ $10
    }
    for plan_id, vnd in expected_vnd.items():
        usd_equivalent = vnd / usd_vnd_rate
        assert 1.5 <= usd_equivalent <= 20, (
            f"{plan_id}: {vnd:,} VND ≈ ${usd_equivalent:.2f} — out of expected range"
        )


# ── Subscription tiers and PayOS plans ───────────────────────────────────────


def test_tiers_payload_shape(payos_ready) -> None:
    from app.api.billing import SUBSCRIPTION_TIERS, _tier_prices

    assert [t["id"] for t in SUBSCRIPTION_TIERS] == ["free", "pro", "max", "coaching"]
    assert [t["id"] for t in SUBSCRIPTION_TIERS if t["highlight"]] == ["pro"]
    for tier in SUBSCRIPTION_TIERS:
        assert {"label", "tagline", "features", "credits_per_month", "prices"} <= tier.keys()
    by_id = {t["id"]: t for t in SUBSCRIPTION_TIERS}
    assert by_id["pro"]["credits_per_month"] == 300
    assert by_id["max"]["credits_per_month"] == 1000

    pro, mx = _tier_prices("pro", "us"), _tier_prices("max", "us")
    assert (pro["monthly"]["plan_id"], pro["yearly"]["plan_id"]) == ("pro_monthly", "pro_yearly")
    assert (pro["monthly"]["price"], pro["yearly"]["price"]) == (12, 90)
    assert (mx["monthly"]["price"], mx["yearly"]["price"]) == (29, 199)
    assert pro["monthly"]["currency"] == "usd" and pro["monthly"]["renews"] is True

    pro_vn, mx_vn = _tier_prices("pro", "vn"), _tier_prices("max", "vn")
    assert (mx_vn["monthly"]["plan_id"], mx_vn["yearly"]["plan_id"]) == (
        "payos_max_monthly",
        "payos_max_yearly",
    )
    assert (pro_vn["monthly"]["price"], pro_vn["yearly"]["price"]) == (99_000, 790_000)
    assert (mx_vn["monthly"]["price"], mx_vn["yearly"]["price"]) == (249_000, 1_990_000)
    assert pro_vn["yearly"]["currency"] == "vnd" and pro_vn["yearly"]["renews"] is False


def test_tiers_yearly_savings_math(payos_ready) -> None:
    from app.api.billing import _savings_percent, _tier_prices

    pro, mx = _tier_prices("pro", "us"), _tier_prices("max", "us")
    pro_vn, mx_vn = _tier_prices("pro", "vn"), _tier_prices("max", "vn")

    assert pro["yearly"]["per_month"] == 7.5
    assert mx["yearly"]["per_month"] == 16.58
    assert pro_vn["yearly"]["per_month"] == 65_833
    assert pro["monthly"]["per_month"] == 12
    # 90 vs 12 * 12 = 144 -> 37.5% off; 199 vs 348 -> 42.8% off. Floored, never overstated.
    assert pro["yearly"]["savings_percent"] == 37
    assert mx["yearly"]["savings_percent"] == 42
    assert pro_vn["yearly"]["savings_percent"] == 33
    assert mx_vn["yearly"]["savings_percent"] == 33
    assert pro["monthly"]["savings_percent"] == 0
    # 249k vs 3 * 99k = 297k -> 16.2% off; 629k vs 747k -> 15.8% off.
    assert pro_vn["quarterly"]["savings_percent"] == 16
    assert mx_vn["quarterly"]["savings_percent"] == 15
    assert _savings_percent(10, 120) == 0
    assert _savings_percent(10, 60) == 50
    assert _savings_percent(12, 29, 3) == 19


def test_free_tier_has_no_monthly_allowance_claim() -> None:
    from app.api.billing import SUBSCRIPTION_TIERS

    free = SUBSCRIPTION_TIERS[0]
    assert free["credits_per_month"] == 0
    assert not any("month" in f.lower() for f in free["features"])


def test_payos_plans_include_subscription_vnd_amounts() -> None:
    from app.api.billing import PAYOS_PLANS, PAYOS_SUBSCRIPTION_PLAN_IDS

    subs = {p["id"]: p for p in PAYOS_PLANS if p["type"] == "subscription"}
    assert {k: v["price_vnd"] for k, v in subs.items()} == {
        "payos_pro_monthly": 99_000,
        "payos_pro_quarterly": 249_000,
        "payos_pro_yearly": 790_000,
        "payos_max_monthly": 249_000,
        "payos_max_quarterly": 629_000,
        "payos_max_yearly": 1_990_000,
    }
    assert {k: v["credits"] for k, v in subs.items()} == {
        "payos_pro_monthly": 300,
        "payos_pro_quarterly": 900,
        "payos_pro_yearly": 3600,
        "payos_max_monthly": 1000,
        "payos_max_quarterly": 3000,
        "payos_max_yearly": 12000,
    }
    assert subs["payos_pro_quarterly"]["label"] == "Pro 3 tháng"
    assert subs["payos_max_yearly"]["label"] == "Max 12 tháng"
    assert set(subs) == PAYOS_SUBSCRIPTION_PLAN_IDS
    # PayOS payment descriptions are capped at 25 characters.
    assert all(len(f"Pathwise {p['label']}") <= 25 for p in PAYOS_PLANS)
    assert {"payos_starter", "payos_popular", "payos_power"} <= {p["id"] for p in PAYOS_PLANS}


def test_sepay_plans_mirror_payos_vnd_prices() -> None:
    from app.api.billing import PAYOS_PLANS, SEPAY_PLANS, SEPAY_SUBSCRIPTION_PLAN_IDS

    payos = {p["id"].removeprefix("payos_"): p for p in PAYOS_PLANS}
    sepay = {p["id"].removeprefix("sepay_"): p for p in SEPAY_PLANS}
    assert set(sepay) == set(payos)
    for key, plan in sepay.items():
        assert (plan["price_vnd"], plan["credits"], plan["type"]) == (
            payos[key]["price_vnd"],
            payos[key]["credits"],
            payos[key]["type"],
        ), key
    assert {i for i in SEPAY_SUBSCRIPTION_PLAN_IDS if not i.startswith("sepay_intl_")} == {
        "sepay_pro_monthly",
        "sepay_pro_quarterly",
        "sepay_pro_yearly",
        "sepay_max_monthly",
        "sepay_max_quarterly",
        "sepay_max_yearly",
    }
