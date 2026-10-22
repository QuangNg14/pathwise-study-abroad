"""Undergrad admissions studio: activity list, honors and school-list builder.

GET    /admissions/status                   minors gate, consent state and Common App limits
GET    /admissions/activities               the caller's activities in order
POST   /admissions/activities               add one (Common App max 10)
PATCH  /admissions/activities/order         reorder (every one of the caller's ids, once)
PUT    /admissions/activities/{id}          replace one
DELETE /admissions/activities/{id}
GET    /admissions/honors                   the caller's honors in order
POST   /admissions/honors                   add one (Common App max 5)
PUT    /admissions/honors/{id}
DELETE /admissions/honors/{id}
POST   /admissions/school-list/suggest      rule-based reach/target/likely bands

Every POST/PUT/PATCH runs the minors gate (birth year first; minors need an active guardian
link and are refused while settings.allow_minors is False) and needs the journey_profile
consent. DELETE is never gated: a user can always remove their own data.
"""

import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models.admissions import Activity, Honor
from app.models.consent import ConsentPurpose
from app.models.user import User
from app.rate_limit import limiter
from app.schemas.admissions import ActivityIn, ActivityOrder, HonorIn, SchoolListRequest
from app.services import admissions, guardian
from app.services.consents import active_consent
from app.services.features import require_pillar

router = APIRouter(
    prefix="/admissions", tags=["admissions"], dependencies=[Depends(require_pillar("undergrad"))]
)


@router.get("/status")
async def admissions_status(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    status = await guardian.minor_status(db, user)
    allow_minors = get_settings().allow_minors
    consent = await active_consent(db, user.id, ConsentPurpose.journey_profile) is not None
    reason = guardian.collection_block_reason(status, allow_minors)
    if reason is None and not consent:
        reason = "journey_consent_required"
    return {
        "minor_status": status,
        "allow_minors": allow_minors,
        "journey_consent": consent,
        "can_write": reason is None,
        "blocked_reason": reason,
        "limits": admissions.LIMITS,
        "categories": [c.value for c in admissions.ActivityCategory],
        "grade_levels": list(admissions.GRADE_LEVELS),
    }


# ── Activities ───────────────────────────────────────────────────────────────


@router.get("/activities")
async def list_activities(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    rows = await admissions.list_rows(db, Activity, user.id)
    return {
        "items": [admissions.activity_out(r) for r in rows],
        "limit": admissions.MAX_ACTIVITIES,
    }


@router.post("/activities", status_code=201)
@limiter.limit("30/minute")
async def create_activity(
    request: Request,
    body: ActivityIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await admissions.ensure_can_write(db, user)
    row = await admissions.create_activity(db, user.id, body.model_dump(mode="json"))
    await db.commit()
    await db.refresh(row)
    return admissions.activity_out(row)


@router.patch("/activities/order")
@limiter.limit("30/minute")
async def reorder_activities(
    request: Request,
    body: ActivityOrder,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await admissions.ensure_can_write(db, user)
    rows = await admissions.reorder_activities(db, user.id, body.ids)
    await db.commit()
    return {"items": [{"id": str(r.id), "position": r.position} for r in rows]}


@router.put("/activities/{activity_id}")
@limiter.limit("30/minute")
async def update_activity(
    request: Request,
    activity_id: uuid.UUID,
    body: ActivityIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await admissions.ensure_can_write(db, user)
    row = await admissions.get_owned(db, Activity, user.id, activity_id)
    await admissions.update_row(db, row, body.model_dump(mode="json"))
    await db.commit()
    await db.refresh(row)
    return admissions.activity_out(row)


@router.delete("/activities/{activity_id}", status_code=204)
@limiter.limit("30/minute")
async def delete_activity(
    request: Request,
    activity_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await admissions.get_owned(db, Activity, user.id, activity_id)
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


# ── Honors ───────────────────────────────────────────────────────────────────


@router.get("/honors")
async def list_honors(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    rows = await admissions.list_rows(db, Honor, user.id)
    return {"items": [admissions.honor_out(r) for r in rows], "limit": admissions.MAX_HONORS}


@router.post("/honors", status_code=201)
@limiter.limit("30/minute")
async def create_honor(
    request: Request,
    body: HonorIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await admissions.ensure_can_write(db, user)
    row = await admissions.create_honor(db, user.id, body.model_dump(mode="json"))
    await db.commit()
    await db.refresh(row)
    return admissions.honor_out(row)


@router.put("/honors/{honor_id}")
@limiter.limit("30/minute")
async def update_honor(
    request: Request,
    honor_id: uuid.UUID,
    body: HonorIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await admissions.ensure_can_write(db, user)
    row = await admissions.get_owned(db, Honor, user.id, honor_id)
    await admissions.update_row(db, row, body.model_dump(mode="json"))
    await db.commit()
    await db.refresh(row)
    return admissions.honor_out(row)


@router.delete("/honors/{honor_id}", status_code=204)
@limiter.limit("30/minute")
async def delete_honor(
    request: Request,
    honor_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await admissions.get_owned(db, Honor, user.id, honor_id)
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


# ── School list ──────────────────────────────────────────────────────────────


@router.post("/school-list/suggest")
@limiter.limit("10/minute")
async def suggest_school_list(
    request: Request,
    body: SchoolListRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await admissions.ensure_can_write(db, user)
    scores = body.test_scores.model_dump() if body.test_scores else {}
    applicant = admissions.Applicant(
        gpa_band=body.gpa_band,
        budget_band=body.budget_band,
        scores=admissions.ExamScores(**scores),
        intended_fields=tuple(dict.fromkeys(f.lower() for f in body.intended_fields)),
    )
    result = await admissions.suggest_school_list(
        db,
        applicant,
        countries=tuple(dict.fromkeys(body.countries)),
        institution_ids=tuple(body.institution_ids or ()),
    )
    await db.commit()
    return result
