"""
Learning API: tracks, modules, lessons, progress and course entitlements.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.feedback import strip_control_chars
from app.auth.clerk import get_current_user, require_role
from app.database import get_db
from app.models.journey import CourseEntitlement
from app.models.learning import LearningTrack
from app.models.user import User
from app.models.user_role import Role
from app.rate_limit import limiter
from app.schemas.learning import (
    LearningLessonRead,
    LearningModuleRead,
    LearningTrackRead,
    UserProgressSummary,
)
from app.services import course_entitlements
from app.services.learning_service import CourseTrackDetailRead, LearningService

router = APIRouter()

_require_admin = require_role(Role.admin)


@router.get("/tracks", response_model=list[LearningTrackRead])
async def list_tracks(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await LearningService(db).list_tracks(user)


@router.get("/tracks/{slug}", response_model=CourseTrackDetailRead)
async def get_track(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    track = await LearningService(db).get_track(slug, user)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    return track


@router.get("/modules/{slug}", response_model=LearningModuleRead)
async def get_module(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mod = await LearningService(db).get_module(slug, user)
    if not mod:
        raise HTTPException(status_code=404, detail="Module not found")
    return mod


@router.get("/lessons/{slug}", response_model=LearningLessonRead)
async def get_lesson(
    slug: str,
    module_slug: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single lesson by slug."""
    lesson = await LearningService(db).get_lesson(slug, user, module_slug)
    if not lesson:
        raise HTTPException(status_code=404, detail="Lesson not found")
    return lesson


@router.post("/lessons/{slug}/complete")
async def complete_lesson(
    slug: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await LearningService(db).complete_lesson(slug, user)
    return {"status": "ok"}


@router.get("/progress", response_model=UserProgressSummary)
async def get_progress(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await LearningService(db).get_progress(user)


# ── Course entitlements ─────────────────────────────────────────────────────


class MyEntitlementRead(BaseModel):
    id: uuid.UUID
    sku: str
    scope: str
    starts_at: datetime
    expires_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class EntitlementRead(MyEntitlementRead):
    user_id: uuid.UUID
    included_credits: int
    payment_ref: str | None
    granted_by: uuid.UUID | None
    revoked_at: datetime | None
    created_at: datetime | None = None
    active: bool = False


class EntitlementGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_email: str = Field(min_length=3, max_length=320)
    sku: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    scope: str = Field(
        min_length=3,
        max_length=100,
        pattern=r"^(track|cohort|review_pack):[a-z0-9][a-z0-9_-]*$",
    )
    expires_at: datetime | None = None
    included_credits: int = Field(default=0, ge=0, le=5000)
    payment_ref: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("user_email", "payment_ref")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        return strip_control_chars(value).strip() if value is not None else None

    @field_validator("expires_at")
    @classmethod
    def _future(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        if value <= datetime.now(UTC):
            raise ValueError("expires_at must be in the future")
        return value


class EntitlementGrantResult(BaseModel):
    created: bool
    entitlement: EntitlementRead


def _read(entitlement: CourseEntitlement) -> EntitlementRead:
    read = EntitlementRead.model_validate(entitlement)
    read.active = course_entitlements.is_active(entitlement)
    return read


async def _user_by_email(db: AsyncSession, email: str) -> User:
    user = (
        await db.execute(select(User).where(func.lower(User.email) == email.strip().lower()))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.get("/me/entitlements", response_model=list[MyEntitlementRead])
async def my_entitlements(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The caller's active course passes, cohorts and review packs."""
    return await course_entitlements.active_entitlements(db, user)


@router.post("/admin/entitlements", response_model=EntitlementGrantResult)
@limiter.limit("30/minute")
async def grant_entitlement(
    request: Request,
    body: EntitlementGrant,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Grant a course pass, cohort or review pack; idempotent per payment_ref."""
    target = await _user_by_email(db, body.user_email)
    if body.scope.startswith("track:"):
        slug = body.scope.split(":", 1)[1]
        track_id = (
            await db.execute(select(LearningTrack.id).where(LearningTrack.slug == slug))
        ).scalar_one_or_none()
        if track_id is None:
            raise HTTPException(status_code=422, detail=f"Unknown track {slug!r}")
    entitlement, created = await course_entitlements.grant(
        db,
        granted_by=admin,
        user=target,
        sku=body.sku,
        scope=body.scope,
        expires_at=body.expires_at,
        included_credits=body.included_credits,
        payment_ref=body.payment_ref,
    )
    return EntitlementGrantResult(created=created, entitlement=_read(entitlement))


@router.post("/admin/entitlements/{entitlement_id}/revoke", response_model=EntitlementRead)
@limiter.limit("30/minute")
async def revoke_entitlement(
    request: Request,
    entitlement_id: uuid.UUID,
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Revoke (for example after a refund); idempotent. Granted credits are not reversed."""
    return _read(await course_entitlements.revoke(db, entitlement_id))


@router.get("/admin/entitlements", response_model=list[EntitlementRead])
async def list_entitlements(
    user_email: str = Query(min_length=3, max_length=320),
    admin: User = Depends(_require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Every entitlement of one user, including expired and revoked ones."""
    target = await _user_by_email(db, user_email)
    return [_read(e) for e in await course_entitlements.user_entitlements(db, target.id)]
