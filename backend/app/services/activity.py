"""Per-user daily activity for retention metrics.

One row per (user, UTC day, action), upserted with a counter. Kept separate from
users.last_active_on, which only moves for streak-earning actions (app.services.points).
Recording never fails or delays the caller's request.
"""

import asyncio
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings

logger = logging.getLogger(__name__)

Action = Literal["visit", "practice", "mock", "export"]
ACTIONS: tuple[Action, ...] = ("visit", "practice", "mock", "export")

# Per-process memo so a visit costs one write per user per day, not one per request.
_visited: set[uuid.UUID] = set()
_visited_day: date | None = None

# Writes run in the background, at most 2 per worker (pool is 3 + 2), so a slow DB drops
# metrics rather than starving requests of connections.
_MAX_PENDING = 2
_WRITE_TIMEOUT_S = 5
_pending: set[asyncio.Task] = set()

_UPSERT = text(
    "INSERT INTO user_activity_days (user_id, day, action, count) VALUES (:uid, :day, :action, 1) "
    "ON CONFLICT (user_id, day, action) DO UPDATE SET count = user_activity_days.count + 1"
)

# Staff (admins, moderators, team and mentor seed accounts) are excluded from every metric.
_REAL_USERS = (
    "SELECT u.id, u.created_at::date AS d0 FROM users u WHERE NOT u.is_admin "
    "AND NOT EXISTS (SELECT 1 FROM user_roles r WHERE r.user_id = u.id)"
)


def _today() -> date:
    return datetime.now(UTC).date()


async def _write(user_id: uuid.UUID, action: Action, day: date) -> None:
    from app import database

    database._get_engine()
    assert database._AsyncSessionLocal is not None
    async with database._AsyncSessionLocal() as db:
        await db.execute(_UPSERT, {"uid": str(user_id), "day": day, "action": action})
        await db.commit()


async def _safe_write(user_id: uuid.UUID, action: Action, day: date) -> None:
    try:
        await asyncio.wait_for(_write(user_id, action, day), _WRITE_TIMEOUT_S)
    except Exception:
        if action == "visit":
            _visited.discard(user_id)
        logger.warning("Activity record failed user=%s action=%s", user_id, action, exc_info=True)


async def record(user_id: uuid.UUID, action: Action) -> None:
    """Queue one action for today in its own session; never awaits the database."""
    global _visited_day
    if get_settings().environment.lower() == "test":
        return
    day = _today()
    if action == "visit":
        if _visited_day != day:
            _visited.clear()
            _visited_day = day
        if user_id in _visited:
            return
    if len(_pending) >= _MAX_PENDING:
        return
    if action == "visit":
        _visited.add(user_id)
    task = asyncio.create_task(_safe_write(user_id, action, day))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def retention_summary(db: AsyncSession, weeks: int = 8) -> dict:
    """Actives, per-action reach and weekly signup cohorts for real (non-staff) users."""
    today = _today()
    actives = (
        await db.execute(
            text(
                f"WITH real AS ({_REAL_USERS}) SELECT "
                "count(DISTINCT a.user_id) FILTER (WHERE a.day = :today) AS dau, "
                "count(DISTINCT a.user_id) FILTER (WHERE a.day > :d7) AS wau, "
                "count(DISTINCT a.user_id) AS mau "
                "FROM user_activity_days a JOIN real ON real.id = a.user_id "
                "WHERE a.day > :d30"
            ),
            {"today": today, "d7": today - timedelta(days=7), "d30": today - timedelta(days=30)},
        )
    ).one()
    since = (await db.execute(text("SELECT min(day) FROM user_activity_days"))).scalar()
    per_action = (
        await db.execute(
            text(
                f"WITH real AS ({_REAL_USERS}) "
                "SELECT a.action, count(DISTINCT a.user_id) AS users, "
                "sum(a.count) AS total FROM user_activity_days a JOIN real ON real.id = a.user_id "
                "WHERE a.day > :d30 GROUP BY a.action"
            ),
            {"d30": today - timedelta(days=30)},
        )
    ).all()
    cohorts = (
        await db.execute(
            text(
                f"WITH real AS ({_REAL_USERS}) SELECT date_trunc('week', r.d0)::date AS week, "
                "count(*) AS signups, "
                "count(*) FILTER (WHERE EXISTS (SELECT 1 FROM user_activity_days a "
                "WHERE a.user_id = r.id AND a.action <> 'visit')) AS activated, "
                "count(*) FILTER (WHERE EXISTS (SELECT 1 FROM user_activity_days a "
                "WHERE a.user_id = r.id AND a.day BETWEEN r.d0 + 1 AND r.d0 + 7)) "
                "AS returned_week1, "
                "count(*) FILTER (WHERE EXISTS (SELECT 1 FROM user_activity_days a "
                "WHERE a.user_id = r.id AND a.day BETWEEN r.d0 + 8 AND r.d0 + 30)) "
                "AS returned_month1 "
                "FROM real r WHERE r.d0 > :since GROUP BY 1 ORDER BY 1 DESC"
            ),
            {"since": today - timedelta(days=weeks * 7)},
        )
    ).all()

    def _matured(week: date, window_end: int) -> bool:
        # A cohort's rate is only meaningful once its last signup day has a full window,
        # and only for signups after activity tracking began.
        return since is not None and week >= since and week + timedelta(days=window_end) < today

    by_action = {row.action: {"users": row.users, "total": int(row.total)} for row in per_action}
    return {
        "tracking_since": since.isoformat() if since else None,
        "dau": actives.dau,
        "wau": actives.wau,
        "mau": actives.mau,
        "actions_30d": {a: by_action.get(a, {"users": 0, "total": 0}) for a in ACTIONS},
        "cohorts": [
            {
                "week": row.week.isoformat(),
                "signups": row.signups,
                "activated": row.activated,
                "returned_week1": row.returned_week1 if _matured(row.week, 13) else None,
                "returned_month1": row.returned_month1 if _matured(row.week, 36) else None,
            }
            for row in cohorts
        ],
    }
