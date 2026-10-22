"""
SePay Vietnamese payment gateway service.

API docs: https://developer.sepay.vn/vi
Webhook docs: https://developer.sepay.vn/vi/sepay-webhooks/tich-hop-webhook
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
from app.models.sepay_transaction import SePayTransaction

logger = logging.getLogger(__name__)

WEBHOOK_TOLERANCE_SECONDS = 300


class SePayService:
    """Client for SePay Vietnamese payment gateway."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.base_url = self.settings.sepay_base_url
        self.api_token = self.settings.sepay_api_token
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_token}",
                    "Content-Type": "application/json",
                },
                timeout=15.0,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def verify_webhook(
        self, payload: bytes, signature: str, timestamp: str, now: float | None = None
    ) -> bool:
        """Verify SePay's HMAC-SHA256 webhook signature.

        SePay signs ``{timestamp}.{raw_body}`` and sends ``sha256=<hex>`` with a Unix
        timestamp; requests outside the 5-minute window are rejected to stop replays.
        https://developer.sepay.vn/vi/sepay-webhooks/xac-thuc
        """
        secret = self.settings.sepay_webhook_secret
        if not secret or not signature or not timestamp:
            return False
        try:
            ts = int(timestamp)
        except ValueError:
            return False
        current = datetime.now(UTC).timestamp() if now is None else now
        if abs(current - ts) > WEBHOOK_TOLERANCE_SECONDS:
            return False
        digest = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256)
        return hmac.compare_digest(f"sha256={digest.hexdigest()}", signature)

    @staticmethod
    def parse_webhook_payload(body: dict[str, Any]) -> Optional[dict[str, Any]]:
        """
        Parse SePay webhook payload into a normalized payment event.

        SePay webhook fields:
          - id: int (dedup key)
          - gateway: str (bank name)
          - transactionDate: str (Y-m-d H:i:s)
          - accountNumber: str
          - code: str (payment code / order reference)
          - content: str (raw transfer message)
          - transferType: str ("in" / "out")
          - transferAmount: number (VND)
          - referenceCode: str (bank ref)
        """
        if body.get("transferType") != "in":
            return None  # Only handle incoming payments

        return {
            "sepay_txn_id": str(body.get("id")),
            "amount_vnd": int(float(str(body.get("transferAmount", 0)))),
            "code": body.get("code", ""),
            "content": body.get("content", ""),
            "gateway": body.get("gateway", ""),
            "transaction_date": body.get("transactionDate", ""),
            "reference_code": body.get("referenceCode", ""),
        }

    async def verify_transaction(self, sepay_txn_id: str) -> bool:
        """Server-side verification: call SePay API to confirm the transaction exists."""
        client = await self._get_client()
        try:
            resp = await client.get(f"/transactions/details/{sepay_txn_id}")
            if resp.status_code == 200:
                data = resp.json()
                return data.get("messages", {}).get("success") is True
            return False
        except Exception as e:
            logger.error("SePay verification failed for txn=%s: %s", sepay_txn_id, e)
            return False

    async def list_recent_transactions(
        self, since: datetime | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Fetch recent incoming transactions from SePay."""
        client = await self._get_client()
        params: dict[str, Any] = {"limit": limit}
        try:
            resp = await client.get("/transactions/list", params=params)
            if resp.status_code == 200:
                data = resp.json()
                transactions = data.get("transactions", [])
                # Filter to only incoming transactions
                return [t for t in transactions if t.get("transaction_type") == "in"]
            return []
        except Exception as e:
            logger.error("SePay list transactions failed: %s", e)
            return []

    @staticmethod
    async def find_pending_transaction(
        db: AsyncSession, payment_code: str
    ) -> Optional[SePayTransaction]:
        """Find a pending SePay transaction by payment code."""
        result = await db.execute(
            select(SePayTransaction).where(
                SePayTransaction.payment_code == payment_code,
                SePayTransaction.status == "pending",
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def mark_completed(
        db: AsyncSession,
        txn: SePayTransaction,
        sepay_txn_id: str,
        transfer_content: str,
    ) -> None:
        """Mark a SePay transaction as completed."""
        txn.status = "completed"
        txn.sepay_txn_id = sepay_txn_id
        txn.transfer_content = transfer_content
        txn.completed_at = datetime.now(UTC)
        await db.flush()

    @staticmethod
    async def check_idempotency(db: AsyncSession, sepay_txn_id: str, action: Any) -> bool:
        """Check if a SePay transaction ID has already been processed."""
        # Check the SePayTransaction table
        result = await db.execute(
            select(SePayTransaction).where(
                SePayTransaction.sepay_txn_id == sepay_txn_id,
                SePayTransaction.status == "completed",
            )
        )
        return result.scalar_one_or_none() is not None
