"""Research route: advisor finder, lab fit card, watchlist and outreach CRM, citation checker.

Every row is filtered by the caller's user_id and other users' rows are 404. Storing research
data needs the research_tools consent (403 "research_consent_required"); AI calls need the
ai_processing consent through the shared AI gate. There is no send path for outreach: the user
copies the draft or opens a mailto link.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.feedback import strip_control_chars
from app.auth.clerk import get_current_user
from app.database import get_db
from app.models.consent import ConsentPurpose
from app.models.research import AdvisorWatchlist, CitationCheck, OutreachDraft
from app.models.user import User
from app.rate_limit import limiter
from app.schemas.research import (
    AdvisorSearchIn,
    CitationCheckIn,
    OutreachCreate,
    OutreachUpdate,
    SummaryIn,
    WatchlistCreate,
    WatchlistUpdate,
)
from app.services import guardian
from app.services.ai_gate import AI_FEATURE_COSTS
from app.services.consents import active_consent
from app.services.features import require_pillar
from app.services.research import advisors, citations, outreach, quota
from app.services.scholar import openalex
from app.services.scholar.http import ScholarFetcher

router = APIRouter(
    prefix="/research",
    tags=["research"],
    dependencies=[Depends(require_pillar("research")), Depends(guardian.collection_gate)],
)

RESEARCH_CONSENT_REQUIRED = "research_consent_required"
MAX_WATCHLIST = 200
CITATION_RETENTION = timedelta(days=30)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


async def ensure_research_consent(db: AsyncSession, user: User) -> None:
    if await active_consent(db, user.id, ConsentPurpose.research_tools) is None:
        raise HTTPException(status_code=403, detail=RESEARCH_CONSENT_REQUIRED)


def _usage(usage: quota.Usage) -> dict[str, Any]:
    return {"method": usage.method, "credits": usage.credits}


# ── Quota and topics ─────────────────────────────────────────────────────────


@router.get("/quota")
async def quota_state(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Free uses left per capped tool, credit costs, and the consents the tools need."""
    today = quota.utc_today()
    caps = {
        cap.feature: {
            "free": cap.free,
            "window_days": cap.days,
            "free_left": await quota.free_left(db, user, cap, today),
            "credits": AI_FEATURE_COSTS[cap.feature],
        }
        for cap in quota.CAPS
    }
    return {
        "caps": caps,
        "lab_summary_credits": AI_FEATURE_COSTS["lab_summary"],
        "credits_remaining": user.credits_remaining,
        "research_consent": await active_consent(db, user.id, ConsentPurpose.research_tools)
        is not None,
        "ai_consent": await active_consent(db, user.id, ConsentPurpose.ai_processing) is not None,
    }


@router.get("/topics/suggest")
@limiter.limit("30/minute")
async def suggest_topics(
    request: Request,
    q: str = Query(min_length=2, max_length=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    query = strip_control_chars(q).strip()
    if len(query) < 2:
        raise HTTPException(422, "Type at least 2 characters.")
    result = await advisors.suggest_topics(db, query)
    if not result["topics"] and result["notes"]:
        raise HTTPException(503, "OpenAlex is unavailable right now. Try again later.")
    return result


# ── Advisor Finder and Lab Fit Card ──────────────────────────────────────────


@router.post("/advisors/search")
@limiter.limit("10/minute")
async def search_advisors(
    request: Request,
    body: AdvisorSearchIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Ranked candidates with weights and sources. 5 free searches per UTC day, then 1 credit."""
    usage = await quota.consume(db, user, quota.ADVISOR_SEARCH, _digest(body.model_dump())[:40])
    try:
        result = await advisors.search_advisors(
            db,
            topic_ids=body.topic_ids,
            countries=body.countries,
            shortlist=body.institutions,
            pref=body.career_stage_pref,
            today=quota.utc_today(),
        )
    except Exception:
        await quota.release(db, usage)
        raise
    if result["openalex_unavailable"] and not result["candidates"]:
        await quota.release(db, usage)
        raise HTTPException(503, "OpenAlex is unavailable right now. You were not charged.")
    return {**result, "usage": _usage(usage)}


@router.get("/advisors/{openalex_id}")
@limiter.limit("30/minute")
async def lab_card(
    request: Request,
    openalex_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not openalex.is_author_id(openalex_id):
        raise HTTPException(404, "Author not found")
    return await advisors.lab_card(db, openalex_id, quota.utc_today())


@router.post("/advisors/{openalex_id}/summary")
@limiter.limit("5/minute")
async def lab_summary(
    request: Request,
    openalex_id: str,
    body: SummaryIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Plain-language summary and 3 questions to ask, citing the works used. 2 credits."""
    if not openalex.is_author_id(openalex_id):
        raise HTTPException(404, "Author not found")
    return await advisors.lab_summary(db, user, openalex_id, body.language, quota.utc_today())


# ── Watchlist ────────────────────────────────────────────────────────────────


def watchlist_out(row: AdvisorWatchlist) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "openalex_author_id": row.openalex_author_id,
        "orcid": row.orcid,
        "display_name": row.display_name,
        "institution_name": row.institution_name,
        "fit_note": row.fit_note,
        "status": row.status,
        "last_contacted_on": _iso(row.last_contacted_on),
        "follow_up_due": _iso(row.follow_up_due),
        "source_url": openalex.page_url(row.openalex_author_id),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


async def _owned_watchlist(db: AsyncSession, user: User, item_id: uuid.UUID) -> AdvisorWatchlist:
    row = (
        await db.execute(
            select(AdvisorWatchlist).where(
                AdvisorWatchlist.id == item_id, AdvisorWatchlist.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Not found")
    return row


@router.get("/watchlist")
async def list_watchlist(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(AdvisorWatchlist)
            .where(AdvisorWatchlist.user_id == user.id)
            .order_by(AdvisorWatchlist.updated_at.desc())
        )
    ).scalars()
    return [watchlist_out(r) for r in rows.all()]


@router.post("/watchlist", status_code=201)
@limiter.limit("30/minute")
async def add_to_watchlist(
    request: Request,
    body: WatchlistCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Saves identifiers from OpenAlex plus the user's note; no profile data is copied."""
    await ensure_research_consent(db, user)
    existing = (
        await db.execute(
            select(AdvisorWatchlist.id).where(
                AdvisorWatchlist.user_id == user.id,
                AdvisorWatchlist.openalex_author_id == body.openalex_author_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(409, {"error": "already_saved", "id": str(existing)})
    count = (
        await db.execute(
            select(func.count())
            .select_from(AdvisorWatchlist)
            .where(AdvisorWatchlist.user_id == user.id)
        )
    ).scalar()
    if int(count or 0) >= MAX_WATCHLIST:
        raise HTTPException(409, {"error": "watchlist_full", "limit": MAX_WATCHLIST})
    async with ScholarFetcher(db) as f:
        profile = await f.attempt(openalex.get_author(f, body.openalex_author_id), None)
        down = openalex.SOURCE in f.unavailable
    if profile is None:
        if down:
            raise HTTPException(503, "OpenAlex is unavailable right now. Try again later.")
        raise HTTPException(404, "Author not found")
    row = AdvisorWatchlist(
        id=uuid.uuid4(),
        user_id=user.id,
        openalex_author_id=profile.openalex_id,
        orcid=profile.orcid,
        display_name=profile.display_name[:300],
        institution_name=profile.institutions[0].name[:300] if profile.institutions else None,
        fit_note=body.fit_note,
        status="saved",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return watchlist_out(row)


@router.patch("/watchlist/{item_id}")
@limiter.limit("60/minute")
async def update_watchlist(
    request: Request,
    item_id: uuid.UUID,
    body: WatchlistUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await ensure_research_consent(db, user)
    row = await _owned_watchlist(db, user, item_id)
    fields = body.model_fields_set
    if "status" in fields and body.status is not None and body.status != row.status:
        today = quota.utc_today()
        if body.status in outreach.ACTIVE_STATUSES:
            await outreach.ensure_can_start_thread(db, row, today)
            if row.last_contacted_on is None:
                row.last_contacted_on = today
        row.status = body.status
    if "fit_note" in fields:
        row.fit_note = body.fit_note
    if "follow_up_due" in fields:
        row.follow_up_due = body.follow_up_due
    await db.commit()
    await db.refresh(row)
    return watchlist_out(row)


@router.delete("/watchlist/{item_id}", status_code=204)
@limiter.limit("30/minute")
async def delete_watchlist(
    request: Request,
    item_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await _owned_watchlist(db, user, item_id)
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


# ── Outreach drafts ──────────────────────────────────────────────────────────


def draft_out(row: OutreachDraft) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "watchlist_id": str(row.watchlist_id),
        "subject": row.subject,
        "body": row.body,
        "personal_paragraph": row.personal_paragraph,
        "cited_works": row.cited_works or [],
        "checks": row.checks or {},
        "state": row.state,
        "is_follow_up": row.is_follow_up,
        "marked_sent_at": _iso(row.marked_sent_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


async def _owned_draft(db: AsyncSession, user: User, draft_id: uuid.UUID) -> OutreachDraft:
    row = (
        await db.execute(
            select(OutreachDraft).where(
                OutreachDraft.id == draft_id, OutreachDraft.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Not found")
    return row


async def _drafts_for(db: AsyncSession, user: User, watchlist_id: uuid.UUID) -> list[OutreachDraft]:
    rows = (
        await db.execute(
            select(OutreachDraft).where(
                OutreachDraft.user_id == user.id, OutreachDraft.watchlist_id == watchlist_id
            )
        )
    ).scalars()
    return list(rows.all())


@router.get("/outreach")
async def list_outreach(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(OutreachDraft)
            .where(OutreachDraft.user_id == user.id)
            .order_by(OutreachDraft.updated_at.desc())
        )
    ).scalars()
    return [draft_out(r) for r in rows.all()]


@router.post("/outreach", status_code=201)
@limiter.limit("30/minute")
async def create_outreach(
    request: Request,
    body: OutreachCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """One first-email draft per professor, plus one follow-up 7-10 days after it was sent."""
    await ensure_research_consent(db, user)
    item = await _owned_watchlist(db, user, body.watchlist_id)
    drafts = await _drafts_for(db, user, item.id)
    same_kind = [d for d in drafts if d.is_follow_up == body.is_follow_up]
    if same_kind:
        raise HTTPException(409, {"error": "draft_exists", "id": str(same_kind[0].id)})
    if body.is_follow_up:
        first = next((d for d in drafts if not d.is_follow_up and d.marked_sent_at), None)
        if first is None or not outreach.follow_up_open(first.marked_sent_at, quota.utc_today()):
            raise HTTPException(
                409,
                {
                    "error": "follow_up_window",
                    "min_days": outreach.FOLLOW_UP_MIN_DAYS,
                    "max_days": outreach.FOLLOW_UP_MAX_DAYS,
                },
            )
    row = OutreachDraft(
        id=uuid.uuid4(),
        user_id=user.id,
        watchlist_id=item.id,
        subject=body.subject,
        body=body.body,
        personal_paragraph=body.personal_paragraph,
        cited_works=[w.model_dump() for w in body.cited_works],
        checks={},
        state="draft",
        is_follow_up=body.is_follow_up,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return draft_out(row)


@router.get("/outreach/{draft_id}")
async def get_outreach(
    draft_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return draft_out(await _owned_draft(db, user, draft_id))


@router.patch("/outreach/{draft_id}")
@limiter.limit("60/minute")
async def update_outreach(
    request: Request,
    draft_id: uuid.UUID,
    body: OutreachUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Any edit returns the draft to ``draft``: checks must pass again before it is ready."""
    await ensure_research_consent(db, user)
    row = await _owned_draft(db, user, draft_id)
    if row.state == "marked_sent":
        raise HTTPException(409, {"error": "already_sent"})
    before = outreach.content_hash(row)
    if body.subject is not None:
        row.subject = body.subject
    if body.body is not None:
        row.body = body.body
    if body.personal_paragraph is not None:
        row.personal_paragraph = body.personal_paragraph
    if body.cited_works is not None:
        row.cited_works = [w.model_dump() for w in body.cited_works]
    if outreach.content_hash(row) != before:
        row.state = "draft"
        row.checks = {}
    await db.commit()
    await db.refresh(row)
    return draft_out(row)


@router.delete("/outreach/{draft_id}", status_code=204)
@limiter.limit("30/minute")
async def delete_outreach(
    request: Request,
    draft_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await _owned_draft(db, user, draft_id)
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.post("/outreach/{draft_id}/check")
@limiter.limit("10/minute")
async def check_outreach(
    request: Request,
    draft_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Runs the composer checks; passing moves the draft to ``ready``. 3 free per 7 days."""
    await ensure_research_consent(db, user)
    row = await _owned_draft(db, user, draft_id)
    if row.state == "marked_sent":
        raise HTTPException(409, {"error": "already_sent"})
    item = await _owned_watchlist(db, user, row.watchlist_id)
    others = (
        await db.execute(
            select(OutreachDraft.id, OutreachDraft.body).where(
                OutreachDraft.user_id == user.id, OutreachDraft.id != row.id
            )
        )
    ).all()
    usage = await quota.consume(
        db, user, quota.OUTREACH_CHECK, f"{row.id}:{outreach.content_hash(row)[:24]}"
    )
    try:
        result = await outreach.run_checks(db, row, item, [(str(o[0]), o[1] or "") for o in others])
    except Exception:
        await quota.release(db, usage)
        raise
    result["usage"] = _usage(usage)
    row.checks = result
    row.state = "ready" if result["passed"] else "draft"
    await db.commit()
    await db.refresh(row)
    return draft_out(row)


@router.post("/outreach/{draft_id}/mark-sent")
@limiter.limit("30/minute")
async def mark_outreach_sent(
    request: Request,
    draft_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Records that the user sent the email themselves; nothing is sent from Pathwise."""
    await ensure_research_consent(db, user)
    row = await _owned_draft(db, user, draft_id)
    if row.state != "ready":
        raise HTTPException(409, {"error": "not_ready"})
    item = await _owned_watchlist(db, user, row.watchlist_id)
    today = quota.utc_today()
    if row.is_follow_up:
        item.follow_up_due = None
    else:
        drafts = await _drafts_for(db, user, item.id)
        if any(d.id != row.id and not d.is_follow_up and d.marked_sent_at for d in drafts):
            raise HTTPException(409, {"error": "already_sent"})
        await outreach.ensure_can_start_thread(db, item, today)
        if item.status not in outreach.ACTIVE_STATUSES:
            item.status = "emailed"
        item.follow_up_due = today + timedelta(days=outreach.FOLLOW_UP_MIN_DAYS)
    item.last_contacted_on = today
    row.state = "marked_sent"
    row.marked_sent_at = _now()
    await db.commit()
    await db.refresh(row)
    await db.refresh(item)
    return {"draft": draft_out(row), "watchlist": watchlist_out(item)}


# ── Citation Checker ─────────────────────────────────────────────────────────


def citation_out(row: CitationCheck) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "results": row.results,
        "summary": row.summary,
        "created_at": _iso(row.created_at),
        "expires_at": _iso(row.expires_at),
    }


@router.post("/citations/check", status_code=201)
@limiter.limit("5/minute")
async def check_citations(
    request: Request,
    body: CitationCheckIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Up to 25 references per run: 1 free run per 7 days, then 1 credit per run.

    Only the parsed references, results and summary are stored, for 30 days."""
    await ensure_research_consent(db, user)
    refs = citations.references_from_text(body.text)
    usage = await quota.consume(db, user, quota.CITATION_CHECK, _digest(body.text)[:40])
    try:
        results, summary = await citations.run_check(
            db, user, refs, allow_llm=usage.method != "repeat"
        )
    except Exception as exc:
        await quota.release(db, usage)
        raise HTTPException(
            503, "Could not check references right now. You were not charged."
        ) from exc
    now = _now()
    row = CitationCheck(
        id=uuid.uuid4(),
        user_id=user.id,
        refs=citations.to_json([r.stored() for r in refs]),
        results=citations.to_json(results),
        summary=citations.to_json({**summary, "usage": _usage(usage)}),
        created_at=now,
        expires_at=now + CITATION_RETENTION,
    )
    db.add(row)
    await db.commit()
    return citation_out(row)


@router.get("/citations/{check_id}")
async def get_citation_check(
    check_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = (
        await db.execute(
            select(CitationCheck).where(
                CitationCheck.id == check_id,
                CitationCheck.user_id == user.id,
                CitationCheck.expires_at > _now(),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Not found")
    return citation_out(row)
