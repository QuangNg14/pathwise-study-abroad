"""
Billing API — Stripe-backed credit purchasing and subscription management.

Subscriptions (prices defined once in SUBSCRIPTION_PLANS, VND amounts in settings):
  Pro : 300 credits/month, monthly, quarterly or yearly
  Max : 1,000 credits/month, monthly, quarterly or yearly
  Stripe (USD) bills them as subscriptions; PayOS/SePay (VND) sell each period as a one-time pass.

Checkout routing: Vietnam pays in VND through PayOS, or SePay without PayOS. Other markets pay by
card in USD through Dodo Payments (Merchant of Record) when it is configured; otherwise, with
PAYMENTS_PROVIDER "sepay" (default), they pay SePay in VND at the USD list price converted with
PAYMENTS_USD_VND_RATE. "stripe" keeps Stripe USD card checkout. A buyer can pick the other method
("card" or "bank") explicitly. A market whose gateway is not configured gets gateway "none".

Top-up credit packs (one-time, sold on /billing only):
  Starter  : 50 credits  / $1.99
  Popular  : 200 credits / $5.99
  Power    : 500 credits / $12.99

Credit costs per AI action are defined in app/models/credit_transaction.py.
"""

import json
import logging
import math
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from urllib.parse import urlencode, urljoin, urlsplit

import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user, get_current_user_optional
from app.config import get_settings
from app.database import get_db
from app.models.credit_transaction import CREDIT_COSTS, CreditAction, CreditTransaction
from app.models.payos_transaction import PayOSTransaction
from app.models.sepay_transaction import SePayTransaction
from app.models.user import PAID_TIERS, PRO_TIERS, User, UserTier
from app.services import discord, points
from app.services.ai_gate import AI_FEATURE_COSTS
from app.services.dodo import DodoClient, DodoError
from app.services.dodo import verify_webhook as verify_dodo_webhook
from app.services.market import Market, market_currency, resolve_market
from app.services.payos import PayOSService
from app.services.sepay import SePayService

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter()


# ── Pricing config ─────────────────────────────────────────────────────────────
# Credits are granted per billing period: yearly plans grant 12 months of credits at
# purchase and again at each yearly renewal, so one paid invoice maps to one grant.
SUBSCRIPTION_PLANS: dict[str, dict] = {
    "pro_monthly": {
        "tier_id": "pro",
        "label": "Pro Monthly",
        "interval": "month",
        "credits": 300,
        "price_usd": 12,
    },
    "pro_quarterly": {
        "tier_id": "pro",
        "label": "Pro Quarterly",
        "interval": "quarter",
        "credits": 900,
        "price_usd": 29,
    },
    "pro_yearly": {
        "tier_id": "pro",
        "label": "Pro Yearly",
        "interval": "year",
        "credits": 3600,
        "price_usd": 90,
    },
    "max_monthly": {
        "tier_id": "max",
        "label": "Max Monthly",
        "interval": "month",
        "credits": 1000,
        "price_usd": 29,
    },
    "max_quarterly": {
        "tier_id": "max",
        "label": "Max Quarterly",
        "interval": "quarter",
        "credits": 3000,
        "price_usd": 69,
    },
    "max_yearly": {
        "tier_id": "max",
        "label": "Max Yearly",
        "interval": "year",
        "credits": 12000,
        "price_usd": 199,
    },
}

INTERVAL_MONTHS = {"month": 1, "quarter": 3, "year": 12}

# Buyer-selectable payment method: card (USD via Dodo or Stripe) or bank transfer (VND).
PaymentMethod = Literal["card", "bank"]

# /pricing period keys; each is also the plan_id suffix. VND sells every period as a one-time pass.
TIER_PERIODS = ("monthly", "quarterly", "yearly")


def _subscription_stripe_prices() -> dict[str, str]:
    """Map subscription plan_id to its configured Stripe Price ID ("" if unset)."""
    return {
        "pro_monthly": settings.stripe_price_pro_monthly,
        "pro_quarterly": settings.stripe_price_pro_quarterly,
        "pro_yearly": settings.stripe_price_pro_yearly,
        "max_monthly": settings.stripe_price_max_monthly,
        "max_quarterly": settings.stripe_price_max_quarterly,
        "max_yearly": settings.stripe_price_max_yearly,
    }


def _stripe_plan_offered(plan_id: str) -> bool:
    """Quarterly plans are optional: hidden until their Stripe price is configured."""
    plan = SUBSCRIPTION_PLANS.get(plan_id)
    if not plan or plan["interval"] != "quarter":
        return True
    return bool(_subscription_stripe_prices()[plan_id])


def _plan_tier(plan_id: str) -> UserTier:
    """Tier a subscription plan grants: Max plans set max, Pro plans set pro."""
    return UserTier.max if SUBSCRIPTION_PLANS[plan_id]["tier_id"] == "max" else UserTier.pro


def _subscription_vnd_prices() -> dict[str, int]:
    return {
        "pro_monthly": settings.payos_price_pro_monthly,
        "pro_quarterly": settings.payos_price_pro_quarterly,
        "pro_yearly": settings.payos_price_pro_yearly,
        "max_monthly": settings.payos_price_max_monthly,
        "max_quarterly": settings.payos_price_max_quarterly,
        "max_yearly": settings.payos_price_max_yearly,
    }


def _vnd_pass_label(plan: dict) -> str:
    """VND period plans are one-time passes, so the label names the length, not a cadence."""
    return f"{plan['tier_id'].capitalize()} {INTERVAL_MONTHS[plan['interval']]} tháng"


# Maps Stripe Price ID → credits to grant on successful payment.
# Populated from env vars; empty string means the price is not configured yet.
def _pack_config() -> dict[str, int]:
    prices = {
        settings.stripe_price_starter: 50,
        settings.stripe_price_popular: 200,
        settings.stripe_price_power: 500,
    }
    for plan_id, price_id in _subscription_stripe_prices().items():
        prices[price_id] = SUBSCRIPTION_PLANS[plan_id]["credits"]
    # Filter out empty-string keys (unconfigured prices)
    return {k: v for k, v in prices.items() if k}


PLANS = [
    {
        "id": "starter",
        "label": "Starter",
        "credits": 50,
        "price_usd": 1.99,
        "type": "one_time",
        "stripe_price_id": settings.stripe_price_starter,
    },
    {
        "id": "popular",
        "label": "Popular",
        "credits": 200,
        "price_usd": 5.99,
        "type": "one_time",
        "stripe_price_id": settings.stripe_price_popular,
    },
    {
        "id": "power",
        "label": "Power",
        "credits": 500,
        "price_usd": 12.99,
        "type": "one_time",
        "stripe_price_id": settings.stripe_price_power,
    },
    *(
        {
            "id": plan_id,
            "label": plan["label"],
            "credits": plan["credits"],
            "price_usd": plan["price_usd"],
            "type": "subscription",
            "interval": plan["interval"],
            "stripe_price_id": _subscription_stripe_prices()[plan_id],
        }
        for plan_id, plan in SUBSCRIPTION_PLANS.items()
    ),
]


# ── Schemas ────────────────────────────────────────────────────────────────────


class BalanceResponse(BaseModel):
    credits_remaining: int
    tier: UserTier
    # True when the user has a Dodo customer, so POST /billing/dodo/portal can open its portal.
    card_portal: bool = False


class CheckoutRequest(BaseModel):
    plan_id: str  # a PLANS id (pack or subscription) or a SePay/PayOS plan id
    success_url: str
    cancel_url: str


class CheckoutResponse(BaseModel):
    checkout_url: str


def _url_origin(url: str) -> str | None:
    """Return scheme://host[:port] for an absolute http(s) URL, else None."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    # Userinfo enables https://site.com@evil.com style confusion; never legitimate here.
    if parts.username is not None or parts.password is not None:
        return None
    return f"{parts.scheme}://{parts.hostname}" + (f":{port}" if port else "")


def _validate_redirect_url(url: str) -> str:
    """Allow only redirects back to our own site; relative paths resolve against it."""
    # Browsers normalise backslashes to slashes ("/\\evil.com" -> "//evil.com") and
    # strip embedded whitespace/control chars, so reject them outright.
    if not url or "\\" in url or any(ord(c) <= 0x20 or ord(c) == 0x7F for c in url):
        raise HTTPException(status_code=400, detail="Invalid redirect URL")
    if url.startswith("/") and not url.startswith("//"):
        url = urljoin(settings.public_site_url, url)
    allowed = {_url_origin(o) for o in [settings.public_site_url, *settings.allowed_origins]}
    allowed.discard(None)
    if _url_origin(url) not in allowed:
        raise HTTPException(status_code=400, detail="Invalid redirect URL")
    return url


BETA_CHECKOUT_DISABLED = {
    "error": "beta_checkout_disabled",
    "message": "Payments open at launch. Everything in the beta is free.",
}


def _reject_checkout_in_beta() -> None:
    if settings.beta_mode:
        raise HTTPException(status_code=403, detail=BETA_CHECKOUT_DISABLED)


STRIPE_CHECKOUT_DISABLED = {
    "error": "stripe_checkout_disabled",
    "message": "Card checkout is not available. Pay by bank transfer in VND.",
}


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("/balance", response_model=BalanceResponse)
async def get_balance(
    user: User = Depends(get_current_user),
) -> BalanceResponse:
    return BalanceResponse(
        credits_remaining=user.credits_remaining,
        tier=user.tier,
        card_portal=bool(user.dodo_customer_id) and _dodo_checkout_ready(),
    )


@router.get("/plans")
async def list_plans() -> list[dict]:
    """Return the pricing plan list. Omits stripe_price_id from client response."""
    return [
        {k: v for k, v in plan.items() if k != "stripe_price_id"}
        for plan in PLANS
        if _stripe_plan_offered(str(plan["id"]))
    ]


class MarketRequest(BaseModel):
    market: Market


def _market_info(market: Market, explicit: bool, method: PaymentMethod | None = None) -> dict:
    gateway = _market_gateway(market, method)
    return {
        "market": market,
        "currency": _gateway_currency(gateway),
        "gateway": gateway or "none",
        "explicit": explicit,
        "method": _gateway_method(gateway),
        "methods": _market_methods(market),
    }


@router.get("/market")
async def get_market(
    request: Request,
    market: Market | None = None,
    method: PaymentMethod | None = None,
    user: User | None = Depends(get_current_user_optional),
) -> dict:
    """Pricing market for this visitor: query override, saved choice, then request headers.

    ``method`` picks card (USD) or bank transfer (VND) when the market offers both (``methods``).
    """
    resolved = resolve_market(request, user, market)
    return _market_info(
        resolved, explicit=market is not None or bool(user and user.market), method=method
    )


@router.put("/market")
async def set_market(
    body: MarketRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Save the user's pricing market; it only changes which offers and currency are shown."""
    user.market = body.market
    await db.commit()
    return _market_info(body.market, explicit=True)


# ── Subscription tiers (marketing /pricing ladder) ───────────────────────────
# Distinct from the credit packs above: /billing sells one-time top-up packs, while
# /pricing presents the Free → Pro → Max → Coaching ladder built from SUBSCRIPTION_PLANS.
# USD tiers are Stripe subscriptions; VND tiers are one-time PayOS passes that never renew.


def _savings_percent(monthly: int, total: int, months: int = 12) -> int:
    """Whole-percent discount vs paying monthly for ``months``, floored so it never overstates."""
    return 100 * (months * monthly - total) // (months * monthly)


def _payos_checkout_ready() -> bool:
    return bool(
        settings.payos_enabled
        and settings.payos_client_id
        and settings.payos_api_key
        and settings.payos_checksum_key
    )


Gateway = Literal["stripe", "payos", "sepay", "dodo"]
VND_GATEWAYS = ("payos", "sepay")
CARD_GATEWAYS = ("stripe", "dodo")
DODO_PREFIX = "dodo_"


def _dodo_checkout_ready() -> bool:
    return bool(settings.dodo_api_key and settings.dodo_webhook_secret)


def _dodo_product(plan_id: str) -> str:
    """Dodo product id for a PLANS id ("" when not configured)."""
    return str(settings.dodo_product_ids.get(plan_id, "") or "")


def _method_gateway(market: Market, method: PaymentMethod) -> Gateway | None:
    """Gateway that takes ``method`` in ``market``; None when it is not available there."""
    vn = market_currency(market) == "vnd"
    if method == "card":
        if not vn and settings.payments_provider == "stripe":
            return "stripe"
        return "dodo" if _dodo_checkout_ready() else None
    if vn:
        if _payos_checkout_ready():
            return "payos"
        return "sepay" if _sepay_checkout_ready() else None
    if settings.payments_provider == "sepay" and _sepay_checkout_ready():
        return "sepay"
    return None


def _market_gateway(market: Market, method: PaymentMethod | None = None) -> Gateway | None:
    """Checkout gateway for a market; None when no configured gateway can take the payment.

    Vietnam defaults to bank transfer (PayOS, then SePay); other markets default to card (Dodo,
    or Stripe under PAYMENTS_PROVIDER=stripe) and fall back to SePay. An explicit ``method``
    is tried first and falls back to the other one when it is not available.
    """
    default: PaymentMethod = "bank" if market_currency(market) == "vnd" else "card"
    order: list[PaymentMethod] = [default, "card" if default == "bank" else "bank"]
    if method in order:
        order.remove(method)
        order.insert(0, method)
    for candidate in order:
        gateway = _method_gateway(market, candidate)
        if gateway:
            return gateway
    return "stripe" if settings.payments_provider == "stripe" else None


def _market_methods(market: Market) -> list[PaymentMethod]:
    methods: tuple[PaymentMethod, ...] = ("card", "bank")
    return [m for m in methods if _method_gateway(market, m)]


def _gateway_method(gateway: Gateway | None) -> PaymentMethod | None:
    if gateway in CARD_GATEWAYS:
        return "card"
    return "bank" if gateway in VND_GATEWAYS else None


def _gateway_currency(gateway: Gateway | None) -> Literal["vnd", "usd"]:
    return "vnd" if gateway in VND_GATEWAYS else "usd"


def _usd_to_vnd(usd: float) -> int:
    """USD list price in dong, rounded up to whole thousands so it never undercuts the USD price."""
    return math.ceil(usd * settings.payments_usd_vnd_rate / 1000) * 1000


def _tier_prices(
    tier_id: str, market: Market, method: PaymentMethod | None = None
) -> dict[str, dict]:
    gateway = _market_gateway(market, method)
    vnd = gateway in VND_GATEWAYS
    # Buyers outside Vietnam paying in VND are charged the converted USD price, not the VN price.
    intl = vnd and market_currency(market) != "vnd"
    usd_amounts = {plan_id: plan["price_usd"] for plan_id, plan in SUBSCRIPTION_PLANS.items()}
    amounts: dict[str, int] = (
        {plan_id: _usd_to_vnd(usd) for plan_id, usd in usd_amounts.items()}
        if intl
        else _subscription_vnd_prices()
        if vnd
        else usd_amounts
    )
    prefix = (
        SEPAY_INTL_PREFIX
        if intl
        else f"{gateway}_"
        if vnd
        else DODO_PREFIX
        if gateway == "dodo"
        else ""
    )
    monthly = amounts[f"{tier_id}_monthly"]
    prices: dict[str, dict] = {}
    for period in TIER_PERIODS:
        plan_id = f"{tier_id}_{period}"
        if gateway == "dodo" and not _dodo_product(plan_id):
            continue
        if gateway != "dodo" and not vnd and not _stripe_plan_offered(plan_id):
            continue
        months = INTERVAL_MONTHS[SUBSCRIPTION_PLANS[plan_id]["interval"]]
        price = amounts[plan_id]
        per_month = price / months
        prices[period] = {
            "plan_id": f"{prefix}{plan_id}",
            "gateway": gateway or "none",
            "currency": "vnd" if vnd else "usd",
            "renews": not vnd,
            "months": months,
            "credits": SUBSCRIPTION_PLANS[plan_id]["credits"],
            "price": price,
            "per_month": round(per_month) if vnd else round(per_month, 2),
            "savings_percent": _savings_percent(monthly, price, months),
        }
        if intl:
            prices[period]["approx_usd"] = usd_amounts[plan_id]
    return prices


def _monthly_credits(tier_id: str) -> int:
    return int(SUBSCRIPTION_PLANS[f"{tier_id}_monthly"]["credits"])


SUBSCRIPTION_TIERS: list[dict] = [
    {
        "id": "free",
        "label": "Free",
        "tagline": "Start your search and land first interviews",
        "highlight": False,
        "credits_per_month": 0,
        "prices": None,
        "features": [
            "60 one-time welcome credits to try AI features",
            "Interview question bank",
            "Job board + application tracker",
            "Resume builder + templates",
        ],
    },
    {
        "id": "pro",
        "label": "Pro",
        "tagline": "Everything to run a full, organized job search",
        "highlight": True,
        "credits_per_month": _monthly_credits("pro"),
        "prices": None,
        "features": [
            f"{_monthly_credits('pro'):,} AI credits per month",
            "All company interview guides",
            "AI mock interviews",
            "Everything in Free",
        ],
    },
    {
        "id": "max",
        "label": "Max",
        "tagline": "For an intensive, high-volume interview push",
        "highlight": False,
        "credits_per_month": _monthly_credits("max"),
        "prices": None,
        "features": [
            "Everything in Pro",
            f"{_monthly_credits('max'):,} AI credits per month",
            "Voice mock interviews (coming soon)",
            "Priority support",
        ],
    },
    {
        "id": "coaching",
        "label": "Coaching",
        "tagline": "1:1 coaching with income-share pricing",
        "highlight": False,
        "credits_per_month": 0,
        "prices": None,
        "features": [
            "Everything in Pro",
            "Matched 1:1 with a vetted coach",
            "Personalized resume + LinkedIn deep dives",
            "Mock interviews with real engineers",
            "Referral network access",
            "Pay upfront + income share after you land",
        ],
    },
]


@router.get("/tiers")
async def list_tiers(
    request: Request,
    market: Market | None = None,
    method: PaymentMethod | None = None,
    user: User | None = Depends(get_current_user_optional),
) -> dict:
    """Free / Pro / Max / Coaching ladder priced for one market (see GET /billing/market)."""
    resolved = resolve_market(request, user, market)
    return {
        "beta": settings.beta_mode,
        "tiers": [
            {**tier, "prices": _tier_prices(tier["id"], resolved, method)}
            if tier["id"] in ("pro", "max")
            else tier
            for tier in SUBSCRIPTION_TIERS
        ],
    }


# Display names for every credit-charging AI feature; keys cover CREDIT_COSTS and
# AI_FEATURE_COSTS so the pricing copy cannot drift from what is actually charged.
CREDIT_COST_LABELS: dict[str, tuple[str, str]] = {
    "ats_score": (
        "Resume ATS score",
        "Score a resume against the ATS rubric and a job description",
    ),
    "bullet_rewrite": ("Bullet rewrite", "Two rewritten alternatives for one resume bullet"),
    "section_optimize": ("Section rewrite", "Rewrite every bullet in a resume section"),
    "gap_analysis": ("Job gap analysis", "Compare a resume to a job description"),
    "kb_suggestion": ("Experience suggestions", "Suggested experiences for your target roles"),
    "suggest_content": ("Content suggestions", "AI content ideas for your resume"),
    "resume_parse": ("Resume upload", "Parse an uploaded PDF or DOCX into the editor"),
    "profile_extract": ("Profile import", "Build your profile from a resume"),
    "autofill_jd": ("Job autofill", "Fill job details from a posting URL"),
    "practice_feedback": ("Practice feedback", "AI grading for a practice answer"),
    "mock_interview_ask": ("Mock interview question", "Ask the AI interviewer a question"),
    "mock_interview_grade": ("Mock interview grading", "Grade one mock interview phase"),
    "mock_interview_tailor": (
        "Tailored mock interview",
        "Write interview questions from a job description and your resume",
    ),
    "outreach_generate": ("Outreach message", "Draft a referral or cold outreach message"),
    "project_brainstorm": ("Project ideas", "Brainstorm portfolio projects for a target role"),
    "linkedin_optimize": ("LinkedIn optimizer", "Rewrite your LinkedIn headline and About"),
    "negotiation_advice": ("Negotiation coach", "A negotiation plan and scripts for an offer"),
    "advisor_search": (
        "Advisor search",
        "One research advisor search beyond the free daily searches",
    ),
    "lab_summary": ("Lab summary", "A plain-language summary of a lab's recent papers"),
    "citation_check": (
        "Citation check",
        "Checking up to 25 references beyond the free weekly check",
    ),
    "outreach_check": (
        "Outreach email check",
        "Checking a professor outreach draft beyond the free weekly checks",
    ),
    "sop_coach": (
        "Essay coach",
        "Comments and questions on an SOP or essay draft, never rewritten text",
    ),
    "recommender_brief": (
        "Recommender brief",
        "A brief that helps a recommender write your letter",
    ),
    "rubric_grade": ("Lab grading", "Rubric-based grading of one AI@Work lab submission"),
}


@router.get("/costs")
async def list_credit_costs() -> list[dict]:
    """Credit cost of every AI feature, cheapest first, for the pricing and billing pages."""
    costs = {action.value: cost for action, cost in CREDIT_COSTS.items()}
    costs.update(AI_FEATURE_COSTS)
    rows = []
    for feature, credits in costs.items():
        label, description = CREDIT_COST_LABELS.get(
            feature, (feature.replace("_", " ").capitalize(), "")
        )
        rows.append(
            {"feature": feature, "label": label, "description": description, "credits": credits}
        )
    return sorted(rows, key=lambda r: (r["credits"], r["label"]))


@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout(
    body: CheckoutRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CheckoutResponse:
    _reject_checkout_in_beta()
    if settings.payments_provider != "stripe":
        raise HTTPException(status_code=503, detail=STRIPE_CHECKOUT_DISABLED)
    if not settings.stripe_secret_key:
        raise HTTPException(status_code=503, detail="Billing not configured")

    plan = next((p for p in PLANS if p["id"] == body.plan_id), None)
    if not plan:
        raise HTTPException(status_code=400, detail="Invalid plan_id")
    if not plan["stripe_price_id"]:
        raise HTTPException(status_code=503, detail="Plan not yet configured in Stripe")

    success_url = _validate_redirect_url(body.success_url)
    cancel_url = _validate_redirect_url(body.cancel_url)

    stripe.api_key = settings.stripe_secret_key

    # Ensure Stripe customer exists
    customer_id = user.stripe_customer_id
    if not customer_id:
        customer = stripe.Customer.create(
            email=user.email,
            metadata={"user_id": str(user.id)},
        )
        customer_id = customer.id
        await db.execute(
            update(User).where(User.id == user.id).values(stripe_customer_id=customer_id)
        )
        await db.flush()

    from typing import Literal

    stripe_mode: Literal["payment", "subscription"] = (
        "subscription" if plan["type"] == "subscription" else "payment"
    )
    session = stripe.checkout.Session.create(
        customer=customer_id,
        mode=stripe_mode,
        line_items=[{"price": str(plan["stripe_price_id"]), "quantity": 1}],
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={
            "user_id": str(user.id),
            "plan_id": str(plan["id"]),
            "credits": str(plan["credits"]),
        },
    )
    return CheckoutResponse(checkout_url=session.url or "")


@router.post("/webhook", status_code=200)
async def stripe_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    stripe_signature: str = Header(None, alias="stripe-signature"),
) -> dict:
    """
    Handle Stripe webhook events to top up credits.

    Events handled:
      checkout.session.completed  — one-time packs and first subscription payment
      invoice.paid                — subscription renewals (billing_reason=subscription_cycle)
      customer.subscription.deleted — downgrade tier on cancellation
      customer.subscription.updated — downgrade on past_due/canceled/unpaid, upgrade on Pro/Max
      charge.refunded             — claw back credits granted by the refunded purchase
      charge.dispute.created      — claw back credits and flag the purchase for review
    """
    if not settings.stripe_webhook_secret:
        raise HTTPException(status_code=503, detail="Webhook not configured")

    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(
            payload, stripe_signature, settings.stripe_webhook_secret
        ).to_dict()
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        await _grant_credits_from_session(session, db)

    elif event["type"] == "invoice.paid":
        # Subscription renewal: resolve price ID → credits
        invoice = event["data"]["object"]
        customer_id = invoice.get("customer")
        if not customer_id:
            return {"received": True}

        # The first invoice (subscription_create) is already credited by
        # checkout.session.completed; proration invoices (subscription_update)
        # must not re-grant a full period. Only renewals grant credits here.
        if invoice.get("billing_reason") != "subscription_cycle":
            logger.info(
                "Invoice %s billing_reason=%s does not grant credits",
                invoice.get("id"),
                invoice.get("billing_reason"),
            )
            return {"received": True}

        # Idempotency: skip if this invoice was already processed
        await _lock_reference(db, invoice["id"])
        existing_inv = await db.execute(
            select(CreditTransaction).where(
                CreditTransaction.reference_id == invoice["id"],
                CreditTransaction.action == CreditAction.subscription_renewal,
            )
        )
        if existing_inv.scalar_one_or_none():
            logger.info("Invoice %s already processed, skipping", invoice["id"])
            return {"received": True}

        # Find credits from the subscription's price
        pack_cfg = _pack_config()
        credits_to_grant = 0
        for line in invoice.get("lines", {}).get("data", []):
            price_id = line.get("price", {}).get("id", "")
            credits_to_grant += pack_cfg.get(price_id, 0)

        if credits_to_grant > 0:
            result = await db.execute(select(User).where(User.stripe_customer_id == customer_id))
            db_user = result.scalar_one_or_none()
            if db_user:
                await _add_credits(
                    db,
                    db_user,
                    credits_to_grant,
                    CreditAction.subscription_renewal,
                    invoice.get("id"),
                )

    elif event["type"] == "customer.subscription.deleted":
        # Subscription ended — downgrade tier to free
        sub = event["data"]["object"]
        customer_id = sub.get("customer")
        if customer_id:
            result = await db.execute(select(User).where(User.stripe_customer_id == customer_id))
            db_user = result.scalar_one_or_none()
            if db_user and db_user.tier in PAID_TIERS:
                db_user.tier = UserTier.free
                await db.commit()
                discord.schedule_sync(db_user.id)
                logger.info("Downgraded user=%s to tier=free (subscription deleted)", db_user.id)

    elif event["type"] == "customer.subscription.updated":
        # Subscription status changed: downgrade on canceled/unpaid/past_due,
        # upgrade when an active Pro/Max subscription is seen (e.g. plan switch in the portal).
        sub = event["data"]["object"]
        status = sub.get("status", "")
        customer_id = sub.get("customer")
        if customer_id and status in ("canceled", "unpaid", "past_due"):
            result = await db.execute(select(User).where(User.stripe_customer_id == customer_id))
            db_user = result.scalar_one_or_none()
            if db_user and db_user.tier in PAID_TIERS:
                db_user.tier = UserTier.free
                await db.commit()
                discord.schedule_sync(db_user.id)
                logger.info(
                    "Downgraded user=%s to tier=free (subscription status=%s)",
                    db_user.id,
                    status,
                )
        elif customer_id and status in ("active", "trialing"):
            price_ids = {
                (item.get("price") or {}).get("id")
                for item in (sub.get("items") or {}).get("data", [])
            }
            plan_tiers = {
                _plan_tier(plan_id)
                for plan_id, price in _subscription_stripe_prices().items()
                if price and price in price_ids
            }
            if plan_tiers:
                tier = UserTier.max if UserTier.max in plan_tiers else UserTier.pro
                result = await db.execute(
                    select(User).where(User.stripe_customer_id == customer_id)
                )
                db_user = result.scalar_one_or_none()
                if db_user and _needs_stripe_tier(db_user, tier):
                    db_user.tier = tier
                    db_user.tier_expires_at = None
                    await db.commit()
                    discord.schedule_sync(db_user.id)
                    logger.info(
                        "Set user=%s to tier=%s (subscription active)", db_user.id, tier.value
                    )
            else:
                logger.info(
                    "subscription.updated for customer=%s has no known subscription price: %s",
                    customer_id,
                    price_ids,
                )

    elif event["type"] in ("charge.refunded", "charge.dispute.created"):
        await _clawback_for_event(event, db)

    return {"received": True}


# ── SePay (Vietnamese bank transfer) ───────────────────────────────────────

# SePay plan mapping (VND amounts)
SEPAY_PLANS = [
    {
        "id": "sepay_starter",
        "label": "Khởi đầu (Starter)",
        "credits": 50,
        "price_vnd": settings.sepay_price_starter,
        "price_usd": 1.99,
        "type": "one_time",
    },
    {
        "id": "sepay_popular",
        "label": "Phổ biến (Popular)",
        "credits": 200,
        "price_vnd": settings.sepay_price_popular,
        "price_usd": 5.99,
        "type": "one_time",
    },
    {
        "id": "sepay_power",
        "label": "Cao cấp (Power)",
        "credits": 500,
        "price_vnd": settings.sepay_price_power,
        "price_usd": 12.99,
        "type": "one_time",
    },
    # Bank transfers cannot recur: a subscription plan buys one period of Pro/Max access,
    # granted the same way as the PayOS period plans.
    *(
        {
            "id": f"sepay_{plan_id}",
            "label": _vnd_pass_label(plan),
            "credits": plan["credits"],
            "price_vnd": _subscription_vnd_prices()[plan_id],
            "price_usd": plan["price_usd"],
            "type": "subscription",
            "interval": plan["interval"],
        }
        for plan_id, plan in SUBSCRIPTION_PLANS.items()
    ),
]

SEPAY_INTL_PREFIX = "sepay_intl_"

# Buyers outside Vietnam: the USD list price converted to VND, labelled in English.
SEPAY_INTL_PLANS = [
    *(
        {
            "id": f"{SEPAY_INTL_PREFIX}{pack['id']}",
            "label": pack["label"],
            "credits": pack["credits"],
            "price_vnd": _usd_to_vnd(pack["price_usd"]),
            "price_usd": pack["price_usd"],
            "type": "one_time",
        }
        for pack in PLANS
        if pack["type"] == "one_time"
    ),
    *(
        {
            "id": f"{SEPAY_INTL_PREFIX}{plan_id}",
            "label": (
                f"{plan['tier_id'].capitalize()} {INTERVAL_MONTHS[plan['interval']]}-month pass"
            ),
            "credits": plan["credits"],
            "price_vnd": _usd_to_vnd(plan["price_usd"]),
            "price_usd": plan["price_usd"],
            "type": "subscription",
            "interval": plan["interval"],
        }
        for plan_id, plan in SUBSCRIPTION_PLANS.items()
    ),
]

# SePay subscription plan id -> the SUBSCRIPTION_PLANS id whose access it grants.
SEPAY_SUBSCRIPTION_BASE = {
    f"{prefix}{plan_id}": plan_id
    for plan_id in SUBSCRIPTION_PLANS
    for prefix in ("sepay_", SEPAY_INTL_PREFIX)
}
SEPAY_SUBSCRIPTION_PLAN_IDS = set(SEPAY_SUBSCRIPTION_BASE)

SEPAY_QR_URL = "https://qr.sepay.vn/img"

# Banks upper-case transfer notes, so codes are generated upper-case and matched that way.
SEPAY_CODE_RE = re.compile(r"HR[A-F0-9]{16}")


def _sepay_checkout_ready() -> bool:
    return bool(
        settings.sepay_enabled and settings.sepay_bank_code and settings.sepay_account_number
    )


@router.get("/sepay/plans")
async def list_sepay_plans(
    request: Request,
    market: Market | None = None,
    user: User | None = Depends(get_current_user_optional),
) -> list[dict]:
    """SePay plans in VND: Vietnamese prices for Vietnam, converted USD prices elsewhere."""
    if not _sepay_checkout_ready():
        raise HTTPException(status_code=503, detail="SePay not configured")
    if market_currency(resolve_market(request, user, market)) == "vnd":
        return SEPAY_PLANS
    return SEPAY_INTL_PLANS


class SePayCheckoutRequest(BaseModel):
    plan_id: str


@router.post("/sepay/checkout")
async def sepay_checkout(
    body: SePayCheckoutRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Generate a SePay payment code for bank transfer.

    The user transfers the exact VND amount to the configured bank account
    with this code as the transfer message/note, usually by scanning the VietQR image.
    """
    _reject_checkout_in_beta()
    if not _sepay_checkout_ready():
        raise HTTPException(status_code=503, detail="SePay not configured")

    plan = next((p for p in [*SEPAY_PLANS, *SEPAY_INTL_PLANS] if p["id"] == body.plan_id), None)
    if not plan:
        raise HTTPException(status_code=400, detail="Invalid plan_id")

    payment_code = f"HR{secrets.token_hex(8).upper()}"

    # Create pending transaction
    txn = SePayTransaction(
        user_id=user.id,
        payment_code=payment_code,
        amount_vnd=plan["price_vnd"],
        credits=plan["credits"],
        plan_id=plan["id"],
        status="pending",
    )
    db.add(txn)
    await db.commit()

    qr_query = urlencode(
        {
            "acc": settings.sepay_account_number,
            "bank": settings.sepay_bank_code,
            "amount": plan["price_vnd"],
            "des": payment_code,
        }
    )
    return {
        "payment_code": payment_code,
        "amount_vnd": plan["price_vnd"],
        "credits": plan["credits"],
        "plan_id": plan["id"],
        "bank_code": settings.sepay_bank_code,
        "account_number": settings.sepay_account_number,
        "account_name": settings.sepay_account_name,
        "qr_url": f"{SEPAY_QR_URL}?{qr_query}",
        "instructions": (
            f"Chuyển khoản {plan['price_vnd']:,} VND với nội dung chuyển khoản: {payment_code}"
        ),
    }


@router.post("/sepay/webhook", status_code=200)
async def sepay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Handle SePay incoming webhook for bank transfer notifications.

    SePay POSTs to this endpoint when a transfer arrives at the configured
    bank account. We match the payment code from the transfer content
    to a pending transaction and grant credits.

    Docs: https://developer.sepay.vn/vi/sepay-webhooks/tich-hop-webhook
    """
    if not settings.sepay_enabled or not settings.sepay_webhook_secret:
        return {"success": False}

    raw_body = await request.body()
    sepay_service = SePayService()
    if not sepay_service.verify_webhook(
        raw_body,
        request.headers.get("X-SePay-Signature", ""),
        request.headers.get("X-SePay-Timestamp", ""),
    ):
        logger.warning("Rejected SePay webhook with missing or invalid signature")
        raise HTTPException(status_code=401, detail="Invalid signature")

    body = await request.json()

    # Parse incoming transaction
    parsed = sepay_service.parse_webhook_payload(body)
    if not parsed:
        # Not an incoming transaction, ignore
        return {"success": True}

    # Serialise retries/replays of the same SePay transaction until this one commits.
    await _lock_reference(db, f"sepay:{parsed['sepay_txn_id']}")

    # Dedup: check if this sepay_txn_id was already processed
    already = await sepay_service.check_idempotency(
        db, parsed["sepay_txn_id"], CreditAction.pack_purchase
    )
    if already:
        logger.info("SePay webhook %s already processed", parsed["sepay_txn_id"])
        return {"success": True}

    # Prefer SePay's extracted code; fall back to scanning the raw transfer note.
    content = parsed["content"]
    match = SEPAY_CODE_RE.search(f"{parsed['code'] or ''} {content}".upper())
    if not match:
        logger.debug("SePay webhook: no matching payment code in: %s", content[:100])
        return {"success": True}  # Not our transfer

    payment_code = match.group(0)

    # Find pending transaction
    txn = await sepay_service.find_pending_transaction(db, payment_code)
    if not txn:
        logger.warning("SePay webhook: no pending txn for code %s", payment_code)
        return {"success": True}

    # Domestic transfers arrive in full, so anything short is an underpayment.
    amount_vnd = parsed["amount_vnd"]
    if amount_vnd < txn.amount_vnd:
        logger.warning(
            "SePay: amount mismatch for %s: expected %d, got %d",
            payment_code,
            txn.amount_vnd,
            amount_vnd,
        )
        return {"success": True}  # Underpayment — don't grant credits

    db_user = await db.get(User, txn.user_id)
    if not db_user:
        logger.error("SePay webhook: user not found for txn user_id=%s", txn.user_id)
        return {"success": True}

    # Completion, access and credits commit together inside _add_credits.
    await sepay_service.mark_completed(db, txn, parsed["sepay_txn_id"], content)
    if txn.plan_id in SEPAY_SUBSCRIPTION_PLAN_IDS:
        base_plan_id = SEPAY_SUBSCRIPTION_BASE[txn.plan_id]
        _extend_payos_access(
            db_user,
            PAYOS_ACCESS_DAYS[f"payos_{base_plan_id}"],
            datetime.now(UTC),
            _plan_tier(base_plan_id),
        )
    await _add_credits(
        db,
        db_user,
        txn.credits,
        CreditAction.pack_purchase,
        parsed["sepay_txn_id"],
    )
    if txn.plan_id in SEPAY_SUBSCRIPTION_PLAN_IDS:
        discord.schedule_sync(db_user.id)

    logger.info(
        "SePay: granted %d credits to user=%s from sepay_txn=%s",
        txn.credits,
        txn.user_id,
        parsed["sepay_txn_id"],
    )
    return {"success": True}


@router.get("/sepay/status/{payment_code}")
async def sepay_payment_status(
    payment_code: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Check status of a SePay payment by payment code."""
    result = await db.execute(
        select(SePayTransaction).where(
            SePayTransaction.payment_code == payment_code,
            SePayTransaction.user_id == user.id,
        )
    )
    txn = result.scalar_one_or_none()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")

    return {
        "status": txn.status,
        "credits": txn.credits if txn.status == "completed" else 0,
        "completed_at": txn.completed_at.isoformat() if txn.completed_at else None,
    }


# ── PayOS (Vietnamese QR / wallet) ────────────────────────────────────────
# Mirrors the SePay flow but returns a PayOS checkout URL + QR code instead of
# a bank transfer code. PayOS aggregates MoMo, ZaloPay, VNPay, and VietQR behind
# one payment link, so it is the smoother VN path for cards and wallets.

PAYOS_PLANS = [
    {
        "id": "payos_starter",
        "label": "Khởi đầu",
        "credits": 50,
        "price_vnd": settings.payos_price_starter,
        "price_usd": 1.99,
        "type": "one_time",
    },
    {
        "id": "payos_popular",
        "label": "Phổ biến",
        "credits": 200,
        "price_vnd": settings.payos_price_popular,
        "price_usd": 5.99,
        "type": "one_time",
    },
    {
        "id": "payos_power",
        "label": "Cao cấp",
        "credits": 500,
        "price_vnd": settings.payos_price_power,
        "price_usd": 12.99,
        "type": "one_time",
    },
    # PayOS has no recurring billing: a subscription plan here buys one period of access
    # (that period's credits plus the plan's tier until tier_expires_at) and does not auto-renew.
    *(
        {
            "id": f"payos_{plan_id}",
            "label": _vnd_pass_label(plan),
            "credits": plan["credits"],
            "price_vnd": _subscription_vnd_prices()[plan_id],
            "price_usd": plan["price_usd"],
            "type": "subscription",
            "interval": plan["interval"],
        }
        for plan_id, plan in SUBSCRIPTION_PLANS.items()
    ),
]

PAYOS_SUBSCRIPTION_PLAN_IDS = {f"payos_{plan_id}" for plan_id in SUBSCRIPTION_PLANS}

# Access length per PayOS purchase; each pass covers at least its longest calendar unit.
PAYOS_ACCESS_DAYS = {
    f"payos_{plan_id}": {"month": 31, "quarter": 92, "year": 366}[plan["interval"]]
    for plan_id, plan in SUBSCRIPTION_PLANS.items()
}


def _needs_stripe_tier(user: User, tier: UserTier) -> bool:
    """True if a Stripe subscription should (re)set ``tier`` with no expiry.

    Pathwise and team keep their open-ended access; a paid tier switches on a plan change.
    """
    if user.tier_expires_at is not None or user.tier not in PRO_TIERS:
        return True
    return user.tier in PAID_TIERS and user.tier != tier


def _extend_payos_access(
    user: User, days: int, now: datetime, tier: UserTier = UserTier.pro
) -> None:
    """Grant or extend time-limited Pro/Max; repeat purchases stack onto the current expiry.

    Users already on open-ended access (Stripe subscription, pathwise, team) keep it untouched.
    Stacking keeps the higher of the current and purchased tier for the whole window.
    """
    if user.tier in PRO_TIERS and user.tier_expires_at is None:
        return
    current = user.tier_expires_at
    active = current is not None and current > now
    start = current if active and current is not None else now
    keep_max = active and user.tier == UserTier.max
    user.tier = UserTier.max if keep_max or tier == UserTier.max else UserTier.pro
    user.tier_expires_at = start + timedelta(days=days)


def _new_order_code() -> str:
    """Generate a unique numeric PayOS order code (< 15 digits, < 2^53).

    Combines a 10-digit unix timestamp with a 5-digit random suffix so two
    checkouts in the same second do not collide.
    """
    return f"{int(datetime.now().timestamp())}{secrets.randbelow(100_000):05d}"


@router.get("/payos/plans")
async def list_payos_plans() -> list[dict]:
    """Return PayOS pricing plans in VND for Vietnamese customers."""
    if not settings.payos_enabled:
        raise HTTPException(status_code=503, detail="PayOS not configured")
    return PAYOS_PLANS


@router.post("/payos/checkout")
async def payos_checkout(
    body: CheckoutRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Create a PayOS payment link for the selected plan.

    Returns the checkout URL and QR code. The user pays via MoMo/ZaloPay/VNPay
    or scans VietQR; PayOS POSTs the result to /billing/payos/webhook.
    """
    _reject_checkout_in_beta()
    if not _payos_checkout_ready():
        raise HTTPException(status_code=503, detail="PayOS not configured")

    plan = next((p for p in PAYOS_PLANS if p["id"] == body.plan_id), None)
    if not plan:
        raise HTTPException(status_code=400, detail="Invalid plan_id")

    success_url = _validate_redirect_url(body.success_url)
    cancel_url = _validate_redirect_url(body.cancel_url)

    order_code = _new_order_code()

    # Persist a pending transaction so the webhook has something to match.
    txn = PayOSTransaction(
        user_id=user.id,
        order_code=order_code,
        amount_vnd=plan["price_vnd"],
        credits=plan["credits"],
        plan_id=plan["id"],
        status="pending",
    )
    db.add(txn)
    await db.commit()

    payos = PayOSService()
    try:
        data = await payos.create_payment_request(
            order_code=order_code,
            amount=cast(int, plan["price_vnd"]),
            # PayOS caps descriptions at 25 chars, so the bank memo uses the short brand.
            description=f"Pathwise {plan['label']}",
            return_url=success_url,
            cancel_url=cancel_url,
        )
    finally:
        await payos.close()

    # Record the payment link id for correlation.
    txn.payos_payment_link_id = str(data.get("paymentLinkId", ""))
    await db.commit()

    return {
        "order_code": order_code,
        "amount_vnd": plan["price_vnd"],
        "credits": plan["credits"],
        "plan_id": plan["id"],
        "checkout_url": data.get("checkoutUrl", ""),
        "qr_code": data.get("qrCode", ""),
        "payment_link_id": data.get("paymentLinkId", ""),
    }


@router.post("/payos/webhook", status_code=200)
async def payos_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Handle PayOS payment confirmation.

    PayOS POSTs a JSON body with a top-level ``signature`` computed over the
    ``data`` object. We verify it, find the matching pending transaction by
    ``orderCode``, and grant credits once.
    """
    if not settings.payos_enabled or not settings.payos_checksum_key:
        return {"code": "99", "desc": "PayOS not configured", "success": False}

    body = await request.json()
    payos = PayOSService()

    if not payos.verify_webhook(body):
        logger.warning("Invalid PayOS webhook signature")
        return {"code": "97", "desc": "Invalid signature", "success": False}

    parsed = payos.parse_webhook_payload(body)
    if not parsed:
        # Not a successful payment, acknowledge without action.
        return {"code": "00", "desc": "success", "success": True}

    order_code = parsed["order_code"]
    if await payos.check_idempotency(db, order_code):
        logger.info("PayOS webhook %s already processed", order_code)
        return {"code": "00", "desc": "success", "success": True}

    txn = await payos.find_pending_transaction(db, order_code)
    if not txn:
        logger.warning("PayOS webhook: no pending txn for order code %s", order_code)
        return {"code": "00", "desc": "success", "success": True}

    # Verify amount matches (allow small tolerance for gateway rounding).
    if parsed["amount_vnd"] < txn.amount_vnd:
        logger.warning(
            "PayOS: amount mismatch for %s: expected %d, got %d",
            order_code,
            txn.amount_vnd,
            parsed["amount_vnd"],
        )
        return {"code": "00", "desc": "success", "success": True}

    db_user = await db.get(User, txn.user_id)
    if not db_user:
        logger.error("PayOS webhook: user not found for txn user_id=%s", txn.user_id)
        return {"code": "00", "desc": "success", "success": True}

    await _add_credits(
        db,
        db_user,
        txn.credits,
        CreditAction.pack_purchase,
        parsed["payment_link_id"] or order_code,
    )

    await payos.mark_completed(db, txn, parsed["payment_link_id"], parsed["transaction_date"])
    if txn.plan_id in PAYOS_SUBSCRIPTION_PLAN_IDS:
        _extend_payos_access(
            db_user,
            PAYOS_ACCESS_DAYS[txn.plan_id],
            datetime.now(UTC),
            _plan_tier(txn.plan_id.removeprefix("payos_")),
        )
    await db.commit()
    if txn.plan_id in PAYOS_SUBSCRIPTION_PLAN_IDS:
        discord.schedule_sync(db_user.id)

    logger.info(
        "PayOS: granted %d credits to user=%s from order=%s",
        txn.credits,
        txn.user_id,
        order_code,
    )
    return {"code": "00", "desc": "success", "success": True}


@router.get("/payos/status/{order_code}")
async def payos_payment_status(
    order_code: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Check status of a PayOS payment by order code."""
    result = await db.execute(
        select(PayOSTransaction).where(
            PayOSTransaction.order_code == order_code,
            PayOSTransaction.user_id == user.id,
        )
    )
    txn = result.scalar_one_or_none()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")

    return {
        "status": txn.status,
        "credits": txn.credits if txn.status == "completed" else 0,
        "completed_at": txn.completed_at.isoformat() if txn.completed_at else None,
    }


# ── Dodo Payments (international cards and wallets, USD) ─────────────────────
# Dodo is the Merchant of Record: it sells in USD worldwide and pays out to the Vietnamese
# business account. Products are created in the Dodo dashboard and mapped by DODO_PRODUCT_IDS
# (PLANS id -> product id). Subscriptions renew in Dodo; every successful charge arrives as
# payment.succeeded and grants that period's credits once, keyed by the Dodo payment id.

DODO_ACTIVE_EVENTS = (
    "subscription.active",
    "subscription.renewed",
    "subscription.unpaused",
    "subscription.plan_changed",
)
DODO_REVOKE_EVENTS = (
    "subscription.on_hold",
    "subscription.paused",
    "subscription.failed",
    "subscription.expired",
)
DODO_CLAWBACK_EVENTS = ("refund.succeeded", "dispute.opened")

DODO_CHECKOUT_DISABLED = {
    "error": "dodo_checkout_disabled",
    "message": "Card checkout is not available. Pay by bank transfer in VND.",
}


def _dodo_plans() -> list[dict]:
    """PLANS with a configured Dodo product, under dodo_ ids (no product ids exposed)."""
    return [
        {
            **{k: v for k, v in plan.items() if k != "stripe_price_id"},
            "id": f"{DODO_PREFIX}{plan['id']}",
        }
        for plan in PLANS
        if _dodo_product(str(plan["id"]))
    ]


def _dodo_plan_for_product(product_id: object) -> str | None:
    if not isinstance(product_id, str) or not product_id:
        return None
    return next((p for p, pid in settings.dodo_product_ids.items() if pid == product_id), None)


def _plan_credits(plan_id: str) -> int:
    plan = next((p for p in PLANS if p["id"] == plan_id), None)
    return int(plan["credits"]) if plan else 0


def _parse_dodo_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@router.get("/dodo/plans")
async def list_dodo_plans() -> list[dict]:
    """Card plans in USD (top-up packs and Pro/Max subscriptions) sold through Dodo."""
    if not _dodo_checkout_ready():
        raise HTTPException(status_code=503, detail=DODO_CHECKOUT_DISABLED)
    return _dodo_plans()


@router.post("/dodo/checkout", response_model=CheckoutResponse)
async def dodo_checkout(
    body: CheckoutRequest,
    user: User = Depends(get_current_user),
) -> CheckoutResponse:
    """Create a Dodo hosted checkout session; credits and access are granted by the webhook."""
    _reject_checkout_in_beta()
    if not _dodo_checkout_ready():
        raise HTTPException(status_code=503, detail=DODO_CHECKOUT_DISABLED)
    base_plan_id = body.plan_id.removeprefix(DODO_PREFIX)
    product_id = _dodo_product(base_plan_id) if body.plan_id.startswith(DODO_PREFIX) else ""
    if not product_id or not _plan_credits(base_plan_id):
        raise HTTPException(status_code=400, detail="Invalid plan_id")

    success_url = _validate_redirect_url(body.success_url)
    cancel_url = _validate_redirect_url(body.cancel_url)

    client = DodoClient()
    try:
        session = await client.create_checkout_session(
            product_id=product_id,
            email=user.email,
            name=None,
            return_url=success_url,
            cancel_url=cancel_url,
            metadata={"user_id": str(user.id), "plan_id": base_plan_id},
            customer_id=user.dodo_customer_id,
        )
    except DodoError:
        logger.exception("Dodo checkout failed for user=%s plan=%s", user.id, base_plan_id)
        raise HTTPException(status_code=502, detail="Card checkout failed. Please try again.")
    finally:
        await client.close()
    checkout_url = session.get("checkout_url")
    if not isinstance(checkout_url, str) or not checkout_url:
        logger.error("Dodo checkout for user=%s returned no checkout_url", user.id)
        raise HTTPException(status_code=502, detail="Card checkout failed. Please try again.")
    return CheckoutResponse(checkout_url=checkout_url)


class PortalResponse(BaseModel):
    url: str


@router.post("/dodo/portal", response_model=PortalResponse)
async def dodo_portal(user: User = Depends(get_current_user)) -> PortalResponse:
    """Dodo customer portal: cancel, update the card, view invoices (link valid 24 hours)."""
    if not _dodo_checkout_ready():
        raise HTTPException(status_code=503, detail=DODO_CHECKOUT_DISABLED)
    if not user.dodo_customer_id:
        raise HTTPException(status_code=404, detail="No card payments on this account")
    client = DodoClient()
    try:
        link = await client.create_portal_session(
            user.dodo_customer_id, urljoin(settings.public_site_url, "/billing")
        )
    except DodoError:
        logger.exception("Dodo portal session failed for user=%s", user.id)
        raise HTTPException(status_code=502, detail="Could not open the billing portal")
    finally:
        await client.close()
    if not link:
        raise HTTPException(status_code=502, detail="Could not open the billing portal")
    return PortalResponse(url=link)


@router.post("/dodo/webhook", status_code=200)
async def dodo_webhook(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    """
    Handle Dodo webhooks (Standard Webhooks signature: webhook-id/-timestamp/-signature).

    Events handled:
      payment.succeeded          — grant credits once per payment (packs, first and renewal charges)
      subscription.active/renewed/unpaused/plan_changed — set Pro/Max with no expiry
      subscription.cancelled     — end access at next_billing_date, or now if cancelled immediately
      subscription.on_hold/paused/failed/expired — downgrade to free
      refund.succeeded, dispute.opened — claw back the payment's credits
    """
    if not settings.dodo_webhook_secret:
        raise HTTPException(status_code=503, detail="Webhook not configured")
    payload = await request.body()
    headers = request.headers
    webhook_id = headers.get("webhook-id", "")
    if not verify_dodo_webhook(
        settings.dodo_webhook_secret,
        payload,
        webhook_id,
        headers.get("webhook-timestamp", ""),
        headers.get("webhook-signature", ""),
    ):
        logger.warning("Rejected Dodo webhook with missing or invalid signature")
        raise HTTPException(status_code=401, detail="Invalid signature")
    try:
        event = json.loads(payload)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    event_type = str(event.get("type") or "") if isinstance(event, dict) else ""
    data = event.get("data") if isinstance(event, dict) else None
    if not isinstance(data, dict):
        return {"received": True}

    if event_type == "payment.succeeded":
        await _dodo_payment_succeeded(data, db)
    elif event_type in DODO_ACTIVE_EVENTS:
        await _dodo_subscription_active(data, db)
    elif event_type == "subscription.cancelled":
        await _dodo_subscription_cancelled(data, db)
    elif event_type in DODO_REVOKE_EVENTS:
        await _dodo_revoke(data, db, event_type)
    elif event_type in DODO_CLAWBACK_EVENTS:
        await _dodo_clawback(event_type, data, webhook_id, db)
    else:
        logger.info("Dodo webhook %s ignored", event_type)
    return {"received": True}


async def _dodo_user(db: AsyncSession, data: dict) -> User | None:
    """User for a Dodo object: our checkout metadata first, then the linked Dodo customer.

    Links the Dodo customer id on first sight so later events and the portal resolve it.
    """
    metadata = data.get("metadata") or {}
    customer = data.get("customer") or {}
    customer_id = customer.get("customer_id") if isinstance(customer, dict) else None
    db_user: User | None = None
    user_id = metadata.get("user_id") if isinstance(metadata, dict) else None
    if isinstance(user_id, str):
        try:
            db_user = await db.get(User, uuid.UUID(user_id))
        except ValueError:
            db_user = None
    if db_user is None and isinstance(customer_id, str) and customer_id:
        result = await db.execute(select(User).where(User.dodo_customer_id == customer_id))
        db_user = result.scalar_one_or_none()
    if db_user is not None and isinstance(customer_id, str) and customer_id:
        if not db_user.dodo_customer_id:
            db_user.dodo_customer_id = customer_id
        elif db_user.dodo_customer_id != customer_id:
            logger.warning(
                "Dodo customer %s differs from user=%s linked customer", customer_id, db_user.id
            )
    if db_user is None:
        logger.warning("Dodo event: no user for metadata=%s customer=%s", metadata, customer_id)
    return db_user


async def _dodo_plan_id(data: dict) -> str | None:
    """PLANS id an event is for: checkout metadata, the product, else the subscription's product."""
    metadata = data.get("metadata") or {}
    plan_id = metadata.get("plan_id") if isinstance(metadata, dict) else None
    if isinstance(plan_id, str) and _plan_credits(plan_id):
        return plan_id
    plan_id = _dodo_plan_for_product(data.get("product_id"))
    if plan_id:
        return plan_id
    for item in data.get("product_cart") or []:
        plan_id = _dodo_plan_for_product((item or {}).get("product_id"))
        if plan_id:
            return plan_id
    subscription_id = data.get("subscription_id")
    if data.get("payment_id") and isinstance(subscription_id, str) and subscription_id:
        client = DodoClient()
        try:
            sub = await client.get_subscription(subscription_id)
        except DodoError:
            logger.exception("Dodo subscription lookup failed for %s", subscription_id)
            # Non-2xx makes Dodo redeliver the webhook later.
            raise HTTPException(status_code=500, detail="Dodo lookup failed")
        finally:
            await client.close()
        return _dodo_plan_for_product(sub.get("product_id"))
    return None


def _set_open_ended_tier(db_user: User, tier: UserTier, reason: str) -> bool:
    if not _needs_stripe_tier(db_user, tier):
        return False
    db_user.tier = tier
    db_user.tier_expires_at = None
    logger.info("Set user=%s to tier=%s (%s)", db_user.id, tier.value, reason)
    return True


async def _dodo_payment_succeeded(data: dict, db: AsyncSession) -> None:
    payment_id = data.get("payment_id")
    if not isinstance(payment_id, str) or not payment_id:
        logger.warning("Dodo payment.succeeded without payment_id")
        return
    plan_id = await _dodo_plan_id(data)
    if not plan_id:
        logger.warning("Dodo payment %s: unknown plan, needs manual review", payment_id)
        return
    db_user = await _dodo_user(db, data)
    if not db_user:
        return

    reference = f"dodo:{payment_id}"
    await _lock_reference(db, reference)
    existing = await db.execute(
        select(CreditTransaction.id).where(CreditTransaction.reference_id == reference)
    )
    if existing.scalar_one_or_none() is not None:
        logger.info("Dodo payment %s already processed, skipping", payment_id)
        return

    is_subscription = plan_id in SUBSCRIPTION_PLANS
    # Off-session renewals have no checkout session; the first charge comes through checkout.
    renewal = bool(data.get("subscription_id")) and not data.get("checkout_session_id")
    tier_changed = is_subscription and _set_open_ended_tier(
        db_user, _plan_tier(plan_id), "Dodo payment"
    )
    # _add_credits commits the tier, the customer link and the grant together.
    await _add_credits(
        db,
        db_user,
        _plan_credits(plan_id),
        CreditAction.subscription_renewal if renewal else CreditAction.pack_purchase,
        reference,
    )
    if tier_changed:
        discord.schedule_sync(db_user.id)
    if is_subscription and not renewal:
        referrer = getattr(db_user, "referred_by_user_id", None)
        if isinstance(referrer, uuid.UUID):
            # Once per invitee: the ledger key is the invitee id.
            await points.award(
                db, referrer, points.Reason.referral_paid, "referral", str(db_user.id)
            )
            await db.commit()


async def _dodo_subscription_active(data: dict, db: AsyncSession) -> None:
    if data.get("status") not in (None, "active"):
        return
    plan_id = await _dodo_plan_id(data)
    if plan_id not in SUBSCRIPTION_PLANS:
        logger.info("Dodo subscription %s has no known plan", data.get("subscription_id"))
        return
    db_user = await _dodo_user(db, data)
    if not db_user:
        return
    changed = _set_open_ended_tier(db_user, _plan_tier(plan_id), "Dodo subscription active")
    ends_at = _parse_dodo_time(data.get("next_billing_date"))
    if data.get("cancel_at_next_billing_date") and ends_at and db_user.tier in PAID_TIERS:
        db_user.tier_expires_at = ends_at
        changed = True
    await db.commit()
    if changed:
        discord.schedule_sync(db_user.id)


async def _dodo_subscription_cancelled(data: dict, db: AsyncSession) -> None:
    """Cancel at period end keeps access until next_billing_date; otherwise access ends now."""
    ends_at = _parse_dodo_time(data.get("next_billing_date"))
    if not data.get("cancel_at_next_billing_date") or not ends_at:
        await _dodo_revoke(data, db, "subscription.cancelled")
        return
    db_user = await _dodo_user(db, data)
    if not db_user:
        return
    if db_user.tier in PAID_TIERS and db_user.tier_expires_at is None:
        db_user.tier_expires_at = ends_at
        logger.info("Dodo subscription cancelled: user=%s access ends %s", db_user.id, ends_at)
    await db.commit()


async def _dodo_revoke(data: dict, db: AsyncSession, event_type: str) -> None:
    """Downgrade open-ended Pro/Max; time-limited passes bought by bank transfer are untouched."""
    db_user = await _dodo_user(db, data)
    if not db_user:
        return
    changed = db_user.tier in PAID_TIERS and db_user.tier_expires_at is None
    if changed:
        db_user.tier = UserTier.free
    await db.commit()
    if changed:
        discord.schedule_sync(db_user.id)
        logger.info("Downgraded user=%s to tier=free (Dodo %s)", db_user.id, event_type)


async def _dodo_clawback(event_type: str, data: dict, webhook_id: str, db: AsyncSession) -> None:
    payment_id = data.get("payment_id")
    if not isinstance(payment_id, str) or not payment_id:
        logger.warning("Dodo %s without payment_id", event_type)
        return
    reference = f"dodo:{payment_id}"
    await _lock_reference(db, reference)
    marker = f"{reference}:{webhook_id}"
    existing = await db.execute(
        select(CreditTransaction.id).where(CreditTransaction.reference_id == marker)
    )
    if existing.scalar_one_or_none() is not None:
        logger.info("Dodo event %s already processed, skipping", webhook_id)
        return
    grants_result = await db.execute(
        select(CreditTransaction).where(
            CreditTransaction.reference_id == reference,
            CreditTransaction.delta > 0,
        )
    )
    grants = list(grants_result.scalars().all())
    if not grants:
        logger.warning(
            "Dodo %s payment=%s: no credit grant found, needs manual review", event_type, payment_id
        )
        return
    granted = sum(g.delta for g in grants)
    target = granted
    if event_type == "refund.succeeded" and data.get("is_partial"):
        client = DodoClient()
        try:
            payment = await client.get_payment(payment_id)
        except DodoError:
            logger.exception("Dodo payment lookup failed for refund of %s", payment_id)
            raise HTTPException(status_code=500, detail="Dodo lookup failed")
        finally:
            await client.close()
        total = int(payment.get("total_amount") or 0)
        refunded = int(data.get("amount") or 0)
        if total > 0:
            target = min(granted, granted * refunded // total)
    await _apply_clawback(
        db,
        grants[0].user_id,
        target,
        reference,
        marker,
        f"Dodo {event_type} payment={payment_id}",
        dispute=event_type == "dispute.opened",
    )


# ── Helpers ────────────────────────────────────────────────────────────────────


async def _grant_credits_from_session(session: dict, db: AsyncSession) -> None:
    metadata = session.get("metadata") or {}
    user_id = metadata.get("user_id")
    credits_str = metadata.get("credits")

    if not user_id or not credits_str:
        logger.warning("checkout.session.completed missing metadata: %s", metadata)
        return

    try:
        credits = int(credits_str)
    except ValueError:
        logger.error("Invalid credits value in metadata: %s", credits_str)
        return

    result = await db.execute(select(User).where(User.id == user_id))
    db_user = result.scalar_one_or_none()
    if not db_user:
        logger.error("User not found for checkout session user_id=%s", user_id)
        return

    # Idempotency: skip if this session was already processed
    await _lock_reference(db, session["id"])
    existing = await db.execute(
        select(CreditTransaction).where(
            CreditTransaction.reference_id == session["id"],
            CreditTransaction.action == CreditAction.pack_purchase,
        )
    )
    if existing.scalar_one_or_none():
        return

    await _add_credits(db, db_user, credits, CreditAction.pack_purchase, session["id"])

    # If this is a subscription purchase, upgrade the user's tier
    if session.get("mode") == "subscription":
        plan_id = metadata.get("plan_id", "")
        if plan_id in SUBSCRIPTION_PLANS:
            tier = _plan_tier(plan_id)
            if _needs_stripe_tier(db_user, tier):
                db_user.tier = tier
                db_user.tier_expires_at = None
                await db.commit()
                discord.schedule_sync(db_user.id)
                logger.info(
                    "Set user=%s to tier=%s (subscription purchase)", db_user.id, tier.value
                )
            referrer = getattr(db_user, "referred_by_user_id", None)
            if isinstance(referrer, uuid.UUID):
                # Once per invitee: the ledger key is the invitee id.
                await points.award(
                    db,
                    referrer,
                    points.Reason.referral_paid,
                    "referral",
                    str(db_user.id),
                )
                await db.commit()


async def _add_credits(
    db: AsyncSession,
    user: User,
    amount: int,
    action: CreditAction,
    reference_id: str | None,
) -> None:
    await db.execute(
        update(User)
        .where(User.id == user.id)
        .values(credits_remaining=User.credits_remaining + amount)
    )
    db.add(
        CreditTransaction(
            user_id=user.id,
            delta=amount,
            action=action,
            reference_id=reference_id,
        )
    )
    await db.commit()
    logger.info("Granted %d credits to user=%s action=%s", amount, user.id, action)


async def _lock_reference(db: AsyncSession, reference: str) -> None:
    """Serialise concurrent webhook deliveries for the same payment reference.

    credit_transactions.reference_id has no unique constraint, so check-then-insert
    alone lets two parallel deliveries both pass the check. A transaction-scoped
    advisory lock (released on commit/rollback, safe behind the transaction pooler)
    makes the second delivery wait and then see the first one's committed row.
    """
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(reference))))


def _purchase_refs_for_charge(charge: dict) -> list[str]:
    """Resolve the CreditTransaction reference_ids (cs_/in_) a Stripe charge paid for."""
    refs: list[str] = []
    invoice = charge.get("invoice")
    # Charge.invoice only exists on webhook API versions before 2025-03-31.
    if isinstance(invoice, str) and invoice:
        refs.append(invoice)
    payment_intent = charge.get("payment_intent")
    if isinstance(payment_intent, str) and payment_intent:
        sessions = stripe.checkout.Session.list(payment_intent=payment_intent, limit=1)
        refs.extend(s.id for s in sessions.data)
        if not invoice:
            payments = stripe.InvoicePayment.list(
                payment={"type": "payment_intent", "payment_intent": payment_intent},
                limit=1,
            )
            refs.extend(p.invoice for p in payments.data if isinstance(p.invoice, str))
    return refs


async def _clawback_for_event(event: dict, db: AsyncSession) -> None:
    """Remove credits granted by a refunded or disputed charge, never below zero.

    Clawback rows use reference_id "<charge_id>:<event_id>" so a redelivered event is a
    no-op, and the per-charge running total caps partial refunds at what was granted.
    """
    obj = event["data"]["object"]
    is_dispute = event["type"] == "charge.dispute.created"
    charge_id = obj.get("charge") if is_dispute else obj.get("id")
    if not isinstance(charge_id, str) or not charge_id:
        logger.warning("%s %s has no charge id", event["type"], event.get("id"))
        return

    await _lock_reference(db, charge_id)
    marker = f"{charge_id}:{event['id']}"
    existing = await db.execute(
        select(CreditTransaction.id).where(CreditTransaction.reference_id == marker)
    )
    if existing.scalar_one_or_none() is not None:
        logger.info("Stripe event %s already processed, skipping", event["id"])
        return

    stripe.api_key = settings.stripe_secret_key
    try:
        charge = stripe.Charge.retrieve(charge_id).to_dict() if is_dispute else obj
        refs = _purchase_refs_for_charge(charge)
    except stripe.StripeError:
        logger.exception("Stripe lookup failed for %s charge=%s", event["type"], charge_id)
        # Non-2xx makes Stripe redeliver the event later.
        raise HTTPException(status_code=500, detail="Stripe lookup failed")

    grants = []
    if refs:
        grants_result = await db.execute(
            select(CreditTransaction).where(
                CreditTransaction.reference_id.in_(refs),
                CreditTransaction.action.in_(
                    [CreditAction.pack_purchase, CreditAction.subscription_renewal]
                ),
                CreditTransaction.delta > 0,
            )
        )
        grants = list(grants_result.scalars().all())
    if not grants:
        logger.warning(
            "%s charge=%s event=%s: no credit grant found for refs=%s, needs manual review",
            event["type"],
            charge_id,
            event["id"],
            refs,
        )
        return

    granted = sum(g.delta for g in grants)
    amount = int(charge.get("amount") or 0)
    amount_refunded = int(charge.get("amount_refunded") or 0)
    if is_dispute or charge.get("refunded") or amount <= 0:
        target = granted
    else:
        target = min(granted, granted * amount_refunded // amount)

    clawed_result = await db.execute(
        select(func.coalesce(func.sum(CreditTransaction.delta), 0)).where(
            CreditTransaction.reference_id.startswith(f"{charge_id}:", autoescape=True)
        )
    )
    already_clawed = -int(clawed_result.scalar_one())
    owed = max(target - already_clawed, 0)

    db_user = await db.get(User, grants[0].user_id)
    if not db_user:
        logger.error("Clawback: user not found for charge=%s", charge_id)
        return
    deduct = min(owed, max(db_user.credits_remaining, 0))
    if deduct:
        await db.execute(
            update(User)
            .where(User.id == db_user.id)
            .values(credits_remaining=func.greatest(User.credits_remaining - deduct, 0))
        )
    # credit_action has no refund/chargeback value; admin_grant with a negative delta is
    # the closest existing adjustment and the marker reference identifies the source.
    db.add(
        CreditTransaction(
            user_id=db_user.id,
            delta=-deduct,
            action=CreditAction.admin_grant,
            reference_id=marker,
        )
    )
    await db.commit()

    log = logger.warning if is_dispute or deduct < owed else logger.info
    log(
        "Clawback %s: user=%s charge=%s event=%s removed=%d owed=%d granted=%d%s",
        event["type"],
        db_user.id,
        charge_id,
        event["id"],
        deduct,
        owed,
        granted,
        " (dispute opened, review account)" if is_dispute else "",
    )


async def _apply_clawback(
    db: AsyncSession,
    user_id: uuid.UUID | None,
    target: int,
    reference: str,
    marker: str,
    label: str,
    dispute: bool = False,
) -> None:
    """Remove up to ``target`` credits for ``reference``, net of earlier clawbacks, never below 0.

    Clawback rows use reference_id "<reference>:<event id>" (``marker``), so the running total
    for the reference caps repeated partial refunds at what was granted.
    """
    clawed_result = await db.execute(
        select(func.coalesce(func.sum(CreditTransaction.delta), 0)).where(
            CreditTransaction.reference_id.startswith(f"{reference}:", autoescape=True)
        )
    )
    owed = max(target + int(clawed_result.scalar_one()), 0)
    db_user = await db.get(User, user_id)
    if not db_user:
        logger.error("Clawback: user not found for %s", label)
        return
    deduct = min(owed, max(db_user.credits_remaining, 0))
    if deduct:
        await db.execute(
            update(User)
            .where(User.id == db_user.id)
            .values(credits_remaining=func.greatest(User.credits_remaining - deduct, 0))
        )
    db.add(
        CreditTransaction(
            user_id=db_user.id,
            delta=-deduct,
            action=CreditAction.admin_grant,
            reference_id=marker,
        )
    )
    await db.commit()
    log = logger.warning if dispute or deduct < owed else logger.info
    log(
        "Clawback %s: user=%s removed=%d owed=%d%s",
        label,
        db_user.id,
        deduct,
        owed,
        " (dispute opened, review account)" if dispute else "",
    )
