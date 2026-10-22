"""Pricing market: which offers and currency a visitor is shown.

Display preference only. Headers are client- or proxy-supplied, so the result must never
gate access, prices charged, or anything else security-relevant.
"""

from typing import Literal, cast, get_args

from starlette.requests import Request

from app.models.user import User

Market = Literal["vn", "us", "other"]
MARKETS: tuple[Market, ...] = get_args(Market)

# CF-IPCountry is set by Cloudflare; X-Geo-Country by an Azure Front Door rule from {geo_country}.
COUNTRY_HEADERS = ("cf-ipcountry", "x-geo-country")


def market_from_headers(request: Request) -> Market:
    """Default market for a visitor with no saved choice: Vietnam signals mean vn, else us."""
    for header in COUNTRY_HEADERS:
        if request.headers.get(header, "").strip().upper() == "VN":
            return "vn"
    primary = request.headers.get("accept-language", "").split(",")[0].split(";")[0]
    if primary.strip().lower().split("-")[0] == "vi":
        return "vn"
    return "us"


def resolve_market(request: Request, user: User | None, override: str | None = None) -> Market:
    """An explicit choice (query override, then the saved user choice) wins over headers."""
    for choice in (override, user.market if user else None):
        if choice in MARKETS:
            return cast(Market, choice)
    return market_from_headers(request)


def market_currency(market: Market) -> Literal["vnd", "usd"]:
    return "vnd" if market == "vn" else "usd"
