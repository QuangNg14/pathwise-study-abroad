"""Public client bootstrap config: version gate, feature flags, payments and links.

Native clients fetch this on launch (``GET /v1/app-config``). It holds no secrets and no
per-user data, so it is cacheable by any intermediary.
"""

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.api.billing import _gateway_currency, _market_gateway
from app.config import get_settings
from app.rate_limit import limiter
from app.services.market import MARKETS

router = APIRouter()
settings = get_settings()

API_VERSION = "v1"


class MarketPayments(BaseModel):
    currency: Literal["usd", "vnd"]
    gateway: Literal["stripe", "payos", "sepay", "dodo", "none"]
    checkout_enabled: bool


class StoreBilling(BaseModel):
    in_app_purchases_enabled: bool
    external_checkout_links_allowed: bool


class AppLinks(BaseModel):
    site: str
    privacy: str
    terms: str
    support_email: str


class AppConfig(BaseModel):
    api_version: str
    min_app_version: str
    latest_app_version: str | None
    beta_mode: bool
    payments: dict[str, MarketPayments]
    store_billing: StoreBilling
    links: AppLinks


def _payments() -> dict[str, MarketPayments]:
    payments: dict[str, MarketPayments] = {}
    for market in MARKETS:
        gateway = _market_gateway(market)
        payments[market] = MarketPayments(
            currency=_gateway_currency(gateway),
            gateway=gateway or "none",
            checkout_enabled=not settings.beta_mode and gateway is not None,
        )
    return payments


def build_app_config() -> AppConfig:
    site = settings.public_site_url.rstrip("/")
    return AppConfig(
        api_version=API_VERSION,
        min_app_version=settings.mobile_min_app_version,
        latest_app_version=settings.mobile_latest_app_version or None,
        beta_mode=settings.beta_mode,
        payments=_payments(),
        # Store rules: no in-app purchase is wired yet, and linking out to web checkout from
        # a store build is not allowed, so native clients must hide every purchase entry point.
        store_billing=StoreBilling(
            in_app_purchases_enabled=False,
            external_checkout_links_allowed=False,
        ),
        links=AppLinks(
            site=site,
            privacy=f"{site}/privacy",
            terms=f"{site}/terms",
            support_email=settings.support_email,
        ),
    )


@router.get("/app-config", tags=["app-config"], response_model=AppConfig)
@limiter.limit("120/minute")
async def app_config(request: Request, response: Response) -> AppConfig:
    response.headers["Cache-Control"] = "public, max-age=300"
    return build_app_config()
