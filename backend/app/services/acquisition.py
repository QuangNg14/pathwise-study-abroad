"""Acquisition survey storage and the admin breakdown (user_acquisition)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import exists, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.models.acquisition import AcquisitionSource, UserAcquisition

TOP_N = 20

# Passive attribution is first-touch: a later submission never overwrites it.
_FIRST_TOUCH = (
    "inferred_source",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "referrer_host",
    "landing_path",
)


async def has_response(db: AsyncSession, user_id: uuid.UUID) -> bool:
    result = await db.execute(select(exists().where(UserAcquisition.user_id == user_id)))
    return bool(result.scalar())


async def upsert(db: AsyncSession, user_id: uuid.UUID, values: dict[str, Any]) -> None:
    """Insert the caller's row, or update it in place; repeating a submission is a no-op."""
    stmt = pg_insert(UserAcquisition).values(user_id=user_id, **values)
    excluded = stmt.excluded
    updates: dict[str, Any] = {
        "sources": excluded.sources,
        "other_text": excluded.other_text,
        "skipped": excluded.skipped,
        "updated_at": func.now(),
    }
    for column in _FIRST_TOUCH:
        updates[column] = func.coalesce(getattr(UserAcquisition, column), excluded[column])
    await db.execute(stmt.on_conflict_do_update(index_elements=["user_id"], set_=updates))


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """Inclusive UTC calendar days as a half-open [lo, hi) range."""
    lo = datetime.combine(start, time.min, tzinfo=UTC)
    return lo, datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)


async def _top(
    db: AsyncSession, column: InstrumentedAttribute, lo: datetime, hi: datetime
) -> list[dict[str, Any]]:
    count = func.count().label("count")
    rows = await db.execute(
        select(column, count)
        .where(UserAcquisition.created_at >= lo, UserAcquisition.created_at < hi)
        .where(column.is_not(None))
        .group_by(column)
        .order_by(count.desc(), column)
        .limit(TOP_N)
    )
    return [{"value": value, "count": int(n)} for value, n in rows.all()]


async def summary(db: AsyncSession, start: date, end: date) -> dict[str, Any]:
    lo, hi = _bounds(start, end)
    totals = (
        await db.execute(
            select(func.count(), func.count().filter(UserAcquisition.skipped.is_(True))).where(
                UserAcquisition.created_at >= lo, UserAcquisition.created_at < hi
            )
        )
    ).one()
    source_rows = await db.execute(
        text(
            "SELECT s, count(*) FROM user_acquisition CROSS JOIN LATERAL unnest(sources) AS s "
            "WHERE created_at >= :lo AND created_at < :hi GROUP BY s"
        ).bindparams(lo=lo, hi=hi)
    )
    sources = {s.value: 0 for s in AcquisitionSource}
    for source, n in source_rows.all():
        if source in sources:
            sources[source] = int(n)
    total, skipped = int(totals[0] or 0), int(totals[1] or 0)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "total": total,
        "answered": total - skipped,
        "skipped": skipped,
        "sources": sources,
        "inferred_sources": await _top(db, UserAcquisition.inferred_source, lo, hi),
        "referrers": await _top(db, UserAcquisition.referrer_host, lo, hi),
        "utm_sources": await _top(db, UserAcquisition.utm_source, lo, hi),
        "utm_campaigns": await _top(db, UserAcquisition.utm_campaign, lo, hi),
    }
