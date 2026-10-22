"""Free caps for the research tools, then credits.

Each use is a content_views row (the per-user, per-UTC-day table behind the daily view quotas),
so the counts survive draft deletion. Repeating an identical request on the same day reuses
that row and is not counted or charged again.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content_view import ContentView
from app.models.credit_transaction import CreditAction
from app.models.user import User
from app.services.ai_gate import AI_FEATURE_COSTS, CreditCharge, refund_credits, spend_credits

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Cap:
    feature: str
    free: int
    days: int

    @property
    def content_type(self) -> str:
        return f"research_{self.feature}"


ADVISOR_SEARCH = Cap("advisor_search", free=5, days=1)
OUTREACH_CHECK = Cap("outreach_check", free=3, days=7)
CITATION_CHECK = Cap("citation_check", free=1, days=7)
CAPS = (ADVISOR_SEARCH, OUTREACH_CHECK, CITATION_CHECK)


@dataclass(frozen=True)
class Usage:
    method: Literal["free", "credits", "repeat"]
    cap: Cap
    user_id: uuid.UUID
    content_id: str
    day: date
    charge: CreditCharge | None = None

    @property
    def credits(self) -> int:
        return self.charge.cost if self.charge else 0


def utc_today() -> date:
    return datetime.now(UTC).date()


async def used(db: AsyncSession, user: User, cap: Cap, today: date) -> int:
    since = today - timedelta(days=cap.days - 1)
    count = (
        await db.execute(
            select(func.count())
            .select_from(ContentView)
            .where(
                ContentView.user_id == user.id,
                ContentView.content_type == cap.content_type,
                ContentView.viewed_on >= since,
            )
        )
    ).scalar()
    return int(count or 0)


async def free_left(db: AsyncSession, user: User, cap: Cap, today: date | None = None) -> int:
    return max(0, cap.free - await used(db, user, cap, today or utc_today()))


async def consume(
    db: AsyncSession, user: User, cap: Cap, ref: str, today: date | None = None
) -> Usage:
    """Record one use: free under the cap, else spend credits (HTTP 402 when short). Commits.

    The caller's user row is locked first so concurrent requests cannot share one free slot,
    and the use is claimed before any debit so an identical concurrent request is a repeat.
    """
    day = today or utc_today()
    content_id = ref[:80]
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    claimed = (
        await db.execute(
            insert(ContentView)
            .values(
                user_id=user.id, content_type=cap.content_type, content_id=content_id, viewed_on=day
            )
            .on_conflict_do_nothing()
            .returning(ContentView.content_id)
        )
    ).first()
    if claimed is None:
        await db.commit()
        return Usage("repeat", cap, user.id, content_id, day)
    charge = None
    if await used(db, user, cap, day) > cap.free:
        try:
            # spend_credits commits the claim together with the debit.
            charge = await spend_credits(
                db,
                user,
                CreditAction.suggest_content,
                AI_FEATURE_COSTS[cap.feature],
                f"{cap.feature}:{content_id[:40]}",
            )
        except HTTPException:
            await db.rollback()
            raise
    else:
        await db.commit()
    return Usage("credits" if charge else "free", cap, user.id, content_id, day, charge)


async def release(db: AsyncSession, usage: Usage) -> None:
    """Undo a use whose work failed: the free slot comes back and credits are refunded."""
    if usage.method == "repeat":
        return
    try:
        await db.execute(
            delete(ContentView).where(
                ContentView.user_id == usage.user_id,
                ContentView.content_type == usage.cap.content_type,
                ContentView.content_id == usage.content_id,
                ContentView.viewed_on == usage.day,
            )
        )
        await db.commit()
    except Exception:
        logger.warning("Failed to release a %s use", usage.cap.feature, exc_info=True)
        await db.rollback()
    if usage.charge is not None:
        await refund_credits(db, usage.charge)
