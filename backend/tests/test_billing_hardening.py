"""Redirect URL validation and Stripe refund/dispute webhook handling (DB-free)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import stripe
from fastapi import HTTPException

from app.api import billing
from app.database import get_db
from app.main import app
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import User, UserTier

SITE = "https://app.hireready.test"


@pytest.fixture
def site_settings() -> Iterator[None]:
    with (
        patch.object(billing.settings, "public_site_url", SITE),
        patch.object(billing.settings, "allowed_origins", ["http://localhost:3000"]),
        patch.object(billing.settings, "payments_provider", "stripe"),
    ):
        yield


# ── Redirect URL validation ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        f"{SITE}/billing?success=true",
        f"{SITE}",
        "http://localhost:3000/billing?canceled=true",
    ],
)
def test_redirect_allows_configured_origins(site_settings: None, url: str) -> None:
    assert billing._validate_redirect_url(url) == url


def test_redirect_resolves_relative_path(site_settings: None) -> None:
    assert billing._validate_redirect_url("/billing?success=true") == (
        f"{SITE}/billing?success=true"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/billing",
        "javascript:alert(1)",
        "//evil.com/billing",
        "/\\evil.com",
        "https://app.hireready.test.evil.com/billing",
        "https://app.hireready.test@evil.com/billing",
        "http://app.hireready.test/billing",
        "https://app.hireready.test:8443/billing",
        "data:text/html,hi",
        "billing",
        " https://app.hireready.test/billing",
        "",
    ],
)
def test_redirect_rejects_foreign_or_tricky_urls(site_settings: None, url: str) -> None:
    with pytest.raises(HTTPException) as exc:
        billing._validate_redirect_url(url)
    assert exc.value.status_code == 400


async def test_checkout_endpoint_rejects_foreign_success_url(
    client, override_user, site_settings: None
) -> None:
    from tests.conftest import make_user

    override_user(make_user())
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    with (
        patch.object(billing.settings, "stripe_secret_key", "sk_test_x"),
        patch.dict(billing.PLANS[0], {"stripe_price_id": "price_starter"}),
        patch("app.api.billing.stripe.checkout.Session.create") as create,
    ):
        resp = await client.post(
            "/billing/checkout",
            json={
                "plan_id": "starter",
                "success_url": "https://evil.com/ok",
                "cancel_url": f"{SITE}/billing",
            },
        )
    assert resp.status_code == 400
    create.assert_not_called()


# ── Stripe webhook: refunds, disputes, idempotency ───────────────────────────


def _result(*, scalar: object = None, scalars: list | None = None) -> MagicMock:
    res = MagicMock()
    res.scalar_one_or_none.return_value = scalar
    res.scalar_one.return_value = scalar
    res.scalars.return_value.all.return_value = scalars or []
    return res


def _fake_db(results: list[MagicMock], user: User | None = None) -> MagicMock:
    db = MagicMock()
    db.execute = AsyncMock(side_effect=results)
    db.get = AsyncMock(return_value=user)
    db.commit = AsyncMock()
    return db


def _user(credits: int) -> User:
    return User(
        id=uuid.uuid4(),
        clerk_id="test_user",
        email="u@test.local",
        tier=UserTier.free,
        credits_remaining=credits,
    )


def _grant(user: User, delta: int, ref: str) -> CreditTransaction:
    return CreditTransaction(
        user_id=user.id, delta=delta, action=CreditAction.pack_purchase, reference_id=ref
    )


def _sessions(*ids: str) -> SimpleNamespace:
    return SimpleNamespace(data=[SimpleNamespace(id=i) for i in ids])


async def _post_event(client, event: dict, db: MagicMock) -> int:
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


def _added(db: MagicMock) -> CreditTransaction:
    db.add.assert_called_once()
    txn = db.add.call_args.args[0]
    assert isinstance(txn, CreditTransaction)
    return txn


async def test_full_refund_claws_back_granted_credits(client) -> None:
    user = _user(credits=250)
    db = _fake_db(
        [
            _result(),  # advisory lock
            _result(scalar=None),  # not yet processed
            _result(scalars=[_grant(user, 200, "cs_1")]),
            _result(scalar=0),  # nothing clawed back yet
            _result(),  # balance update
        ],
        user,
    )
    event = {
        "id": "evt_refund_1",
        "type": "charge.refunded",
        "data": {
            "object": {
                "id": "ch_1",
                "payment_intent": "pi_1",
                "amount": 599,
                "amount_refunded": 599,
                "refunded": True,
            }
        },
    }
    with (
        patch("app.api.billing.stripe.checkout.Session.list", return_value=_sessions("cs_1")),
        patch("app.api.billing.stripe.InvoicePayment.list", return_value=_sessions()),
    ):
        assert await _post_event(client, event, db) == 200

    txn = _added(db)
    assert txn.delta == -200
    assert txn.action == CreditAction.admin_grant
    assert txn.reference_id == "ch_1:evt_refund_1"
    db.commit.assert_awaited()


async def test_partial_refund_is_proportional_and_floors_at_zero_balance(client) -> None:
    user = _user(credits=30)
    db = _fake_db(
        [
            _result(),
            _result(scalar=None),
            _result(scalars=[_grant(user, 200, "cs_1")]),
            _result(scalar=0),
            _result(),
        ],
        user,
    )
    event = {
        "id": "evt_refund_2",
        "type": "charge.refunded",
        "data": {
            "object": {
                "id": "ch_1",
                "payment_intent": "pi_1",
                "amount": 600,
                "amount_refunded": 300,
                "refunded": False,
            }
        },
    }
    with (
        patch("app.api.billing.stripe.checkout.Session.list", return_value=_sessions("cs_1")),
        patch("app.api.billing.stripe.InvoicePayment.list", return_value=_sessions()),
    ):
        assert await _post_event(client, event, db) == 200

    # Half refunded -> 100 owed, but the balance only has 30 left.
    assert _added(db).delta == -30


async def test_dispute_claws_back_remaining_credits(client) -> None:
    user = _user(credits=500)
    db = _fake_db(
        [
            _result(),
            _result(scalar=None),
            _result(scalars=[_grant(user, 300, "in_1")]),
            _result(scalar=-100),  # an earlier partial refund already took 100
            _result(),
        ],
        user,
    )
    event = {
        "id": "evt_dispute_1",
        "type": "charge.dispute.created",
        "data": {"object": {"id": "dp_1", "charge": "ch_9", "payment_intent": "pi_9"}},
    }
    charge = stripe.Charge.construct_from(
        {"id": "ch_9", "payment_intent": "pi_9", "invoice": "in_1", "amount": 999}, None
    )
    with (
        patch("app.api.billing.stripe.Charge.retrieve", return_value=charge) as retrieve,
        patch("app.api.billing.stripe.checkout.Session.list", return_value=_sessions()),
    ):
        assert await _post_event(client, event, db) == 200

    retrieve.assert_called_once_with("ch_9")
    txn = _added(db)
    assert txn.delta == -200
    assert txn.reference_id == "ch_9:evt_dispute_1"


async def test_duplicate_refund_event_is_noop(client) -> None:
    db = _fake_db([_result(), _result(scalar=uuid.uuid4())])
    event = {
        "id": "evt_refund_1",
        "type": "charge.refunded",
        "data": {"object": {"id": "ch_1", "payment_intent": "pi_1", "refunded": True}},
    }
    with patch("app.api.billing.stripe.checkout.Session.list") as session_list:
        assert await _post_event(client, event, db) == 200

    session_list.assert_not_called()
    db.add.assert_not_called()
    db.commit.assert_not_awaited()
    assert db.execute.await_count == 2


async def test_unknown_event_is_ignored(client) -> None:
    db = _fake_db([])
    event = {"id": "evt_x", "type": "payment_method.attached", "data": {"object": {}}}
    assert await _post_event(client, event, db) == 200
    db.execute.assert_not_awaited()
    db.add.assert_not_called()


async def test_subscription_updated_active_pro_upgrades_tier(client) -> None:
    user = _user(credits=10)
    db = _fake_db([_result(scalar=user)])
    event = {
        "id": "evt_sub_1",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "customer": "cus_1",
                "status": "active",
                "items": {"data": [{"price": {"id": "price_pro"}}]},
            }
        },
    }
    with patch.object(billing.settings, "stripe_price_pro_monthly", "price_pro"):
        assert await _post_event(client, event, db) == 200
    assert user.tier == UserTier.pro
    db.commit.assert_awaited()


@pytest.mark.parametrize("reason", ["subscription_create", "subscription_update", None])
async def test_non_renewal_invoice_does_not_grant_credits(client, reason) -> None:
    db = _fake_db([])
    invoice = {
        "id": "in_1",
        "customer": "cus_1",
        "lines": {"data": [{"price": {"id": "price_pro"}}]},
    }
    if reason:
        invoice["billing_reason"] = reason
    event = {"id": "evt_inv_1", "type": "invoice.paid", "data": {"object": invoice}}
    with patch.object(billing.settings, "stripe_price_pro_monthly", "price_pro"):
        assert await _post_event(client, event, db) == 200
    db.execute.assert_not_awaited()
    db.add.assert_not_called()


async def test_renewal_invoice_grants_plan_credits(client) -> None:
    user = _user(credits=5)
    db = _fake_db([_result(), _result(), _result(scalar=user)])
    event = {
        "id": "evt_inv_2",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_2",
                "customer": "cus_1",
                "billing_reason": "subscription_cycle",
                "lines": {"data": [{"price": {"id": "price_pro"}}]},
            }
        },
    }
    with (
        patch.object(billing.settings, "stripe_price_pro_monthly", "price_pro"),
        patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits,
    ):
        assert await _post_event(client, event, db) == 200
    add_credits.assert_awaited_once()
    assert add_credits.await_args.args[2] == 300
    assert add_credits.await_args.args[3] == CreditAction.subscription_renewal


def test_welcome_credits_cover_onboarding_and_a_full_trial() -> None:
    from app.models.credit_transaction import CREDIT_COSTS
    from app.models.user import SIGNUP_CREDITS
    from app.services.ai_gate import AI_FEATURE_COSTS

    onboarding = AI_FEATURE_COSTS["resume_parse"] + AI_FEATURE_COSTS["profile_extract"]
    one_of_each = sum(CREDIT_COSTS.values()) + sum(AI_FEATURE_COSTS.values())
    mock_interview = 8 * AI_FEATURE_COSTS["mock_interview_grade"]
    assert SIGNUP_CREDITS[UserTier.free] >= onboarding + one_of_each + mock_interview


# ── Pro / Max subscription plans ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("plan_id", "mode"),
    [
        ("pro_monthly", "subscription"),
        ("pro_yearly", "subscription"),
        ("max_monthly", "subscription"),
        ("max_yearly", "subscription"),
        ("starter", "payment"),
        ("popular", "payment"),
        ("power", "payment"),
    ],
)
async def test_checkout_mode_per_plan(
    client, override_user, site_settings: None, plan_id: str, mode: str
) -> None:
    from tests.conftest import make_user

    user = make_user()
    user.stripe_customer_id = "cus_1"
    override_user(user)
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    plan = next(p for p in billing.PLANS if p["id"] == plan_id)
    with (
        patch.object(billing.settings, "stripe_secret_key", "sk_test_x"),
        patch.dict(plan, {"stripe_price_id": f"price_{plan_id}"}),
        patch(
            "app.api.billing.stripe.checkout.Session.create",
            return_value=SimpleNamespace(url="https://checkout.stripe.test/s"),
        ) as create,
    ):
        resp = await client.post(
            "/billing/checkout",
            json={
                "plan_id": plan_id,
                "success_url": f"{SITE}/billing?success=true",
                "cancel_url": f"{SITE}/billing",
            },
        )
    assert resp.status_code == 200
    kwargs = create.call_args.kwargs
    assert kwargs["mode"] == mode
    assert kwargs["line_items"] == [{"price": f"price_{plan_id}", "quantity": 1}]
    assert kwargs["metadata"]["credits"] == str(plan["credits"])


_SUB_PRICES = {
    "stripe_price_pro_monthly": "price_pro_m",
    "stripe_price_pro_yearly": "price_pro_y",
    "stripe_price_max_monthly": "price_max_m",
    "stripe_price_max_yearly": "price_max_y",
}


@pytest.fixture
def sub_prices() -> Iterator[None]:
    with patch.multiple(billing.settings, **_SUB_PRICES):
        yield


@pytest.mark.parametrize(("price_id", "credits"), [("price_pro_y", 3600), ("price_max_m", 1000)])
async def test_renewal_invoice_grants_per_period_credits(
    client, sub_prices: None, price_id: str, credits: int
) -> None:
    user = _user(credits=5)
    db = _fake_db([_result(), _result(), _result(scalar=user)])
    event = {
        "id": "evt_inv_3",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_3",
                "customer": "cus_1",
                "billing_reason": "subscription_cycle",
                "lines": {"data": [{"price": {"id": price_id}}]},
            }
        },
    }
    with patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits:
        assert await _post_event(client, event, db) == 200
    add_credits.assert_awaited_once()
    assert add_credits.await_args.args[2] == credits
    assert add_credits.await_args.args[3] == CreditAction.subscription_renewal


async def test_subscription_updated_active_max_sets_tier_max(client, sub_prices: None) -> None:
    user = _user(credits=10)
    db = _fake_db([_result(scalar=user)])
    event = {
        "id": "evt_sub_2",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "customer": "cus_1",
                "status": "active",
                "items": {"data": [{"price": {"id": "price_max_y"}}]},
            }
        },
    }
    assert await _post_event(client, event, db) == 200
    assert user.tier == UserTier.max
    db.commit.assert_awaited()


@pytest.mark.parametrize(
    ("current", "price_id", "expected"),
    [
        (UserTier.pro, "price_max_m", UserTier.max),
        (UserTier.max, "price_pro_m", UserTier.pro),
        (UserTier.pathwise, "price_max_m", UserTier.pathwise),
        (UserTier.team, "price_pro_y", UserTier.team),
    ],
)
async def test_subscription_updated_switches_paid_tier_only(
    client, sub_prices: None, current: UserTier, price_id: str, expected: UserTier
) -> None:
    user = _user(credits=10)
    user.tier = current
    db = _fake_db([_result(scalar=user)])
    event = {
        "id": "evt_sub_switch",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "customer": "cus_1",
                "status": "active",
                "items": {"data": [{"price": {"id": price_id}}]},
            }
        },
    }
    assert await _post_event(client, event, db) == 200
    assert user.tier == expected


@pytest.mark.parametrize("status", ["canceled", "unpaid", "past_due"])
async def test_subscription_lapse_downgrades_max(client, status: str) -> None:
    user = _user(credits=10)
    user.tier = UserTier.max
    db = _fake_db([_result(scalar=user)])
    event = {
        "id": "evt_sub_lapse",
        "type": "customer.subscription.updated",
        "data": {"object": {"customer": "cus_1", "status": status}},
    }
    assert await _post_event(client, event, db) == 200
    assert user.tier == UserTier.free


async def test_subscription_deleted_downgrades_max(client) -> None:
    user = _user(credits=10)
    user.tier = UserTier.max
    db = _fake_db([_result(scalar=user)])
    event = {
        "id": "evt_sub_del",
        "type": "customer.subscription.deleted",
        "data": {"object": {"customer": "cus_1"}},
    }
    assert await _post_event(client, event, db) == 200
    assert user.tier == UserTier.free


async def test_subscription_updated_unknown_price_keeps_tier(client, sub_prices: None) -> None:
    db = _fake_db([])
    event = {
        "id": "evt_sub_3",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "customer": "cus_1",
                "status": "active",
                "items": {"data": [{"price": {"id": "price_other"}}]},
            }
        },
    }
    assert await _post_event(client, event, db) == 200
    db.execute.assert_not_awaited()


async def test_checkout_completed_max_yearly_grants_and_sets_tier_max(client) -> None:
    user = _user(credits=0)
    db = _fake_db([_result(scalar=user), _result(), _result(scalar=None)])
    event = {
        "id": "evt_cs_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_max",
                "mode": "subscription",
                "metadata": {"user_id": str(user.id), "plan_id": "max_yearly", "credits": "12000"},
            }
        },
    }
    with patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits:
        assert await _post_event(client, event, db) == 200
    assert add_credits.await_args.args[2] == 12000
    assert user.tier == UserTier.max


@pytest.mark.parametrize(
    ("plan_id", "credits", "tier"),
    [("payos_pro_yearly", 3600, UserTier.pro), ("payos_max_yearly", 12000, UserTier.max)],
)
async def test_payos_subscription_payment_sets_plan_tier(
    client, plan_id: str, credits: int, tier: UserTier
) -> None:
    user = _user(credits=0)
    txn = SimpleNamespace(user_id=user.id, amount_vnd=790_000, credits=credits, plan_id=plan_id)
    payos = MagicMock()
    payos.verify_webhook.return_value = True
    payos.parse_webhook_payload.return_value = {
        "order_code": "123",
        "amount_vnd": 790_000,
        "payment_link_id": "pl_1",
        "transaction_date": "2026-10-06",
    }
    payos.check_idempotency = AsyncMock(return_value=False)
    payos.find_pending_transaction = AsyncMock(return_value=txn)
    payos.mark_completed = AsyncMock()
    db = _fake_db([], user)
    app.dependency_overrides[get_db] = lambda: db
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
    assert timedelta(days=365) < remaining <= timedelta(days=366)
    db.commit.assert_awaited()


# ── Time-limited (PayOS) Pro access ──────────────────────────────────────────

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)


def test_payos_access_days_per_plan() -> None:
    assert billing.PAYOS_ACCESS_DAYS == {
        "payos_pro_monthly": 31,
        "payos_pro_quarterly": 92,
        "payos_pro_yearly": 366,
        "payos_max_monthly": 31,
        "payos_max_quarterly": 92,
        "payos_max_yearly": 366,
    }


def test_payos_access_starts_now_for_free_user() -> None:
    user = _user(credits=0)
    billing._extend_payos_access(user, 31, NOW)
    assert user.tier == UserTier.pro
    assert user.tier_expires_at == NOW + timedelta(days=31)


def test_payos_repeat_purchase_extends_from_current_expiry() -> None:
    user = _user(credits=0)
    user.tier = UserTier.pro
    user.tier_expires_at = NOW + timedelta(days=10)
    billing._extend_payos_access(user, 366, NOW)
    assert user.tier_expires_at == NOW + timedelta(days=376)


def test_payos_purchase_after_lapse_starts_now() -> None:
    user = _user(credits=0)
    user.tier = UserTier.pro
    user.tier_expires_at = NOW - timedelta(days=3)
    billing._extend_payos_access(user, 31, NOW)
    assert user.tier_expires_at == NOW + timedelta(days=31)


def test_payos_max_purchase_grants_max() -> None:
    user = _user(credits=0)
    billing._extend_payos_access(user, 31, NOW, UserTier.max)
    assert user.tier == UserTier.max
    assert user.tier_expires_at == NOW + timedelta(days=31)


def test_payos_pro_purchase_on_active_max_keeps_max() -> None:
    user = _user(credits=0)
    user.tier = UserTier.max
    user.tier_expires_at = NOW + timedelta(days=10)
    billing._extend_payos_access(user, 31, NOW, UserTier.pro)
    assert user.tier == UserTier.max
    assert user.tier_expires_at == NOW + timedelta(days=41)


def test_payos_pro_purchase_after_max_lapse_is_pro() -> None:
    user = _user(credits=0)
    user.tier = UserTier.max
    user.tier_expires_at = NOW - timedelta(days=1)
    billing._extend_payos_access(user, 31, NOW, UserTier.pro)
    assert user.tier == UserTier.pro


@pytest.mark.parametrize("tier", [UserTier.pro, UserTier.max, UserTier.pathwise, UserTier.team])
def test_payos_purchase_keeps_open_ended_access(tier: UserTier) -> None:
    user = _user(credits=0)
    user.tier = tier
    billing._extend_payos_access(user, 31, NOW)
    assert user.tier == tier
    assert user.tier_expires_at is None


async def test_stripe_subscription_clears_payos_expiry(client) -> None:
    user = _user(credits=0)
    user.tier = UserTier.pro
    user.tier_expires_at = NOW + timedelta(days=5)
    db = _fake_db([_result(scalar=user), _result(), _result(scalar=None)])
    event = {
        "id": "evt_cs_2",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_pro",
                "mode": "subscription",
                "metadata": {"user_id": str(user.id), "plan_id": "pro_monthly", "credits": "300"},
            }
        },
    }
    with patch("app.api.billing._add_credits", new_callable=AsyncMock):
        assert await _post_event(client, event, db) == 200
    assert user.tier == UserTier.pro
    assert user.tier_expires_at is None


# ── SePay (VietQR bank transfer) ─────────────────────────────────────────────


async def _post_sepay(client, parsed: dict, txn: SimpleNamespace | None, user: User):
    sepay = MagicMock()
    sepay.verify_webhook.return_value = True
    sepay.parse_webhook_payload.return_value = parsed
    sepay.check_idempotency = AsyncMock(return_value=False)
    sepay.find_pending_transaction = AsyncMock(return_value=txn)
    sepay.mark_completed = AsyncMock()
    db = _fake_db([_result()], user)
    order = MagicMock()
    app.dependency_overrides[get_db] = lambda: db
    try:
        with (
            patch.object(billing.settings, "sepay_enabled", True),
            patch.object(billing.settings, "sepay_webhook_secret", "s"),
            patch("app.api.billing.SePayService", return_value=sepay),
            patch("app.api.billing._add_credits", new_callable=AsyncMock) as add_credits,
        ):
            order.attach_mock(sepay.mark_completed, "mark_completed")
            order.attach_mock(add_credits, "add_credits")
            resp = await client.post("/billing/sepay/webhook", json={})
    finally:
        app.dependency_overrides.clear()
    assert resp.json() == {"success": True}
    return sepay, add_credits, order


def _sepay_parsed(content: str, amount: int, code: str | None = None) -> dict:
    return {
        "sepay_txn_id": "92704",
        "amount_vnd": amount,
        "content": content,
        "code": code,
        "reference": "FT1",
        "gateway": "Vietcombank",
        "transaction_date": "2026-10-08 10:00:00",
    }


async def test_sepay_webhook_matches_code_after_bank_uppercases_note(client) -> None:
    user = _user(credits=0)
    txn = SimpleNamespace(user_id=user.id, amount_vnd=50_000, credits=50, plan_id="sepay_starter")
    parsed = _sepay_parsed("MBVCB.123 hr0123456789abcdef chuyen tien", 50_000)
    sepay, add_credits, order = await _post_sepay(client, parsed, txn, user)
    sepay.find_pending_transaction.assert_awaited_once()
    assert sepay.find_pending_transaction.await_args.args[1] == "HR0123456789ABCDEF"
    assert add_credits.await_args.args[2] == 50
    assert [c[0] for c in order.mock_calls] == ["mark_completed", "add_credits"]
    assert user.tier == UserTier.free


async def test_sepay_webhook_prefers_extracted_code(client) -> None:
    user = _user(credits=0)
    txn = SimpleNamespace(user_id=user.id, amount_vnd=50_000, credits=50, plan_id="sepay_starter")
    parsed = _sepay_parsed("noi dung bi cat", 50_000, code="HR0123456789ABCDEF")
    sepay, add_credits, _ = await _post_sepay(client, parsed, txn, user)
    assert sepay.find_pending_transaction.await_args.args[1] == "HR0123456789ABCDEF"
    add_credits.assert_awaited_once()


async def test_sepay_webhook_rejects_any_underpayment(client) -> None:
    user = _user(credits=0)
    txn = SimpleNamespace(user_id=user.id, amount_vnd=50_000, credits=50, plan_id="sepay_starter")
    parsed = _sepay_parsed("HR0123456789ABCDEF", 49_000)
    sepay, add_credits, _ = await _post_sepay(client, parsed, txn, user)
    add_credits.assert_not_awaited()
    sepay.mark_completed.assert_not_awaited()


@pytest.mark.parametrize(
    ("plan_id", "credits", "tier"),
    [
        ("sepay_pro_yearly", 3600, UserTier.pro),
        ("sepay_max_yearly", 12000, UserTier.max),
        ("sepay_intl_pro_yearly", 3600, UserTier.pro),
    ],
)
async def test_sepay_subscription_payment_sets_plan_tier(
    client, plan_id: str, credits: int, tier: UserTier
) -> None:
    user = _user(credits=0)
    txn = SimpleNamespace(user_id=user.id, amount_vnd=790_000, credits=credits, plan_id=plan_id)
    parsed = _sepay_parsed("HR0123456789ABCDEF", 790_000)
    _, add_credits, _ = await _post_sepay(client, parsed, txn, user)
    assert add_credits.await_args.args[2] == credits
    assert user.tier == tier
    remaining = user.tier_expires_at - datetime.now(UTC)
    assert timedelta(days=365) < remaining <= timedelta(days=366)


async def test_sepay_checkout_returns_vietqr_and_uppercase_code(client, override_user) -> None:
    from tests.conftest import make_user

    override_user(make_user())
    db = MagicMock()
    db.commit = AsyncMock()
    app.dependency_overrides[get_db] = lambda: db
    try:
        with (
            patch.object(billing.settings, "sepay_enabled", True),
            patch.object(billing.settings, "sepay_bank_code", "Vietcombank"),
            patch.object(billing.settings, "sepay_account_number", "0123456789"),
            patch.object(billing.settings, "sepay_account_name", "TEST NAME"),
        ):
            resp = await client.post(
                "/billing/sepay/checkout", json={"plan_id": "sepay_pro_monthly"}
            )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    data = resp.json()
    assert billing.SEPAY_CODE_RE.fullmatch(data["payment_code"])
    assert data["amount_vnd"] == 99_000
    assert data["qr_url"] == (
        "https://qr.sepay.vn/img?acc=0123456789&bank=Vietcombank&amount=99000"
        f"&des={data['payment_code']}"
    )
    assert db.add.call_args.args[0].plan_id == "sepay_pro_monthly"


async def test_sepay_checkout_unavailable_without_receiving_account(client, override_user) -> None:
    from tests.conftest import make_user

    override_user(make_user())
    with (
        patch.object(billing.settings, "sepay_enabled", True),
        patch.object(billing.settings, "sepay_account_number", ""),
    ):
        resp = await client.post("/billing/sepay/checkout", json={"plan_id": "sepay_starter"})
    assert resp.status_code == 503
