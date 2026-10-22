"""Content entitlements: the single source of truth for how much gated content a caller sees.

Access ladder: anonymous < free (L0) < contributor (L1) < insider (L2) < expert (L3) <
legend (L4) < pro < max. Contribution levels come from points (app.services.points); pathwise
and team tiers count as pro; admins and moderators bypass every limit. Tune limits in _LADDER.

Question banks are first narrowed to a stable exposed share (EXPOSED_QUESTION_PERCENT of each
table, chosen by a salted hash of the row id, stored per row in exposure_bucket), topped up per
category (company, or track for practice) to at least ceil(EXPOSED_QUESTION_PERCENT) of its rows,
so every company and track shows something. Hidden rows are visible to staff roles only. The
ladder limits then apply within the exposed rows.

practice_problems adds two origin rules for everyone except staff and pillar experts:
restricted origins use the lower RESTRICTED_SOURCE_EXPOSURE_PERCENT share (same bucket, so a
subset; topped up per track separately), and third-party rows stay hidden until rewritten_at
is set.
"""

import asyncio
import enum
import hashlib
import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import TextClause, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.user import User, UserTier
from app.models.user_role import Role
from app.services import points
from app.services.content_origin import RESTRICTED_ORIGINS, THIRD_PARTY_ORIGINS
from app.services.publication import published_sql
from app.services.roles import bypasses_limits, has_role, role_summary

logger = logging.getLogger(__name__)


class AccessLevel(enum.IntEnum):
    anonymous = 0
    # free..legend are contribution levels L0..L4 (app.services.points).
    free = 1
    contributor = 2
    insider = 3
    expert = 4
    legend = 5
    pro = 6
    max = 7


class ContentType(str, enum.Enum):
    resumes = "resumes"
    interview_questions = "interview_questions"
    oa_problems = "oa_problems"
    structured_question_details = "structured_question_details"


# Rows: resumes, interview questions per company, OA per company, question details per day.
_LADDER: dict[AccessLevel, tuple[int | None, int | None, int | None, int | None]] = {
    AccessLevel.anonymous: (3, 2, 1, 0),
    AccessLevel.free: (3, 2, 1, 0),
    AccessLevel.contributor: (12, 5, 3, 5),
    AccessLevel.insider: (20, 8, 5, 8),
    AccessLevel.expert: (30, 12, 7, 12),
    AccessLevel.legend: (36, 15, 9, 15),
    AccessLevel.pro: (None, None, None, None),
    AccessLevel.max: (None, None, None, None),
}

# None means unlimited.
LIMITS: dict[ContentType, dict[AccessLevel, int | None]] = {
    content: {level: caps[idx] for level, caps in _LADDER.items()}
    for idx, content in enumerate(
        (
            ContentType.resumes,
            ContentType.interview_questions,
            ContentType.oa_problems,
            ContentType.structured_question_details,
        )
    )
}

LIMIT_UNITS: dict[ContentType, str] = {
    ContentType.resumes: "total",
    ContentType.interview_questions: "per_company",
    ContentType.oa_problems: "per_company",
    ContentType.structured_question_details: "per_day",
}

_TIER_LEVELS: dict[UserTier, AccessLevel] = {
    UserTier.max: AccessLevel.max,
    UserTier.pro: AccessLevel.pro,
    UserTier.pathwise: AccessLevel.pro,
    UserTier.team: AccessLevel.pro,
}


def level_for(user: User | None) -> AccessLevel:
    if user is None:
        return AccessLevel.anonymous
    tier_level = _TIER_LEVELS.get(user.tier)
    if tier_level is not None:
        return tier_level
    return AccessLevel(AccessLevel.free + points.user_level(user))


def can_view(level: AccessLevel, min_level: AccessLevel) -> bool:
    """Gate for content tagged with a minimum level (e.g. pillar playbook entries)."""
    return level >= min_level


def _limit(content: ContentType, level: AccessLevel) -> int | None:
    return LIMITS[content][level]


def required_level(content: ContentType, position: int) -> AccessLevel:
    """Lowest level whose limit covers the item at 0-based ``position``."""
    for level in AccessLevel:
        cap = _limit(content, level)
        if cap is None or position < cap:
            return level
    return AccessLevel.max


@dataclass(frozen=True)
class Entitlements:
    level: AccessLevel
    bypass: bool = False

    def limit(self, content: ContentType) -> int | None:
        return None if self.bypass else _limit(content, self.level)

    def allows(self, content: ContentType, position: int) -> bool:
        cap = self.limit(content)
        return cap is None or position < cap

    def can_view(self, min_level: AccessLevel) -> bool:
        return self.bypass or can_view(self.level, min_level)

    def require(self, content: ContentType, position: int) -> None:
        """Raise UpgradeRequired unless the item at ``position`` is inside this caller's limit."""
        if not self.allows(content, position):
            raise UpgradeRequired(content, required_level(content, position), self.limit(content))


def entitlements_for(user: User | None) -> Entitlements:
    return Entitlements(level=level_for(user), bypass=bypasses_limits(user))


def can_upgrade_via_contribution(user: User | None) -> bool:
    return user is not None and level_for(user) == AccessLevel.free and not bypasses_limits(user)


# ── Question exposure ─────────────────────────────────────────────────────────

EXPOSURE_TABLES = frozenset(
    {"interview_questions", "interview_question_details", "oa_problems", "practice_problems"}
)

# Bucket = first 28 bits of md5("<table>:<id><salt>") mod 100; md5 rather than hashtext so the
# split is identical across Postgres versions and reproducible in Python.
_BUCKET_SQL = (
    "(('x' || substr(md5('{table}:' || ({id_expr})::text || :exposure_salt), 1, 7))"
    "::bit(28)::int % 100)"
)
# Salt baked into each bank's exposure_bucket column (filled by a trigger, migration 045). With
# any other EXPOSURE_SALT the predicates fall back to hashing every row with _BUCKET_SQL.
STORED_BUCKET_SALT = "hireready-v1"


def _clamp_percent(value: int) -> int:
    return max(0, min(100, int(value)))


def _exposure_settings() -> tuple[int, str]:
    settings = get_settings()
    return _clamp_percent(settings.exposed_question_percent), settings.exposure_salt


def _restricted_percent(percent: int) -> int:
    """Restricted-origin share, capped at the global share so its rows stay a subset."""
    return min(percent, _clamp_percent(get_settings().restricted_source_exposure_percent))


def exposure_bucket(table: str, row_id: object, salt: str) -> int:
    """Python twin of the SQL bucket, for tests and offline audits."""
    digest = hashlib.md5(f"{table}:{row_id}{salt}".encode()).hexdigest()
    return int(digest[:7], 16) % 100


def exposure_percent(table: str, origin: str | None = None) -> int:
    """Exposed share for a row of ``table`` with ``origin`` (practice_problems only)."""
    percent, _ = _exposure_settings()
    if table == "practice_problems" and origin in RESTRICTED_ORIGINS:
        return _restricted_percent(percent)
    return percent


def is_exposed(table: str, row_id: object, origin: str | None = None) -> bool:
    """Hash-bucket test only; the practice rewrite gate is applied in SQL."""
    _, salt = _exposure_settings()
    return exposure_bucket(table, row_id, salt) < exposure_percent(table, origin)


def sees_hidden_questions(user: User | None) -> bool:
    return bypasses_limits(user)


def _sibling_column(id_expr: str, column: str) -> str:
    """``p.id`` -> ``p.<column>``; an unqualified ``id`` -> ``<column>``."""
    prefix, dot, _ = id_expr.rpartition(".")
    return f"{prefix}.{column}" if dot else column


def _bucket_sql(table: str, id_expr: str, salt: str) -> str:
    if salt == STORED_BUCKET_SALT:
        return _sibling_column(id_expr, "exposure_bucket")
    return _BUCKET_SQL.format(table=table, id_expr=id_expr)


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def exposure_quota(group_size: int, percent: int) -> int:
    """Rows a category of ``group_size`` must expose: ceil(percent%), so any share > 0 shows 1+."""
    return -(-group_size * _clamp_percent(percent) // 100)


def exposed_ids(
    table: str,
    rows: Iterable[tuple[object, object]],
    salt: str,
    percent: int,
) -> set[str]:
    """Python twin of the member predicate for one origin class: ``rows`` are (id, category).

    Hash-exposed rows plus, per category, the lowest-bucket rows up to exposure_quota.
    """
    groups: dict[object, list[tuple[int, str]]] = {}
    for row_id, category in rows:
        groups.setdefault(category, []).append((exposure_bucket(table, row_id, salt), str(row_id)))
    exposed: set[str] = set()
    for members in groups.values():
        members.sort()
        quota = exposure_quota(len(members), percent)
        exposed.update(
            rid for rank, (bucket, rid) in enumerate(members) if bucket < percent or rank < quota
        )
    return exposed


# Category each bank is stratified by, and the rows members can ever see within it.
_CATEGORY_SQL: dict[str, str] = {
    "interview_questions": "lower(btrim(_xt.company))",
    "interview_question_details": "lower(btrim(_xt.company))",
    "oa_problems": "lower(btrim(_xt.company))",
    "practice_problems": "_xt.track_id",
}
_ELIGIBLE_SQL: dict[str, str] = {"interview_questions": "COALESCE(_xt.is_archived, false) = false"}

TOP_UP_REFRESH_SECONDS = 600
# (table, member_rules) -> ids exposed by the per-category top-up only; empty until the first
# refresh, in which case exposure_filter computes the top-up inline.
_top_ups: dict[tuple[str, bool], list[uuid.UUID]] = {}


def _member_rules(user: User | None, table: str) -> bool:
    """practice_problems origin share and rewrite gate (everyone but staff and pillar experts)."""
    return table == "practice_problems" and not has_role(user, Role.pillar_expert)


def _top_up_sql(table: str, member_rules: bool) -> str:
    """Rows outside the hash share that rank inside their category's exposure_quota.

    Rank is by the same hash bucket, so hash-exposed rows rank first and a top-up only adds the
    next lowest buckets of an under-filled category. The partition spans the eligible rows.
    """
    partition = _CATEGORY_SQL[table]
    bucket = _bucket_sql(table, "_xt.id", _exposure_settings()[1])
    eligible = _ELIGIBLE_SQL.get(table)
    pct = "CAST(:exposure_pct AS integer)"
    restricted = ""
    if member_rules:
        is_restricted = f"_xt.content_origin IN ({_sql_list(RESTRICTED_ORIGINS)})"
        restricted = f", {is_restricted} AS restricted"
        partition = f"{partition}, {is_restricted}"
        eligible = (
            f"(_xt.content_origin NOT IN ({_sql_list(THIRD_PARTY_ORIGINS)}) "
            "OR _xt.rewritten_at IS NOT NULL)"
        )
        pct = (
            "CASE WHEN _xr.restricted THEN CAST(:restricted_exposure_pct AS integer) "
            "ELSE CAST(:exposure_pct AS integer) END"
        )
    published = published_sql("_xt")
    where = f" WHERE {eligible} AND {published}" if eligible else f" WHERE {published}"
    return (
        f"SELECT _xr.id FROM (SELECT _xt.id, {bucket} AS bucket{restricted}, "
        f"row_number() OVER (PARTITION BY {partition} ORDER BY {bucket}, _xt.id) AS rn, "
        f"count(*) OVER (PARTITION BY {partition}) AS n FROM {table} _xt{where}) _xr "
        f"WHERE _xr.bucket >= {pct} AND _xr.rn <= ceil(_xr.n * {pct} / 100.0)"
    )


def _top_up_params(member_rules: bool) -> dict[str, object]:
    percent, salt = _exposure_settings()
    params: dict[str, object] = {"exposure_pct": percent}
    if salt != STORED_BUCKET_SALT:
        params["exposure_salt"] = salt
    if member_rules:
        params["restricted_exposure_pct"] = _restricted_percent(percent)
    return params


async def refresh_exposure_top_ups(db: AsyncSession) -> None:
    """Recompute every bank's top-up ids, so request queries skip the per-category window."""
    fresh: dict[tuple[str, bool], list[uuid.UUID]] = {}
    for table in sorted(EXPOSURE_TABLES):
        for member_rules in (False, True) if table == "practice_problems" else (False,):
            rows = await db.execute(
                text(_top_up_sql(table, member_rules)), _top_up_params(member_rules)
            )
            fresh[(table, member_rules)] = [row[0] for row in rows]
    _top_ups.clear()
    _top_ups.update(fresh)


async def keep_exposure_top_ups_fresh() -> None:
    from app import database

    while True:
        try:
            database._get_engine()
            assert database._AsyncSessionLocal is not None
            async with database._AsyncSessionLocal() as db:
                await refresh_exposure_top_ups(db)
        except Exception:
            logger.exception("Exposure top-up refresh failed; keeping the previous set")
        await asyncio.sleep(TOP_UP_REFRESH_SECONDS)


def exposure_filter(
    user: User | None, table: str, id_expr: str | None = None
) -> tuple[str, dict[str, object]]:
    """SQL predicate (and its bind params) keeping only published, exposed rows.

    Everyone gets the publication gate (approved rows only); staff then see every published
    row. For everyone else a row is exposed when its hash bucket is under the share, or when
    it ranks inside its category's exposure_quota (company for the interview and OA banks,
    track for practice). Hash-exposed rows never change; top-ups only move when a category's
    rows change.

    ``id_expr`` is the id column as written in the query (an alias such as ``p.id``). The
    review status, and for practice_problems the origin columns, are read from the same row
    alias.
    """
    if table not in EXPOSURE_TABLES:
        raise ValueError(f"no exposure policy for {table}")
    id_expr = id_expr or f"{table}.id"
    published = published_sql(id_expr.rpartition(".")[0] or None)
    if sees_hidden_questions(user):
        return published, {}
    member_rules = _member_rules(user, table)
    params = _top_up_params(member_rules)
    cached = _top_ups.get((table, member_rules))
    if cached is None:
        top_up = f"{id_expr} IN ({_top_up_sql(table, member_rules)})"
    else:
        key = f"exposure_top_up_{table}"
        params[key] = cached
        top_up = f"{id_expr} = ANY(CAST(:{key} AS uuid[]))"
    bucket = _bucket_sql(table, id_expr, _exposure_settings()[1])
    if not member_rules:
        return f"({published} AND ({bucket} < :exposure_pct OR {top_up}))", params
    origin = _sibling_column(id_expr, "content_origin")
    rewritten = _sibling_column(id_expr, "rewritten_at")
    # Casts pin the CASE result to integer; untyped binds there are resolved as text otherwise.
    return (
        f"({published} AND (({bucket} < CASE WHEN {origin} IN ({_sql_list(RESTRICTED_ORIGINS)}) "
        "THEN CAST(:restricted_exposure_pct AS integer) ELSE CAST(:exposure_pct AS integer) END "
        f"AND ({origin} NOT IN ({_sql_list(THIRD_PARTY_ORIGINS)}) OR {rewritten} IS NOT NULL)) "
        f"OR {top_up}))",
        params,
    )


def exposure_clause(user: User | None, table: str, id_expr: str | None = None) -> TextClause:
    """exposure_filter as a clause for ORM ``.where()``."""
    sql, params = exposure_filter(user, table, id_expr)
    return text(sql).bindparams(**params)


def view_key(user: User | None, table: str) -> tuple[bool, bool, int | None]:
    """What exposure_filter and the per-company window depend on for ``user`` (a cache key)."""
    return (
        sees_hidden_questions(user),
        _member_rules(user, table),
        entitlements_for(user).limit(ContentType.interview_questions),
    )


class UpgradeRequired(HTTPException):
    """403 whose body tells the client which level unlocks the item."""

    def __init__(self, content: ContentType, needed: AccessLevel, limit: int | None) -> None:
        super().__init__(status_code=403, detail="upgrade_required")
        self.content = content
        self.needed = needed
        self.limit = limit

    def body(self) -> dict:
        return {
            "detail": "upgrade_required",
            "required_level": self.needed.name,
            "content_type": self.content.value,
            "limit": self.limit,
        }


async def upgrade_required_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, UpgradeRequired)
    return JSONResponse(status_code=403, content=exc.body())


# content_unlocks.item_type for each content type that can be opened with points.
UNLOCK_ITEM_TYPES: dict[ContentType, str] = {
    ContentType.resumes: "resume",
    ContentType.interview_questions: "interview_question",
    ContentType.structured_question_details: "structured_question",
}


async def require_or_unlocked(
    db: AsyncSession,
    user: User | None,
    ent: Entitlements,
    content: ContentType,
    position: int,
    item_id: str,
) -> None:
    """Entitlements.require, except items the caller unlocked with points stay open."""
    if ent.allows(content, position):
        return
    if content in UNLOCK_ITEM_TYPES and await points.has_unlock(
        db, user, UNLOCK_ITEM_TYPES[content], item_id
    ):
        return
    ent.require(content, position)


def summary(user: User | None) -> dict:
    """Payload for GET /me/entitlements."""
    ent = entitlements_for(user)
    prog = points.progress(user)
    return {
        "level": ent.level.name,
        "tier": user.tier.value if user else None,
        "roles": role_summary(user),
        "bypass_limits": ent.bypass,
        "has_contributed": prog.level >= 1,
        "can_upgrade_via_contribution": can_upgrade_via_contribution(user),
        "points": {
            "balance": int(user.points_balance or 0) if user else 0,
            "lifetime": int(user.points_lifetime or 0) if user else 0,
            "level": prog.level,
            "level_name": prog.name,
            "next_level_name": prog.next_level_name,
            "points_to_next": prog.points_to_next,
            "unlock_cost": points.UNLOCK_COST,
        },
        "limits": {c.value: ent.limit(c) for c in ContentType},
        "limit_units": {c.value: unit for c, unit in LIMIT_UNITS.items()},
        "ladder": {
            level.name: {c.value: _limit(c, level) for c in ContentType} for level in AccessLevel
        },
    }


async def consume_daily_view(
    db: AsyncSession,
    user: User,
    ent: Entitlements,
    content: ContentType,
    content_id: str,
    today: date,
) -> None:
    """Count a distinct item view against today's quota; re-opening an item is free."""
    cap = ent.limit(content)
    if cap is None:
        return
    key = {"uid": str(user.id), "ctype": content.value, "cid": content_id, "day": today}
    seen = (
        await db.execute(
            text(
                "SELECT 1 FROM content_views WHERE user_id = :uid AND content_type = :ctype "
                "AND content_id = :cid AND viewed_on = :day"
            ),
            key,
        )
    ).first()
    if seen:
        return
    used = (
        await db.execute(
            text(
                "SELECT COUNT(*) FROM content_views WHERE user_id = :uid "
                "AND content_type = :ctype AND viewed_on = :day"
            ),
            key,
        )
    ).scalar() or 0
    if used >= cap:
        if await points.has_unlock(db, user, UNLOCK_ITEM_TYPES[content], content_id):
            return
        raise UpgradeRequired(content, required_level(content, used), cap)
    await db.execute(
        text(
            "INSERT INTO content_views (user_id, content_type, content_id, viewed_on) "
            "VALUES (:uid, :ctype, :cid, :day) ON CONFLICT DO NOTHING"
        ),
        key,
    )
    await db.commit()
