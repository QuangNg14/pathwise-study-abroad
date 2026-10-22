from datetime import UTC, datetime

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
)
from pydantic import BaseModel
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user
from app.database import get_db
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.invite_code import InviteCode
from app.models.user import User
from app.rate_limit import limiter
from app.schemas.user import UserProfileRead, UserProfileUpdate
from app.services import acquisition
from app.services.account_service import (
    CONFIRM_PHRASE,
    AccountDeletionService,
    send_deletion_confirmation,
)
from app.services.consents import ensure_signup_consents
from app.services.profile_service import ProfileService
from app.services.upload_validation import detect_resume, read_upload

router = APIRouter()

_ALLOWED_MIME_TYPES = {"application/pdf"}


class RedeemCodeRequest(BaseModel):
    code: str


class RedeemCodeResponse(BaseModel):
    message: str
    tier: str
    credits_remaining: int
    bonus_credits_granted: int


_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

_CONSENT_EXEMPT_FIELDS = frozenset({"onboarding_completed"})


async def _with_acquisition(db: AsyncSession, user: User, profile: object) -> UserProfileRead:
    read = UserProfileRead.model_validate(profile)
    read.acquisition_completed = await acquisition.has_response(db, user.id)
    return read


@router.get("", response_model=UserProfileRead)
async def get_profile(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileRead:
    service = ProfileService(db)
    profile = await service.get_or_create(user_id=user.id)
    return await _with_acquisition(db, user, profile)


@router.patch("", response_model=UserProfileRead)
async def update_profile(
    body: UserProfileUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileRead:
    service = ProfileService(db)
    # Onboarding may mark itself complete before consent; every other field is personal data.
    if body.model_fields_set - _CONSENT_EXEMPT_FIELDS:
        await ensure_signup_consents(db, user)
    profile = await service.update(user_id=user.id, data=body)
    return await _with_acquisition(db, user, profile)


@router.post("/redeem-code", response_model=RedeemCodeResponse)
async def redeem_invite_code(
    body: RedeemCodeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedeemCodeResponse:
    """
    Redeem a Pathwise (or other partner) invite code.

    - Upgrades user.tier to code.tier_to_grant
    - Grants code.bonus_credits and writes a CreditTransaction for audit
    - Sets user.invite_code_id (one code per user — prevents re-redemption)
    - Increments code.uses_count

    Returns 409 if the user has already redeemed a code.
    Returns 404 if the code is invalid, expired, inactive, or exhausted.
    """
    # ── Already redeemed? ────────────────────────────────────────────────────
    if user.invite_code_id is not None:
        raise HTTPException(
            status_code=409,
            detail="You have already redeemed an invite code. Each account can only redeem one code.",  # noqa: E501
        )

    # ── Look up code ─────────────────────────────────────────────────────────
    code_upper = body.code.strip().upper()
    result = await db.execute(select(InviteCode).where(InviteCode.code == code_upper))
    invite = result.scalar_one_or_none()

    if not invite or not invite.is_active:
        raise HTTPException(status_code=404, detail="Invalid or inactive invite code.")

    now = datetime.now(UTC)
    if invite.expires_at and invite.expires_at < now:
        raise HTTPException(status_code=410, detail="This invite code has expired.")

    if invite.max_uses > 0 and invite.uses_count >= invite.max_uses:
        raise HTTPException(
            status_code=410, detail="This invite code has reached its maximum uses."
        )

    # ── Apply: upgrade tier + grant credits ──────────────────────────────────
    bonus = invite.bonus_credits

    await db.execute(
        update(User)
        .where(User.id == user.id)
        .values(
            tier=invite.tier_to_grant,
            credits_remaining=User.credits_remaining + bonus,
            invite_code_id=invite.id,
        )
    )

    if bonus > 0:
        db.add(
            CreditTransaction(
                user_id=user.id,
                delta=bonus,
                action=CreditAction.invite_code_bonus,
                reference_id=str(invite.id),
            )
        )

    # ── Increment usage counter atomically ───────────────────────────────────
    await db.execute(
        text("UPDATE invite_codes SET uses_count = uses_count + 1 WHERE id = :id"),
        {"id": str(invite.id)},
    )

    await db.commit()
    await db.refresh(user)

    return RedeemCodeResponse(
        message=f"Welcome to Pathwise! Your account has been upgraded to {invite.tier_to_grant.value}.",  # noqa: E501
        tier=invite.tier_to_grant.value,
        credits_remaining=user.credits_remaining,
        bonus_credits_granted=bonus,
    )


@router.post("/extract", response_model=UserProfileRead)
@limiter.limit("5/minute")
async def extract_from_resume(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileRead:
    """
    Upload a PDF resume → silent AI extraction → hydrate UserProfile + return it.
    The frontend pre-fills the block editor from the returned profile.
    """
    if file.content_type not in _ALLOWED_MIME_TYPES:
        raise HTTPException(status_code=422, detail="Only PDF files are accepted")

    contents = await read_upload(file, _MAX_UPLOAD_BYTES)
    if detect_resume(contents).kind != "pdf":
        raise HTTPException(status_code=422, detail="Only PDF files are accepted")

    service = ProfileService(db)
    return await service.extract_from_pdf(user=user, pdf_bytes=contents)


class AccountDeletionRequest(BaseModel):
    """Body for account deletion. ``confirm`` must equal CONFIRM_PHRASE."""

    confirm: str


class AccountDeletionResponse(BaseModel):
    message: str
    deleted: dict


@router.delete("/account", response_model=AccountDeletionResponse)
async def delete_account(
    body: AccountDeletionRequest,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AccountDeletionResponse:
    """Permanently delete the signed-in user's account and all owned data.

    Required by Apple App Store Review Guideline 5.1.1(v) and Google Play's
    account-deletion policy. Irreversible: files, resumes, credit history, saved
    job searches, and the Clerk identity are all removed.
    """
    if body.confirm != CONFIRM_PHRASE:
        raise HTTPException(
            status_code=422,
            detail=f'Confirmation failed. Send {{"confirm": "{CONFIRM_PHRASE}"}} to proceed.',
        )

    address = user.email
    report = await AccountDeletionService(db).delete(user)
    # Starlette runs sync background tasks in a thread, after the response is sent.
    background.add_task(send_deletion_confirmation, address)
    return AccountDeletionResponse(
        message="Account and all associated data deleted.",
        deleted=report.to_dict(),
    )
