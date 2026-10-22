"""Minors gate and guardian links for study-abroad journey data.

Age is asked first: until the journey profile has a birth year nothing else is collected.
A minor's journey data is processed only while a verified guardian link is active (both the
guardian's and the student's ``guardian_link`` consents still in force), and not at all while
``settings.allow_minors`` is False (adults-only release until the minors DPIA).

Withdrawal by either party stops processing at once and deletes the minor's study-abroad
data: admissions studio rows (activities, honors), application workspace rows (shortlist,
documents with their versions, authorship log and reviews, recommenders, aid offers) and
research rows (advisor watchlist with outreach drafts, citation checks). The journey profile
keeps only birth_year and is_minor so the gate keeps blocking.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import Depends, HTTPException, Request
from sqlalchemy import Select, and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from app.auth.clerk import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models.admissions import Activity, Honor
from app.models.applications import (
    AidOffer,
    ApplicationDocument,
    Recommender,
    ShortlistItem,
)
from app.models.catalog import Institution, Program
from app.models.consent import ConsentPurpose, UserConsent
from app.models.journey import GuardianLink, JourneyProfile
from app.models.research import AdvisorWatchlist, CitationCheck
from app.models.user import User
from app.services import consents

MinorStatus = Literal["adult", "minor_blocked", "minor_linked", "unknown"]

ADULT_AGE = 18
JOURNEY_CONSENT_REQUIRED = "journey_profile_consent_required"
INVITE_TTL = timedelta(days=7)
DEFAULT_PERMISSIONS: dict[str, bool] = {"view_progress": True, "view_deadlines": True}
OVERVIEW_DEADLINE_LIMIT = 10

# No 0/O or 1/I so a code read aloud or copied by hand stays unambiguous; 12 chars ~ 60 bits.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 12


def _now() -> datetime:
    return datetime.now(UTC)


def is_minor(profile: JourneyProfile | None, today: date | None = None) -> bool | None:
    """None while the birth year is unknown. Only the year is collected, so the profile's
    is_minor flag decides the year a user turns 18; it can only make the answer stricter."""
    if profile is None or profile.birth_year is None:
        return None
    year = (today or _now().date()).year
    return bool(profile.is_minor) or year - profile.birth_year < ADULT_AGE


def collection_block_reason(status: MinorStatus, allow_minors: bool) -> str | None:
    if status == "unknown":
        return "birth_year_required"
    if status == "minor_blocked":
        return "minor_blocked"
    if status == "minor_linked" and not allow_minors:
        return "adults_only"
    return None


async def _profile(db: AsyncSession, user_id: uuid.UUID) -> JourneyProfile | None:
    result = await db.execute(select(JourneyProfile).where(JourneyProfile.user_id == user_id))
    return result.scalar_one_or_none()


def _active_links() -> Select:
    """Active, verified links whose guardian and student consents are both still granted, so a
    withdrawal through DELETE /me/consents also stops processing."""
    guardian_consent = aliased(UserConsent)
    student_consent = aliased(UserConsent)
    return (
        select(GuardianLink)
        .join(guardian_consent, guardian_consent.id == GuardianLink.guardian_consent_id)
        .join(student_consent, student_consent.id == GuardianLink.student_consent_id)
        .where(
            GuardianLink.status == "active",
            GuardianLink.verified_at.is_not(None),
            guardian_consent.withdrawn_at.is_(None),
            student_consent.withdrawn_at.is_(None),
        )
    )


async def has_active_link(db: AsyncSession, student_id: uuid.UUID) -> bool:
    stmt = _active_links().where(GuardianLink.student_user_id == student_id).limit(1)
    return (await db.execute(stmt)).scalars().first() is not None


async def minor_status(db: AsyncSession, user: User) -> MinorStatus:
    minor = is_minor(await _profile(db, user.id))
    if minor is None:
        return "unknown"
    if not minor:
        return "adult"
    return "minor_linked" if await has_active_link(db, user.id) else "minor_blocked"


async def require_collection_allowed(db: AsyncSession, user: User) -> MinorStatus:
    """403 unless the caller's journey data may be collected (see collection_block_reason)."""
    status = await minor_status(db, user)
    reason = collection_block_reason(status, get_settings().allow_minors)
    if reason:
        raise HTTPException(status_code=403, detail=reason)
    return status


async def collection_gate(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Router dependency for student data: writes need a known adult age (age is asked first)
    and an active journey_profile consent, so withdrawing it stops new collection. Reads and
    deletes stay open so users can always see and erase what they stored."""
    if request.method in ("POST", "PUT", "PATCH"):
        await require_collection_allowed(db, user)
        if await consents.active_consent(db, user.id, ConsentPurpose.journey_profile) is None:
            raise HTTPException(status_code=403, detail=JOURNEY_CONSENT_REQUIRED)


# ── Invite codes ─────────────────────────────────────────────────────────────


def generate_invite_code() -> str:
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
    return "-".join(raw[i : i + 4] for i in range(0, _CODE_LENGTH, 4))


def normalize_invite_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isascii() and ch.isalnum())


def hash_invite_code(code: str) -> str:
    return hashlib.sha256(normalize_invite_code(code).encode()).hexdigest()


def _permissions(link: GuardianLink) -> dict[str, bool]:
    stored = link.permissions or {}
    return {key: bool(stored.get(key, default)) for key, default in DEFAULT_PERMISSIONS.items()}


async def create_invite(
    db: AsyncSession,
    guardian: User,
    *,
    confirm_adult: bool,
    permissions: dict[str, bool] | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[GuardianLink, str]:
    """Pending link plus the one-time code; only its sha256 is stored."""
    minor = is_minor(await _profile(db, guardian.id))
    if minor:
        raise HTTPException(status_code=403, detail="guardian_must_be_adult")
    if minor is None and not confirm_adult:
        raise HTTPException(status_code=403, detail="adult_confirmation_required")
    consent, _ = await consents.grant(
        db, guardian.id, ConsentPurpose.guardian_link, ip=ip, user_agent=user_agent
    )
    code = generate_invite_code()
    link = GuardianLink(
        guardian_user_id=guardian.id,
        invite_code_hash=hash_invite_code(code),
        invite_expires_at=_now() + INVITE_TTL,
        permissions={**DEFAULT_PERMISSIONS, **(permissions or {})},
        guardian_consent_id=consent.id,
        status="pending",
    )
    db.add(link)
    await db.flush()
    return link, code


async def accept_invite(
    db: AsyncSession,
    student: User,
    code: str,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> GuardianLink:
    normalized = normalize_invite_code(code)
    if len(normalized) != _CODE_LENGTH:
        raise HTTPException(status_code=404, detail="invite_not_found")
    result = await db.execute(
        select(GuardianLink)
        .where(
            GuardianLink.invite_code_hash == hash_invite_code(normalized),
            GuardianLink.status == "pending",
        )
        .with_for_update()
    )
    link = result.scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="invite_not_found")
    if link.invite_expires_at is None or link.invite_expires_at <= _now():
        raise HTTPException(status_code=410, detail="invite_expired")
    if link.guardian_user_id == student.id:
        raise HTTPException(status_code=400, detail="self_link")
    duplicate = await db.execute(
        select(GuardianLink.id)
        .where(
            GuardianLink.guardian_user_id == link.guardian_user_id,
            GuardianLink.student_user_id == student.id,
            GuardianLink.status == "active",
        )
        .limit(1)
    )
    if duplicate.first() is not None:
        raise HTTPException(status_code=409, detail="already_linked")
    consent, _ = await consents.grant(
        db, student.id, ConsentPurpose.guardian_link, ip=ip, user_agent=user_agent
    )
    now = _now()
    link.student_user_id = student.id
    link.student_consent_id = consent.id
    link.verified_method = "invite_code"
    link.verified_at = now
    link.status = "active"
    link.invite_code_hash = None
    await db.flush()
    return link


# ── Withdrawal ───────────────────────────────────────────────────────────────


async def purge_minor_journey_data(db: AsyncSession, student_id: uuid.UUID) -> None:
    # Child rows (versions, authorship, reviews, comments, offer lines, outreach drafts) cascade.
    for model in (
        Activity,
        Honor,
        ShortlistItem,
        ApplicationDocument,
        Recommender,
        AidOffer,
        AdvisorWatchlist,
        CitationCheck,
    ):
        await db.execute(delete(model).where(model.user_id == student_id))
    await db.execute(
        update(JourneyProfile)
        .where(JourneyProfile.user_id == student_id)
        .values(
            goal=None,
            stage=None,
            target_countries=[],
            intake_term=None,
            fields=[],
            budget_band=None,
            completed_steps=[],
            calendar_token_hash=None,
        )
    )


async def _has_open_link(db: AsyncSession, user_id: uuid.UUID) -> bool:
    result = await db.execute(
        select(GuardianLink.id)
        .where(
            or_(GuardianLink.guardian_user_id == user_id, GuardianLink.student_user_id == user_id),
            GuardianLink.status.in_(("pending", "active")),
        )
        .limit(1)
    )
    return result.first() is not None


async def withdraw_link(db: AsyncSession, user: User, link_id: uuid.UUID) -> GuardianLink:
    """Either party withdraws. Processing of a minor's data stops at once; their journey data
    is deleted unless another active guardian link still covers them."""
    result = await db.execute(
        select(GuardianLink)
        .where(
            GuardianLink.id == link_id,
            or_(GuardianLink.guardian_user_id == user.id, GuardianLink.student_user_id == user.id),
        )
        .with_for_update()
    )
    link = result.scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="link_not_found")
    if link.status == "withdrawn":
        return link
    link.status = "withdrawn"
    link.withdrawn_at = _now()
    link.invite_code_hash = None
    await db.flush()

    student_id = link.student_user_id
    if student_id is not None:
        student_is_adult = is_minor(await _profile(db, student_id)) is False
        if not student_is_adult and not await has_active_link(db, student_id):
            await purge_minor_journey_data(db, student_id)
    if not await _has_open_link(db, user.id):
        await consents.withdraw(db, user.id, ConsentPurpose.guardian_link)
    return link


async def withdraw_all_links(db: AsyncSession, user: User) -> None:
    """Withdrawing the guardian_link consent in Settings ends every open link of the caller."""
    result = await db.execute(
        select(GuardianLink.id).where(
            or_(GuardianLink.guardian_user_id == user.id, GuardianLink.student_user_id == user.id),
            GuardianLink.status.in_(("pending", "active")),
        )
    )
    for link_id in result.scalars().all():
        await withdraw_link(db, user, link_id)


# ── Read views ───────────────────────────────────────────────────────────────


def _link_status(link: GuardianLink, now: datetime) -> str:
    if link.status == "pending" and (
        link.invite_expires_at is None or link.invite_expires_at <= now
    ):
        return "expired"
    return link.status


async def list_links(db: AsyncSession, user: User) -> list[dict]:
    guardian_user = aliased(User)
    student_user = aliased(User)
    result = await db.execute(
        select(GuardianLink, guardian_user.email, student_user.email)
        .join(guardian_user, guardian_user.id == GuardianLink.guardian_user_id)
        .outerjoin(student_user, student_user.id == GuardianLink.student_user_id)
        .where(
            or_(GuardianLink.guardian_user_id == user.id, GuardianLink.student_user_id == user.id)
        )
        .order_by(GuardianLink.created_at.desc())
        .limit(50)
    )
    now = _now()
    out = []
    for link, guardian_email, student_email in result.all():
        role = "guardian" if link.guardian_user_id == user.id else "student"
        out.append(
            {
                "id": str(link.id),
                "role": role,
                "status": _link_status(link, now),
                "permissions": _permissions(link),
                "student_user_id": str(link.student_user_id) if link.student_user_id else None,
                "counterpart_email": student_email if role == "guardian" else guardian_email,
                "verified_method": link.verified_method,
                "verified_at": link.verified_at,
                "invite_expires_at": link.invite_expires_at if link.status == "pending" else None,
                "withdrawn_at": link.withdrawn_at,
                "created_at": link.created_at,
            }
        )
    return out


def upcoming_deadlines(rows: list[tuple], today: date, limit: int) -> list[dict]:
    """Future round deadlines from (program name, institution name, rounds jsonb) rows."""
    out: list[dict] = []
    for program_name, institution_name, rounds in rows:
        for rnd in rounds or []:
            if not isinstance(rnd, dict):
                continue
            try:
                deadline = date.fromisoformat(str(rnd.get("deadline")))
            except ValueError:
                continue
            if deadline >= today:
                out.append(
                    {
                        "program": program_name,
                        "institution": institution_name,
                        "round": str(rnd.get("name") or ""),
                        "deadline": deadline.isoformat(),
                    }
                )
    out.sort(key=lambda d: (d["deadline"], d["institution"], d["program"]))
    return out[:limit]


async def _count(
    db: AsyncSession, owner_column: InstrumentedAttribute, student_id: uuid.UUID
) -> int:
    result = await db.execute(select(func.count()).where(owner_column == student_id))
    return int(result.scalar() or 0)


async def student_overview(db: AsyncSession, guardian: User, student_id: uuid.UUID) -> dict:
    """Read-only counts and deadlines for a linked student; never document or essay text."""
    result = await db.execute(
        _active_links()
        .where(
            GuardianLink.guardian_user_id == guardian.id,
            GuardianLink.student_user_id == student_id,
        )
        .limit(1)
    )
    link = result.scalars().first()
    if link is None:
        raise HTTPException(status_code=404, detail="link_not_found")
    permissions = _permissions(link)
    if not permissions["view_progress"]:
        raise HTTPException(status_code=403, detail="permission_denied")

    overview: dict = {
        "student_user_id": str(student_id),
        "link_id": str(link.id),
        "permissions": permissions,
        "counts": {
            "activities": await _count(db, Activity.user_id, student_id),
            "honors": await _count(db, Honor.user_id, student_id),
            "application_documents": await _count(db, ApplicationDocument.user_id, student_id),
            "shortlist_items": await _count(db, ShortlistItem.user_id, student_id),
        },
        "deadlines": None,
    }
    if permissions["view_deadlines"]:
        rows = await db.execute(
            select(Program.name, Institution.name, Program.rounds)
            .join(
                ShortlistItem,
                and_(ShortlistItem.ref_id == Program.id, ShortlistItem.kind == "program"),
            )
            .join(Institution, Institution.id == Program.institution_id)
            .where(ShortlistItem.user_id == student_id)
        )
        overview["deadlines"] = upcoming_deadlines(
            [tuple(r) for r in rows.all()], _now().date(), OVERVIEW_DEADLINE_LIMIT
        )
    return overview
