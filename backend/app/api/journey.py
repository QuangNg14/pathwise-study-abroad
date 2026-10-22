"""Study-abroad journey: goal profile, stage checklist, public waitlist.

GET  /journey/features                     which study-abroad pillars are open to the caller
POST /journey/waitlist                     public per-pillar waitlist (adults; parents for minors)
GET  /journey/admin/waitlist/summary       admin: signups per pillar and role

Behind the "journey" pillar gate (signed in):
GET  /journey/profile                      the caller's profile and consent state
PUT  /journey/profile                      birth year first; minors keep only birth_year
GET  /journey/plan                         stage checklist, next 3 actions, upcoming deadlines
POST /journey/plan/steps/{key}             mark a checklist step done or not done
POST /journey/calendar-token               new private .ics feed token (shown once)
"""

from datetime import date

from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user_optional, require_role
from app.database import get_db
from app.models.journey import JourneyProfile
from app.models.user import User
from app.models.user_role import Role
from app.rate_limit import limiter
from app.schemas.journey import JourneyProfileIn, StepUpdate, WaitlistIn
from app.services import journey as svc
from app.services.features import enabled_pillars, require_pillar
from app.utils.client_ip import client_ip

router = APIRouter(prefix="/journey", tags=["journey"])

journey_user = require_pillar("journey")
gated = APIRouter(dependencies=[Depends(journey_user)])

STEP_KEY_PATTERN = r"^[a-z_]+\.[a-z0-9_]+$"


class WaitlistAccepted(BaseModel):
    status: str = "ok"


def _ip_key(request: Request) -> str:
    # Per IP even for signed-in callers, so rotating accounts cannot widen the bucket.
    return f"ip:{client_ip(request)}"


@router.get("/features")
async def journey_features(user: User | None = Depends(get_current_user_optional)) -> dict:
    return {"pillars": enabled_pillars(user)}


@router.post("/waitlist", status_code=202, response_model=WaitlistAccepted)
@limiter.limit("5/minute;20/hour", key_func=_ip_key)
async def join_waitlist(
    request: Request,
    body: WaitlistIn,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_current_user_optional),
) -> WaitlistAccepted:
    """Same 202 for a new, repeated or honeypot signup, so the endpoint reveals nothing."""
    if not body.website:
        await svc.add_to_waitlist(db, body, user)
    return WaitlistAccepted()


@router.get("/admin/waitlist/summary", dependencies=[Depends(require_role(Role.admin))])
async def waitlist_summary(db: AsyncSession = Depends(get_db)) -> dict:
    return await svc.waitlist_summary(db)


@gated.get("/profile")
async def get_profile(
    user: User = Depends(journey_user), db: AsyncSession = Depends(get_db)
) -> dict:
    row = await db.get(JourneyProfile, user.id)
    return {
        "profile": svc.profile_out(row) if row is not None else None,
        "consent": await svc.has_consent(db, user.id),
        "minors_allowed": svc.minors_allowed(),
    }


@gated.put("/profile")
@limiter.limit("20/minute")
async def put_profile(
    request: Request,
    body: JourneyProfileIn,
    user: User = Depends(journey_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await svc.save_profile(
        db,
        user,
        body,
        today=date.today(),
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    return {
        "profile": svc.profile_out(row),
        "consent": not svc.blocked_minor(row),
        "minors_allowed": svc.minors_allowed(),
    }


@gated.get("/plan")
async def get_plan(user: User = Depends(journey_user), db: AsyncSession = Depends(get_db)) -> dict:
    return await svc.build_plan(db, user, date.today())


@gated.post("/plan/steps/{key}")
@limiter.limit("60/minute")
async def update_step(
    request: Request,
    body: StepUpdate,
    key: str = Path(max_length=60, pattern=STEP_KEY_PATTERN),
    user: User = Depends(journey_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return {"completed_steps": await svc.set_step(db, user, key, body.done)}


@gated.post("/calendar-token")
@limiter.limit("10/hour")
async def create_calendar_token(
    request: Request, user: User = Depends(journey_user), db: AsyncSession = Depends(get_db)
) -> dict:
    token = await svc.issue_calendar_token(db, user)
    return {"token": token, "path": f"/catalog/calendar.ics?token={token}"}


router.include_router(gated)
