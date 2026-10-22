"""College Scorecard facts for the undergrad school-list builder (api.data.gov).

Used only when settings.scorecard_api_key is set. Only admission rate, size and cost of
attendance are fetched: Scorecard net price reflects US federal aid eligibility (US citizens
and eligible non-citizens), so it is never shown as an international student's cost.
Results are cached per UNITID in external_api_cache, including misses.
"""

import hashlib
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.research import ExternalApiCache

logger = logging.getLogger(__name__)

SCORECARD_URL = "https://api.data.gov/ed/collegescorecard/v1/schools"
FIELD_ADMISSION_RATE = "latest.admissions.admission_rate.overall"
FIELD_SIZE = "latest.student.size"
FIELD_COST = "latest.cost.attendance.academic_year"
FIELDS = ",".join(("id", FIELD_ADMISSION_RATE, FIELD_SIZE, FIELD_COST))
CACHE_SOURCE = "scorecard"
CACHE_TTL = timedelta(days=30)
BATCH_SIZE = 100
USER_AGENT = "PathwisePrep/1.0 (+https://www.pathwiseprep.com; support@pathwiseprep.com)"

ScorecardState = Literal["disabled", "used", "unavailable"]


@dataclass(frozen=True)
class ScorecardFacts:
    admission_rate: float | None = None
    size: int | None = None
    cost_of_attendance_usd: int | None = None


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(10.0, connect=5.0), headers={"User-Agent": USER_AGENT}
    )


def cache_url(unitid: int) -> str:
    return f"{SCORECARD_URL}?id={unitid}&fields={FIELDS}"


def cache_key(unitid: int) -> str:
    return hashlib.sha256((CACHE_SOURCE + cache_url(unitid)).encode()).hexdigest()


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def parse_row(row: dict) -> ScorecardFacts:
    rate = _number(row.get(FIELD_ADMISSION_RATE))
    size = _number(row.get(FIELD_SIZE))
    cost = _number(row.get(FIELD_COST))
    return ScorecardFacts(
        admission_rate=rate if rate is not None and 0 <= rate <= 1 else None,
        size=int(size) if size is not None and size >= 0 else None,
        cost_of_attendance_usd=int(cost) if cost is not None and cost > 0 else None,
    )


async def _read_cache(db: AsyncSession, unitids: list[int]) -> dict[int, ScorecardFacts | None]:
    keys = {cache_key(u): u for u in unitids}
    result = await db.execute(
        select(ExternalApiCache.key, ExternalApiCache.body).where(
            ExternalApiCache.key.in_(list(keys)),
            ExternalApiCache.expires_at > datetime.now(UTC),
        )
    )
    cached: dict[int, ScorecardFacts | None] = {}
    for key, body in result.all():
        cached[keys[key]] = (
            ScorecardFacts(
                admission_rate=body.get("admission_rate"),
                size=body.get("size"),
                cost_of_attendance_usd=body.get("cost_of_attendance_usd"),
            )
            if isinstance(body, dict)
            else None
        )
    return cached


async def _write_cache(db: AsyncSession, entries: dict[int, ScorecardFacts | None]) -> None:
    now = datetime.now(UTC)
    for unitid, facts in entries.items():
        values = {
            "key": cache_key(unitid),
            "source": CACHE_SOURCE,
            "url": cache_url(unitid),
            "status": 200 if facts else 404,
            "body": asdict(facts) if facts else None,
            "fetched_at": now,
            "expires_at": now + CACHE_TTL,
        }
        stmt = pg_insert(ExternalApiCache).values(**values)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[ExternalApiCache.key],
                set_={k: stmt.excluded[k] for k in ("status", "body", "fetched_at", "expires_at")},
            )
        )


async def _fetch(api_key: str, unitids: list[int]) -> dict[int, ScorecardFacts | None]:
    found: dict[int, ScorecardFacts | None] = {}
    async with _client() as client:
        for start in range(0, len(unitids), BATCH_SIZE):
            batch = unitids[start : start + BATCH_SIZE]
            resp = await client.get(
                SCORECARD_URL,
                params={
                    "id": ",".join(str(u) for u in batch),
                    "fields": FIELDS,
                    "per_page": str(BATCH_SIZE),
                },
                headers={"X-Api-Key": api_key},
            )
            resp.raise_for_status()
            payload = resp.json()
            rows = payload.get("results") if isinstance(payload, dict) else None
            for row in rows if isinstance(rows, list) else []:
                if isinstance(row, dict) and isinstance(row.get("id"), int):
                    found[row["id"]] = parse_row(row)
            for unitid in batch:
                found.setdefault(unitid, None)
    return found


async def scorecard_facts(
    db: AsyncSession, unitids: list[int]
) -> tuple[dict[int, ScorecardFacts], ScorecardState]:
    """Facts per UNITID and whether Scorecard was disabled, used, or failed this time."""
    api_key = get_settings().scorecard_api_key
    if not api_key:
        return {}, "disabled"
    wanted = sorted(set(unitids))
    if not wanted:
        return {}, "used"
    cached = await _read_cache(db, wanted)
    missing = [u for u in wanted if u not in cached]
    state: ScorecardState = "used"
    if missing:
        try:
            fetched = await _fetch(api_key, missing)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("College Scorecard lookup failed: %s", type(exc).__name__)
            state = "unavailable"
        else:
            await _write_cache(db, fetched)
            cached.update(fetched)
    return {u: f for u, f in cached.items() if f is not None}, state
