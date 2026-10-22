"""Caller-scoped endpoints: entitlements, consents and personal data export."""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from slowapi.util import get_remote_address
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.newsletter import send_confirmation_email
from app.auth.clerk import get_current_user, get_current_user_optional
from app.database import get_db
from app.models.consent import ConsentPurpose
from app.models.user import User
from app.rate_limit import limiter
from app.services import consents, entitlements, guardian
from app.services.newsletter import service as newsletter_service
from app.services.personal_data_export import collect_personal_data, stream_json
from app.services.storage import list_user_files

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/entitlements")
async def get_entitlements(user: User | None = Depends(get_current_user_optional)) -> dict:
    """Access level, roles and per-content limits; anonymous callers get the teaser limits."""
    return entitlements.summary(user)


# ── Consents ─────────────────────────────────────────────────────────────────


class ConsentGrantRequest(BaseModel):
    purposes: list[ConsentPurpose] = Field(..., min_length=1, max_length=4)


async def _consent_state(db: AsyncSession, user: User) -> dict:
    history = await consents.list_consents(db, user.id)
    active = {p.value: False for p in ConsentPurpose}
    for row in history:
        if row.granted and row.withdrawn_at is None:
            active[row.purpose] = True
    return {
        "policy_version": consents.POLICY_VERSION,
        "signup_required": [p.value for p in consents.SIGNUP_REQUIRED],
        "active": active,
        "history": [
            {
                "id": str(row.id),
                "purpose": row.purpose,
                "policy_version": row.policy_version,
                "granted_at": row.granted_at,
                "withdrawn_at": row.withdrawn_at,
            }
            for row in history
        ],
    }


@router.get("/consents")
async def get_consents(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    return await _consent_state(db, user)


@router.post("/consents")
@limiter.limit("20/minute")
async def grant_consents(
    request: Request,
    body: ConsentGrantRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Record explicit grants with evidence (policy version, time, hashed IP, user agent)."""
    ip = get_remote_address(request)
    user_agent = request.headers.get("user-agent")
    newsletter_outcome = None
    for purpose in dict.fromkeys(body.purposes):
        _, created = await consents.grant(db, user.id, purpose, ip=ip, user_agent=user_agent)
        if purpose == ConsentPurpose.marketing_email and created and user.email:
            # Marketing consent is not proof of inbox control; the double opt-in still runs.
            newsletter_outcome = await newsletter_service.subscribe(
                db, email=user.email, source="account_consent", user_id=user.id
            )
    await db.commit()

    if newsletter_outcome is not None and newsletter_outcome.should_send:
        await send_confirmation_email(user.email, newsletter_outcome.subscriber)

    return await _consent_state(db, user)


@router.delete("/consents/{purpose}")
@limiter.limit("20/minute")
async def withdraw_consent(
    request: Request,
    purpose: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        parsed = ConsentPurpose(purpose)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Unknown consent purpose.") from exc
    await consents.withdraw(db, user.id, parsed)
    if parsed == ConsentPurpose.marketing_email and user.email:
        await newsletter_service.unsubscribe_by_email(db, user.email)
    if parsed == ConsentPurpose.guardian_link:
        await guardian.withdraw_all_links(db, user)
    await db.commit()
    return await _consent_state(db, user)


# ── Personal data export ─────────────────────────────────────────────────────


@router.get("/export")
@limiter.limit("3/hour")
async def export_personal_data(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Download every personal record we hold for the caller as one JSON file."""
    data = await collect_personal_data(db, user.id, user.email)
    # Uploaded files as short-lived signed links; null (not []) when storage is unreachable.
    try:
        data["files"] = await run_in_threadpool(list_user_files, user.id)
    except Exception:
        logger.warning("Personal data export: listing stored files failed", exc_info=True)
        data["files"] = None
    filename = f"pathwise-prep-export-{datetime.now(UTC):%Y%m%d}.json"
    return StreamingResponse(
        stream_json(data),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
