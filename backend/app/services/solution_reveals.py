"""Per-user solution reveals for interview questions, OA problems and practice problems.

Solutions are withheld from list and detail payloads until the caller reveals them. A reveal is
permanent and paid for, in order, by a paid subscription (unlimited), the free daily quota
(free_daily() per UTC day), or REVEAL_COST points. Hints are never gated.
"""

from collections.abc import Iterable
from datetime import UTC, datetime, time

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.user import User
from app.services import points
from app.services.entitlements import ContentType, entitlements_for
from app.services.solutions import (
    INTERVIEW_EXPERIENCES,
    OA_PROBLEMS,
    PRACTICE_PROBLEMS,
    STRUCTURED_QUESTIONS,
)

NARRATIVE_QUESTIONS = INTERVIEW_EXPERIENCES
REVEAL_SOURCES = (NARRATIVE_QUESTIONS, STRUCTURED_QUESTIONS, OA_PROBLEMS, PRACTICE_PROBLEMS)
FREE_DAILY_REVEALS = 5
REVEAL_COST = points.UNLOCK_COST


def _now() -> datetime:
    return datetime.now(UTC)


def free_daily() -> int:
    settings = get_settings()
    if settings.beta_mode:
        return max(0, settings.beta_free_solution_unlocks_per_day)
    return FREE_DAILY_REVEALS


def unlimited(user: User | None) -> bool:
    """Paid tiers and staff see every solution without spending a reveal."""
    if user is None:
        return False
    return entitlements_for(user).limit(ContentType.structured_question_details) is None


async def revealed_ids(
    db: AsyncSession, user: User | None, source_table: str, source_ids: Iterable[object]
) -> set[str]:
    ids = [str(i) for i in source_ids]
    if user is None or not ids:
        return set()
    rows = await db.execute(
        text(
            "SELECT source_id FROM solution_reveals WHERE user_id = :uid "
            "AND source_table = :t AND source_id = ANY(:ids)"
        ),
        {"uid": str(user.id), "t": source_table, "ids": ids},
    )
    return {str(r[0]) for r in rows.all()}


async def free_used_today(db: AsyncSession, user: User, now: datetime | None = None) -> int:
    since = datetime.combine((now or _now()).date(), time.min, tzinfo=UTC)
    used = (
        await db.execute(
            text(
                "SELECT COUNT(*) FROM solution_reveals WHERE user_id = :uid "
                "AND method = 'free' AND created_at >= :since"
            ),
            {"uid": str(user.id), "since": since},
        )
    ).scalar()
    return int(used or 0)


async def reveal_state(
    db: AsyncSession, user: User | None, revealed: bool, now: datetime | None = None
) -> dict:
    """What the client needs to render the reveal control for one question."""
    is_unlimited = unlimited(user)
    daily = free_daily()
    used = 0
    if user is not None and not is_unlimited and not revealed:
        used = await free_used_today(db, user, now)
    return {
        "revealed": revealed or is_unlimited,
        "unlimited": is_unlimited,
        "free_daily": daily,
        "free_left": max(0, daily - used),
        "cost": REVEAL_COST,
        "balance": int(user.points_balance or 0) if user else 0,
    }


async def reveal(
    db: AsyncSession, user: User, source_table: str, source_id: str, now: datetime | None = None
) -> str:
    """Record a reveal and return how it was paid for; re-revealing is free. Does not commit.

    Raises points.InsufficientPointsError when the free quota is used and points are short.
    """
    if source_table not in REVEAL_SOURCES:
        raise ValueError(f"unknown reveal source {source_table}")
    now = now or _now()
    await points._lock_user(db, user.id)
    existing = (
        await db.execute(
            text(
                "SELECT method FROM solution_reveals WHERE user_id = :uid "
                "AND source_table = :t AND source_id = :i"
            ),
            {"uid": str(user.id), "t": source_table, "i": str(source_id)},
        )
    ).scalar()
    if isinstance(existing, str):
        return existing
    if unlimited(user):
        method = "subscription"
    elif await free_used_today(db, user, now) < free_daily():
        method = "free"
    else:
        await points.spend(db, user, REVEAL_COST, "solution", f"{source_table}:{source_id}", now)
        method = "points"
    await db.execute(
        text(
            "INSERT INTO solution_reveals (user_id, source_table, source_id, method, created_at) "
            "VALUES (:uid, :t, :i, :m, :now) "
            "ON CONFLICT ON CONSTRAINT solution_reveals_item_key DO NOTHING"
        ),
        {"uid": str(user.id), "t": source_table, "i": str(source_id), "m": method, "now": now},
    )
    return method


async def record_reveal(db: AsyncSession, user: User, source_table: str, source_id: str) -> None:
    """reveal() and commit for a reveal endpoint; 402 when the quota is used and points short."""
    try:
        await reveal(db, user, source_table, source_id)
    except points.InsufficientPointsError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=402,
            detail=(
                f"Revealing a solution costs {REVEAL_COST} points once your "
                f"{free_daily()} free daily reveals are used; contribute to earn more."
            ),
        ) from exc
    await db.commit()
    await db.refresh(user)
