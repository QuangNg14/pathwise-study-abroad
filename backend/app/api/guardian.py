"""Guardian links for minors: guardian invite, student confirmation, withdrawal, read-only view.

POST /guardian/invite                         guardian (an adult) creates a one-time code
POST /guardian/accept                         student confirms the link with the code
POST /guardian/links/{id}/withdraw            either party; deletes a minor's journey data
GET  /guardian/links                          links where the caller is guardian or student
GET  /guardian/students/{id}/overview         guardian's read-only counts and deadlines

Both parties' guardian_link consents are recorded with evidence. The code is shown once and
only its sha256 is stored; it expires after 7 days.
"""

import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from slowapi.util import get_remote_address
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user
from app.database import get_db
from app.models.user import User
from app.rate_limit import limiter
from app.services import guardian
from app.services.features import require_pillar

router = APIRouter(
    prefix="/guardian", tags=["guardian"], dependencies=[Depends(require_pillar("undergrad"))]
)


class PermissionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view_progress: bool = True
    view_deadlines: bool = True


class InviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Attestation for guardians without a birth year on their own journey profile.
    confirm_adult: bool = False
    permissions: PermissionsIn | None = None


class AcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=4, max_length=40)


@router.post("/invite", status_code=201)
@limiter.limit("10/hour")
async def create_invite(
    request: Request,
    response: Response,
    body: InviteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    link, code = await guardian.create_invite(
        db,
        user,
        confirm_adult=body.confirm_adult,
        permissions=body.permissions.model_dump() if body.permissions else None,
        ip=get_remote_address(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {
        "id": str(link.id),
        "code": code,
        "expires_at": link.invite_expires_at,
        "permissions": link.permissions,
    }


@router.post("/accept")
@limiter.limit("10/minute")
async def accept_invite(
    request: Request,
    body: AcceptRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    link = await guardian.accept_invite(
        db,
        user,
        body.code,
        ip=get_remote_address(request),
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return {
        "id": str(link.id),
        "status": link.status,
        "verified_method": link.verified_method,
        "verified_at": link.verified_at,
        "permissions": link.permissions,
    }


@router.post("/links/{link_id}/withdraw")
@limiter.limit("20/minute")
async def withdraw_link(
    request: Request,
    link_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    link = await guardian.withdraw_link(db, user, link_id)
    await db.commit()
    return {"id": str(link.id), "status": link.status, "withdrawn_at": link.withdrawn_at}


@router.get("/links")
async def list_links(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    return {"items": await guardian.list_links(db, user)}


@router.get("/students/{student_id}/overview")
async def student_overview(
    student_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await guardian.student_overview(db, user, student_id)
