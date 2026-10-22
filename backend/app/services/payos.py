"""
PayOS Vietnamese payment gateway service (MoMo / ZaloPay / VNPay / VietQR).

API docs:
  - Payment request: https://payos.vn/docs/api-resources/payment-request/
  - Webhooks:        https://payos.vn/docs/api-resources/webhook/

PayOS signs requests with an HMAC-SHA256 over a query-string built from the
request fields, using the checksum key. The same checksum key verifies the
webhook ``signature`` field (computed over the ``data`` object with its keys
sorted alphabetically). We mirror the ``SePayService`` shape so the billing
router can treat both VN gateways uniformly.
"""

import hashlib
import hmac
import logging
from datetime import UTC, datetime
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.payos_transaction import PayOSTransaction

logger = logging.getLogger(__name__)


def _build_query_string(obj: dict[str, Any], sort_keys: bool = False) -> str:
    """Serialize a flat dict to ``key=value&key=value`` for PayOS signing.

    PayOS concatenates field values with ``&`` (no trailing separator) and
    treats missing/null values as empty strings. Booleans are serialized as
    ``true``/``false`` to match JSON. When ``sort_keys`` is set, keys are
    sorted alphabetically (the webhook signature contract).
    """
    items = sorted(obj.items(), key=lambda kv: kv[0]) if sort_keys else list(obj.items())
    parts: list[str] = []
    for key, value in items:
        if value is None:
            text = ""
        elif value is True:
            text = "true"
        elif value is False:
            text = "false"
        else:
            text = str(value)
        parts.append(f"{key}={text}")
    return "&".join(parts)


class PayOSService:
    """Client for the PayOS Vietnamese payment gateway."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.base_url = self.settings.payos_base_url
        self.client_id = self.settings.payos_client_id
        self.api_key = self.settings.payos_api_key
        self.checksum_key = self.settings.payos_checksum_key
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "x-client-id": self.client_id,
                    "x-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                timeout=15.0,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _sign_payment_request(
        self,
        amount: int,
        order_code: str,
        description: str,
        return_url: str,
        cancel_url: str,
    ) -> str:
        """HMAC-SHA256 over the alphabetically-ordered payment-request fields."""
        data_str = _build_query_string(
            {
                "amount": amount,
                "cancelUrl": cancel_url,
                "description": description,
                "orderCode": order_code,
                "returnUrl": return_url,
            },
            sort_keys=True,
        )
        return hmac.new(self.checksum_key.encode(), data_str.encode(), hashlib.sha256).hexdigest()

    async def create_payment_request(
        self,
        order_code: str,
        amount: int,
        description: str,
        return_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        """Create a PayOS payment link (returns ``checkoutUrl`` and ``qrCode``)."""
        signature = self._sign_payment_request(
            amount, order_code, description, return_url, cancel_url
        )
        payload = {
            "orderCode": int(order_code),
            "amount": amount,
            "description": description,
            "returnUrl": return_url,
            "cancelUrl": cancel_url,
            "signature": signature,
        }
        client = await self._get_client()
        resp = await client.post("/v2/payment-requests", json=payload)
        resp.raise_for_status()
        body = resp.json()
        if body.get("code") != "00":
            logger.warning("PayOS create payment request failed: %s", body)
            raise httpx.HTTPStatusError(
                f"PayOS rejected payment request: {body.get('desc')}",
                request=resp.request,
                response=resp,
            )
        return body.get("data", {})

    def verify_webhook(self, payload: dict[str, Any]) -> bool:
        """Verify the webhook ``signature`` over the ``data`` object.

        PayOS recomputes HMAC-SHA256 over ``data`` with its keys sorted
        alphabetically and compares to the ``signature`` field.
        """
        data = payload.get("data") or {}
        signature = payload.get("signature") or ""
        if not signature:
            return False
        data_str = _build_query_string(data, sort_keys=True)
        expected = hmac.new(
            self.checksum_key.encode(), data_str.encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    @staticmethod
    def parse_webhook_payload(body: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Parse a PayOS webhook body into a normalized payment event.

        PayOS posts ``{code, desc, success, data: {...}, signature}``. Only
        successful payments (``code == "00"`` and ``success``) are handled.
        """
        if not body.get("success") or body.get("code") != "00":
            return None

        data = body.get("data") or {}
        return {
            "order_code": str(data.get("orderCode", "")),
            "amount_vnd": int(float(str(data.get("amount", 0)))),
            "payment_link_id": str(data.get("paymentLinkId", "")),
            "description": str(data.get("description", "")),
            "transaction_date": str(data.get("transactionDateTime", "")),
            "payos_code": str(data.get("code", "")),
        }

    @staticmethod
    async def find_pending_transaction(
        db: AsyncSession, order_code: str
    ) -> Optional[PayOSTransaction]:
        """Find a pending PayOS transaction by order code."""
        result = await db.execute(
            select(PayOSTransaction).where(
                PayOSTransaction.order_code == order_code,
                PayOSTransaction.status == "pending",
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def mark_completed(
        db: AsyncSession,
        txn: PayOSTransaction,
        payment_link_id: str,
        transaction_date: str,
    ) -> None:
        """Mark a PayOS transaction as completed."""
        txn.status = "completed"
        txn.payos_payment_link_id = payment_link_id or txn.payos_payment_link_id
        txn.transaction_date = transaction_date
        txn.completed_at = datetime.now(UTC)
        await db.flush()

    @staticmethod
    async def check_idempotency(db: AsyncSession, order_code: str) -> bool:
        """Check if an order code was already completed (prevents double credit)."""
        result = await db.execute(
            select(PayOSTransaction).where(
                PayOSTransaction.order_code == order_code,
                PayOSTransaction.status == "completed",
            )
        )
        return result.scalar_one_or_none() is not None
