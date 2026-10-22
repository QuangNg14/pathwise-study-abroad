"""Public study-abroad catalog: institutions, programs, scholarships and the deadline calendar.

Only human-verified rows (verified_at set) are served.

GET  /catalog/scholarships                 filters: country, level, field, coverage, upcoming
GET  /catalog/programs                     filters: level, field, country
GET  /catalog/institutions                 search: q, country
GET  /catalog/calendar                     merged upcoming dated items with sources
GET  /catalog/calendar.ics                 public .ics feed; ?token= returns a user's private feed

Admins:
GET  /catalog/admin/pending                unverified or flagged rows
POST /catalog/admin/{kind}/{row_id}/verify | /unverify
"""

import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import require_role
from app.database import get_db
from app.models.user_role import Role
from app.rate_limit import limiter
from app.services import catalog as svc
from app.services import journey as journey_svc
from app.services.features import pillar_state
from app.services.ics import build_calendar

router = APIRouter(prefix="/catalog", tags=["catalog"])
require_admin_role = require_role(Role.admin)

Level = Literal["bachelor", "master", "phd"]
Coverage = Literal["full", "tuition", "stipend", "partial"]
COUNTRY_PATTERN = r"^[A-Za-z]{2}$"
PUBLIC_CACHE = "public, max-age=300"
ICS_PAST_DAYS = 30
ICS_FUTURE_DAYS = 400
ICS_NAME = "Pathwise Prep: học bổng và hạn nộp"


def _country(value: str | None) -> str | None:
    return value.upper() if value else None


@router.get("/scholarships")
@limiter.limit("60/minute")
async def list_scholarships(
    request: Request,
    response: Response,
    country: str | None = Query(None, pattern=COUNTRY_PATTERN),
    level: Level | None = None,
    field: str | None = Query(None, min_length=1, max_length=80),
    coverage: Coverage | None = None,
    upcoming: bool = False,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = svc.scholarships_query(
        country=_country(country),
        level=level,
        field=field,
        coverage=coverage,
        upcoming_from=date.today() if upcoming else None,
    )
    result = await db.execute(stmt.limit(limit).offset(offset))
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return {"items": [svc.scholarship_out(r) for r in result.scalars().all()]}


@router.get("/programs")
@limiter.limit("60/minute")
async def list_programs(
    request: Request,
    response: Response,
    level: Level | None = None,
    field: str | None = Query(None, min_length=1, max_length=80),
    country: str | None = Query(None, pattern=COUNTRY_PATTERN),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = svc.programs_query(level=level, field=field, country=_country(country))
    result = await db.execute(stmt.limit(limit).offset(offset))
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return {"items": [svc.program_out(p, i) for p, i in result.tuples().all()]}


@router.get("/institutions")
@limiter.limit("60/minute")
async def list_institutions(
    request: Request,
    response: Response,
    q: str | None = Query(None, min_length=2, max_length=100),
    country: str | None = Query(None, pattern=COUNTRY_PATTERN),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = svc.institutions_query(q=q, country=_country(country))
    result = await db.execute(stmt.limit(limit).offset(offset))
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return {"items": [svc.institution_out(r) for r in result.scalars().all()]}


@router.get("/calendar")
@limiter.limit("60/minute")
async def calendar(
    request: Request,
    response: Response,
    days: int = Query(365, ge=1, le=730),
    db: AsyncSession = Depends(get_db),
) -> dict:
    today = date.today()
    items = await svc.load_calendar(db, today, today + timedelta(days=days))
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return {"items": [i.out() for i in items]}


@router.get("/calendar.ics")
@limiter.limit("30/minute")
async def calendar_ics(
    request: Request, token: str | None = None, db: AsyncSession = Depends(get_db)
) -> Response:
    """The public feed, or with ?token= the owner's shortlist and saved scholarships."""
    today = date.today()
    start, end = today - timedelta(days=ICS_PAST_DAYS), today + timedelta(days=ICS_FUTURE_DAYS)
    if token is None:
        items = await svc.load_calendar(db, start, end)
        cache = "public, max-age=3600"
    else:
        if pillar_state("journey") == "off":
            raise HTTPException(404, "Not found")
        profile = await journey_svc.profile_for_calendar_token(db, token)
        if profile is None:
            raise HTTPException(404, "Not found")
        items = await svc.load_user_calendar(db, profile.user_id, start, end)
        cache = "private, no-store"
    return Response(
        content=build_calendar(svc.ics_events(items), ICS_NAME),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Cache-Control": cache,
            "Content-Disposition": 'inline; filename="pathwise-deadlines.ics"',
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/admin/pending", dependencies=[Depends(require_admin_role)])
async def admin_pending(db: AsyncSession = Depends(get_db)) -> dict:
    return {"items": await svc.pending(db)}


async def _set_verified(
    db: AsyncSession, kind: svc.CatalogKind, row_id: uuid.UUID, verified: bool
) -> dict:
    out = await svc.set_verified(db, kind, row_id, verified)
    if out is None:
        raise HTTPException(404, "Not found")
    return out


@router.post("/admin/{kind}/{row_id}/verify", dependencies=[Depends(require_admin_role)])
@limiter.limit("60/minute")
async def admin_verify(
    request: Request,
    kind: svc.CatalogKind,
    row_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _set_verified(db, kind, row_id, True)


@router.post("/admin/{kind}/{row_id}/unverify", dependencies=[Depends(require_admin_role)])
@limiter.limit("60/minute")
async def admin_unverify(
    request: Request,
    kind: svc.CatalogKind,
    row_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _set_verified(db, kind, row_id, False)
