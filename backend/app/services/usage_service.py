"""
UsageService — track platform-level service usage and fire alerts at thresholds.

Called after every AI request and R2 operation. Uses an upsert to atomically
increment the daily row so concurrent requests don't race.

Alert flow:
  1. After incrementing, fetch the rolling 30-day totals.
  2. Compare each metric against its configured limit.
  3. If total / limit >= USAGE_ALERT_THRESHOLD and the alert has not been sent
     today, fire a Discord/Slack webhook POST and optionally an email.

Alert deduplication: we only send one alert per (metric, day) pair. The
"already alerted" state is tracked via a simple in-memory set — sufficient
for a single-process deployment. For multi-process, move to a DB flag.
"""

import asyncio
import html
import logging
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any, Literal

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.platform_usage import (
    PlatformUsage,
    estimate_anthropic_cost,
    estimate_openai_cost,
)
from app.services.newsletter.transport import get_transport

logger = logging.getLogger(__name__)

# In-memory dedup: {"{metric}_{date}"} → already alerted today
_alerted_today: set[str] = set()

Provider = Literal["anthropic", "openai"]


class UsageService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._settings = get_settings()

    # ── Increment helpers ──────────────────────────────────────────────────────

    async def track_anthropic(self, tokens_in: int, tokens_out: int) -> None:
        """Called after every Claude API response. Pass the actual usage counts."""
        cost = estimate_anthropic_cost(tokens_in, tokens_out)
        await self._upsert_today(
            anthropic_tokens_in=tokens_in,
            anthropic_tokens_out=tokens_out,
            anthropic_requests=1,
            anthropic_cost_usd=cost,
        )
        await self._check_anthropic_limit()

    async def track_openai(self, tokens: int) -> None:
        """Called after every OpenAI embeddings call."""
        cost = estimate_openai_cost(tokens)
        await self._upsert_today(
            openai_tokens=tokens,
            openai_requests=1,
            openai_cost_usd=cost,
        )
        await self._check_openai_limit()

    async def track_r2_write(self, bytes_delta: int = 0) -> None:
        """Called on every R2 PUT/POST/LIST (Class A operation)."""
        await self._upsert_today(r2_class_a_ops=1, r2_bytes_stored=bytes_delta)
        await self._check_r2_limits()

    async def track_r2_read(self) -> None:
        """Called on every R2 GET/HEAD (Class B operation)."""
        await self._upsert_today(r2_class_b_ops=1)
        await self._check_r2_limits()

    async def track_new_user(self) -> None:
        """Called when a new Clerk user signs up (upserted in get_current_user)."""
        await self._upsert_today(clerk_new_users=1)

    async def alert_limit_reached(self, metric: str, message: str) -> None:
        """Send a CRITICAL alert (once per metric per day) for a hard limit being hit."""
        await self._maybe_alert(metric=metric, pct=1.0, message=message)

    # ── Monthly rollup ────────────────────────────────────────────────────────

    async def month_to_date_cost(self, provider: Provider) -> float:
        """Tracked spend in USD for the current calendar month, for the budget kill switch."""
        column = (
            PlatformUsage.anthropic_cost_usd
            if provider == "anthropic"
            else PlatformUsage.openai_cost_usd
        )
        month_start = date.today().replace(day=1)
        result = await self._db.execute(
            select(func.coalesce(func.sum(column), 0)).where(
                PlatformUsage.usage_date >= month_start
            )
        )
        return float(result.scalar_one())

    async def monthly_totals(self) -> dict[str, Any]:
        """Aggregate the current calendar month's usage."""
        today = date.today()
        month_start = today.replace(day=1)

        result = await self._db.execute(
            select(
                func.sum(PlatformUsage.anthropic_tokens_in).label("anthropic_tokens_in"),
                func.sum(PlatformUsage.anthropic_tokens_out).label("anthropic_tokens_out"),
                func.sum(PlatformUsage.anthropic_requests).label("anthropic_requests"),
                func.sum(PlatformUsage.anthropic_cost_usd).label("anthropic_cost_usd"),
                func.sum(PlatformUsage.openai_tokens).label("openai_tokens"),
                func.sum(PlatformUsage.openai_requests).label("openai_requests"),
                func.sum(PlatformUsage.openai_cost_usd).label("openai_cost_usd"),
                func.sum(PlatformUsage.r2_class_a_ops).label("r2_class_a_ops"),
                func.sum(PlatformUsage.r2_class_b_ops).label("r2_class_b_ops"),
                func.max(PlatformUsage.r2_bytes_stored).label("r2_bytes_stored"),
                func.sum(PlatformUsage.clerk_new_users).label("clerk_new_users"),
            ).where(PlatformUsage.usage_date >= month_start)
        )
        row: dict = dict(result.mappings().one_or_none() or {})

        s = self._settings
        anthropic_cost = float(row.get("anthropic_cost_usd") or 0)
        openai_cost = float(row.get("openai_cost_usd") or 0)
        r2_a_ops = int(row.get("r2_class_a_ops") or 0)
        r2_b_ops = int(row.get("r2_class_b_ops") or 0)
        r2_bytes = int(row.get("r2_bytes_stored") or 0)
        clerk_users = int(row.get("clerk_new_users") or 0)

        return {
            "period": {"start": month_start.isoformat(), "end": today.isoformat()},
            "anthropic": {
                "tokens_in": int(row.get("anthropic_tokens_in") or 0),
                "tokens_out": int(row.get("anthropic_tokens_out") or 0),
                "requests": int(row.get("anthropic_requests") or 0),
                "cost_usd": round(anthropic_cost, 4),
                "budget_usd": s.anthropic_monthly_budget_usd,
                "pct_used": round(anthropic_cost / s.anthropic_monthly_budget_usd * 100, 1),
            },
            "openai": {
                "tokens": int(row.get("openai_tokens") or 0),
                "requests": int(row.get("openai_requests") or 0),
                "cost_usd": round(openai_cost, 4),
                "budget_usd": s.openai_monthly_budget_usd,
                "pct_used": round(openai_cost / s.openai_monthly_budget_usd * 100, 1),
            },
            "r2": {
                "class_a_ops": r2_a_ops,
                "class_a_limit": s.r2_max_class_a_ops,
                "class_a_pct": round(r2_a_ops / s.r2_max_class_a_ops * 100, 1),
                "class_b_ops": r2_b_ops,
                "class_b_limit": s.r2_max_class_b_ops,
                "class_b_pct": round(r2_b_ops / s.r2_max_class_b_ops * 100, 1),
                "storage_gb": round(r2_bytes / 1024**3, 3),
                "storage_limit_gb": s.r2_max_storage_gb,
                "storage_pct": round(r2_bytes / (s.r2_max_storage_gb * 1024**3) * 100, 1),
            },
            "clerk": {
                "new_users_this_month": clerk_users,
                "mau_limit": s.clerk_max_mau,
            },
        }

    # ── Private helpers ───────────────────────────────────────────────────────

    async def _upsert_today(self, **increments: int | float) -> None:
        """Atomically insert-or-increment the today row using Postgres ON CONFLICT."""
        today = date.today()
        # Build SET clause: col = platform_usage.col + excluded.col
        update_set = {k: text(f"platform_usage.{k} + excluded.{k}") for k in increments}
        stmt = (
            pg_insert(PlatformUsage)
            .values(usage_date=today, **increments)
            .on_conflict_do_update(
                index_elements=["usage_date"],
                set_=update_set,
            )
        )
        await self._db.execute(stmt)
        await self._db.flush()

    async def _check_anthropic_limit(self) -> None:
        totals = await self.monthly_totals()
        pct = totals["anthropic"]["cost_usd"] / self._settings.anthropic_monthly_budget_usd
        await self._maybe_alert(
            metric="anthropic_budget",
            pct=pct,
            message=(
                f"Anthropic spend: ${totals['anthropic']['cost_usd']:.2f} / "
                f"${self._settings.anthropic_monthly_budget_usd:.2f} "
                f"({totals['anthropic']['pct_used']}%)"
            ),
        )

    async def _check_openai_limit(self) -> None:
        totals = await self.monthly_totals()
        pct = totals["openai"]["cost_usd"] / self._settings.openai_monthly_budget_usd
        await self._maybe_alert(
            metric="openai_budget",
            pct=pct,
            message=(
                f"OpenAI spend: ${totals['openai']['cost_usd']:.4f} / "
                f"${self._settings.openai_monthly_budget_usd:.2f} "
                f"({totals['openai']['pct_used']}%)"
            ),
        )

    async def _check_r2_limits(self) -> None:
        totals = await self.monthly_totals()
        r2 = totals["r2"]
        for metric, pct_key, label in [
            ("r2_class_a", "class_a_pct", "R2 Class A ops"),
            ("r2_class_b", "class_b_pct", "R2 Class B ops"),
            ("r2_storage", "storage_pct", "R2 Storage"),
        ]:
            pct = r2[pct_key] / 100
            await self._maybe_alert(
                metric=metric,
                pct=pct,
                message=f"{label}: {r2[pct_key]}% of free tier used",
            )

    async def _maybe_alert(self, metric: str, pct: float, message: str) -> None:
        """Fire an alert if pct >= threshold and we haven't alerted today."""
        threshold = self._settings.usage_alert_threshold
        if pct < threshold:
            return

        key = f"{metric}_{date.today().isoformat()}"
        if key in _alerted_today:
            return
        _alerted_today.add(key)

        level = "CRITICAL" if pct >= 1.0 else "WARNING"
        full_message = f"[Resume AI {level}] {message}"
        logger.warning(full_message)

        if self._settings.alert_webhook_url:
            await _send_webhook(self._settings.alert_webhook_url, full_message)

        if self._settings.alert_email and (
            self._settings.resend_api_key or self._settings.smtp_user
        ):
            await asyncio.to_thread(_send_email, self._settings, full_message)


async def track_usage_isolated(
    db: AsyncSession, record: Callable[[UsageService], Awaitable[None]]
) -> None:
    """Best-effort usage write that cannot abort the caller's transaction.

    The write runs in a SAVEPOINT, so a failed upsert rolls back only itself and the request
    can still store its own rows afterwards.
    """
    try:
        async with db.begin_nested():
            await record(UsageService(db))
    except Exception:
        logger.warning("Failed to record usage", exc_info=True)
        return
    try:
        await db.commit()
    except Exception:
        logger.warning("Failed to commit usage", exc_info=True)
        await db.rollback()


# ── Alert senders ──────────────────────────────────────────────────────────────


async def _send_webhook(url: str, message: str) -> None:
    """POST to a Discord or Slack incoming webhook."""
    # Discord uses {"content": "..."}, Slack uses {"text": "..."}
    # Both formats work if we send both keys.
    payload = {"content": message, "text": message}
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
    except Exception as exc:
        logger.error("Failed to send webhook alert: %s", exc)


def _send_email(settings: Any, message: str) -> None:
    """Send a plain-text alert email through the configured transport (Resend or SMTP)."""
    try:
        result = get_transport(settings).send(
            to=settings.alert_email,
            subject="[Resume AI] Usage Alert",
            html=f"<pre>{html.escape(message)}</pre>",
            text=message,
        )
        if not result.ok:
            logger.error("Failed to send email alert: %s", result.error)
    except Exception as exc:
        logger.error("Failed to send email alert: %s", exc)
