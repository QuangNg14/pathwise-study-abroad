"""
Dodo Payments (Merchant of Record) REST client and webhook verification.

API reference: https://docs.dodopayments.com/api-reference/introduction
Webhooks (Standard Webhooks): https://docs.dodopayments.com/developer-resources/webhooks
"""

import base64
import binascii
import hashlib
import hmac
import time
from typing import Any

import httpx

from app.config import get_settings

BASE_URLS = {
    "test_mode": "https://test.dodopayments.com",
    "live_mode": "https://live.dodopayments.com",
}

WEBHOOK_TOLERANCE_SECONDS = 300


class DodoError(Exception):
    """A Dodo API call failed (network error or non-2xx response)."""


def verify_webhook(
    secret: str,
    payload: bytes,
    webhook_id: str,
    timestamp: str,
    signature_header: str,
    now: float | None = None,
) -> bool:
    """Verify a Standard Webhooks signature.

    The signed content is ``{webhook-id}.{webhook-timestamp}.{raw body}``, HMAC-SHA256 keyed by
    the base64-decoded secret (after the ``whsec_`` prefix). ``webhook-signature`` carries one or
    more space-separated ``v1,<base64>`` entries (several during secret rotation).
    """
    if not (secret and webhook_id and timestamp and signature_header):
        return False
    try:
        sent_at = int(timestamp)
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    except (ValueError, binascii.Error):
        return False
    current = time.time() if now is None else now
    if abs(current - sent_at) > WEBHOOK_TOLERANCE_SECONDS:
        return False
    signed = webhook_id.encode() + b"." + timestamp.encode() + b"." + payload
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for entry in signature_header.split():
        version, _, value = entry.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return True
    return False


class DodoClient:
    """Async client for the Dodo endpoints the billing flow uses."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        settings = get_settings()
        self._client = httpx.AsyncClient(
            base_url=BASE_URLS[settings.dodo_environment],
            headers={"Authorization": "Bearer " + settings.dodo_api_key},
            timeout=15.0,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(
        self, method: str, path: str, *, json: Any = None, params: Any = None
    ) -> dict:
        try:
            resp = await self._client.request(method, path, json=json, params=params)
        except httpx.HTTPError as exc:
            raise DodoError(f"{method} {path} failed: {type(exc).__name__}") from exc
        if resp.status_code >= 400:
            raise DodoError(f"{method} {path} returned {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    async def create_checkout_session(
        self,
        *,
        product_id: str,
        email: str,
        name: str | None,
        return_url: str,
        cancel_url: str | None,
        metadata: dict[str, str],
        customer_id: str | None = None,
    ) -> dict:
        """POST /checkouts: returns ``session_id`` and the hosted ``checkout_url``."""
        customer: dict[str, str] = (
            {"customer_id": customer_id}
            if customer_id
            else {"email": email, **({"name": name} if name else {})}
        )
        body: dict[str, Any] = {
            "product_cart": [{"product_id": product_id, "quantity": 1}],
            "customer": customer,
            "return_url": return_url,
            "metadata": metadata,
        }
        if cancel_url:
            body["cancel_url"] = cancel_url
        return await self._request("POST", "/checkouts", json=body)

    async def create_portal_session(self, customer_id: str, return_url: str | None) -> str:
        """POST /customers/{id}/customer-portal/session: a 24-hour self-service portal link."""
        data = await self._request(
            "POST",
            f"/customers/{customer_id}/customer-portal/session",
            params={"return_url": return_url} if return_url else None,
        )
        return str(data.get("link") or "")

    async def get_subscription(self, subscription_id: str) -> dict:
        return await self._request("GET", f"/subscriptions/{subscription_id}")

    async def get_payment(self, payment_id: str) -> dict:
        return await self._request("GET", f"/payments/{payment_id}")

    async def list_active_subscription_ids(self, customer_id: str) -> list[str]:
        data = await self._request(
            "GET",
            "/subscriptions",
            params={"customer_id": customer_id, "status": "active", "page_size": 100},
        )
        return [
            str(s["subscription_id"]) for s in data.get("items", []) if s.get("subscription_id")
        ]

    async def cancel_subscription(self, subscription_id: str) -> None:
        await self._request(
            "PATCH", f"/subscriptions/{subscription_id}", json={"status": "cancelled"}
        )
