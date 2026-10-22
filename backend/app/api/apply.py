"""Application workspace: shortlist, documents and coach, private mentor reviews,
recommenders and financial-aid offers.

Every row is owner-scoped: another user's id is a 404. Application documents never enter the
community /review queue; a mentor reads one only through an active review assignment.

Student
  GET/POST /apply/shortlist, PATCH/DELETE /apply/shortlist/{id}
  GET /apply/catalog/search                         verified programs, institutions, scholarships
  GET/POST /apply/documents, GET/PATCH/DELETE /apply/documents/{id}
  POST/GET /apply/documents/{id}/versions, GET /apply/documents/{id}/versions/{version_id}
  GET /apply/documents/{id}/authorship
  GET /apply/coach/status, POST /apply/documents/{id}/coach
  GET/POST /apply/documents/{id}/reviews, DELETE /apply/documents/{id}/reviews/{assignment_id}
  GET/POST /apply/recommenders, PATCH/DELETE /apply/recommenders/{id}
  POST /apply/recommenders/{id}/brief
  GET/POST /apply/aid-offers, PATCH/DELETE /apply/aid-offers/{id}
  GET /apply/aid-offers/compare?view=net_cost|phd_funding
Mentor (pathwise_mentor role, assigned and not revoked)
  GET /apply/reviews, GET /apply/reviews/{id}
  POST /apply/reviews/{id}/comments, POST /apply/reviews/{id}/return
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.clerk import get_current_user
from app.database import get_db
from app.models.applications import (
    AidOffer,
    AidOfferLine,
    ApplicationDocument,
    AuthorshipEvent,
    DocumentVersion,
    Recommender,
    ReviewAssignment,
    ReviewComment,
    ShortlistItem,
)
from app.models.catalog import Institution, Program, Scholarship
from app.models.consent import ConsentPurpose
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.resume import Resume
from app.models.user import User
from app.models.user_role import Role
from app.rate_limit import limiter
from app.schemas.apply import (
    AidLineIn,
    AidLineRead,
    AidOfferCreate,
    AidOfferRead,
    AidOfferUpdate,
    Anchor,
    AuthorshipEventRead,
    AuthorshipSummary,
    AuthorshipTotals,
    BriefRequest,
    CatalogHit,
    CoachRequest,
    CoachResult,
    CoachStatus,
    DocumentCreate,
    DocumentDetail,
    DocumentRead,
    DocumentUpdate,
    MentorAssignmentRead,
    MentorReviewDetail,
    RecommenderCreate,
    RecommenderRead,
    RecommenderUpdate,
    ReviewCommentCreate,
    ReviewCommentRead,
    ReviewRequest,
    ReviewVersionRead,
    ShortlistCreate,
    ShortlistItemRead,
    ShortlistUpdate,
    StudentReviewRead,
    VersionCreate,
    VersionRead,
    VersionSummary,
)
from app.services import ai_gate, consents, guardian
from app.services.applications import brief, coach, funding
from app.services.applications.deadlines import next_program_deadline
from app.services.applications.faculty import check_faculty_fit, extract_professor_names
from app.services.applications.text import count_words, split_sentences
from app.services.features import require_pillar
from app.services.roles import has_role

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/apply",
    tags=["apply"],
    dependencies=[Depends(require_pillar("applications")), Depends(guardian.collection_gate)],
)
# Mentor-side review routes: the mentor's own age data is not part of the student's journey.
mentor_router = APIRouter(
    prefix="/apply", tags=["apply"], dependencies=[Depends(require_pillar("applications"))]
)

AI_DOC_CONSENT_REQUIRED = "ai_document_feedback_consent_required"
ACTIVE_SHORTLIST = ("considering", "applying")
OPEN_REVIEW = ("assigned", "in_review")
WRITE_LIMIT = "30/minute"

_CATALOG: dict[str, Any] = {
    "program": Program,
    "institution": Institution,
    "scholarship": Scholarship,
}


# ── Helpers ──────────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(UTC)


async def _first(db: AsyncSession, stmt: Any) -> Any:
    return (await db.execute(stmt)).scalars().first()


async def _all(db: AsyncSession, stmt: Any) -> list[Any]:
    return list((await db.execute(stmt)).scalars().all())


async def _owned(db: AsyncSession, model: Any, row_id: uuid.UUID, user: User) -> Any:
    row = await _first(db, select(model).where(model.id == row_id, model.user_id == user.id))
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return row


async def _require_catalog(db: AsyncSession, kind: str, ref_id: uuid.UUID) -> Any:
    model = _CATALOG[kind]
    row = await _first(db, select(model).where(model.id == ref_id, model.verified_at.is_not(None)))
    if row is None:
        raise HTTPException(status_code=404, detail="catalog_item_not_found")
    return row


async def _require_programs(db: AsyncSession, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    unique = list(dict.fromkeys(ids))
    if not unique:
        return []
    found = await _all(
        db, select(Program).where(Program.id.in_(unique), Program.verified_at.is_not(None))
    )
    if len(found) != len(unique):
        raise HTTPException(status_code=404, detail="catalog_item_not_found")
    return unique


async def _programs(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, Program]:
    if not ids:
        return {}
    return {p.id: p for p in await _all(db, select(Program).where(Program.id.in_(list(ids))))}


async def _institutions(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, Institution]:
    if not ids:
        return {}
    rows = await _all(db, select(Institution).where(Institution.id.in_(list(ids))))
    return {i.id: i for i in rows}


def _program_label(program: Program, institutions: dict[uuid.UUID, Institution]) -> str:
    inst = institutions.get(program.institution_id)
    return f"{program.name}, {inst.name}" if inst else program.name


def _changes(body: Any) -> dict[str, Any]:
    return {name: getattr(body, name) for name in body.model_fields_set}


# ── Shortlist ────────────────────────────────────────────────────────────────


async def _shortlist_reads(
    db: AsyncSession, user: User, items: list[ShortlistItem]
) -> list[ShortlistItemRead]:
    by_kind: dict[str, set[uuid.UUID]] = {k: set() for k in _CATALOG}
    for item in items:
        by_kind[item.kind].add(item.ref_id)
    programs = await _programs(db, by_kind["program"])
    institutions = await _institutions(
        db, by_kind["institution"] | {p.institution_id for p in programs.values()}
    )
    scholarships: dict[uuid.UUID, Scholarship] = {}
    if by_kind["scholarship"]:
        rows = await _all(
            db, select(Scholarship).where(Scholarship.id.in_(list(by_kind["scholarship"])))
        )
        scholarships = {s.id: s for s in rows}

    doc_counts: dict[uuid.UUID, int] = {}
    rec_counts: dict[uuid.UUID, int] = {}
    if programs:
        for doc in await _all(
            db, select(ApplicationDocument).where(ApplicationDocument.user_id == user.id)
        ):
            if doc.program_id is not None:
                doc_counts[doc.program_id] = doc_counts.get(doc.program_id, 0) + 1
        for rec in await _all(db, select(Recommender).where(Recommender.user_id == user.id)):
            for pid in rec.program_ids or []:
                rec_counts[pid] = rec_counts.get(pid, 0) + 1

    today = date.today()
    out: list[ShortlistItemRead] = []
    for item in items:
        name, inst_name, level = "", None, None
        deadline: date | None = None
        deadline_name: str | None = None
        docs = recs = 0
        missing: list[str] = []
        if item.kind == "program" and (program := programs.get(item.ref_id)):
            name, level = program.name, program.level
            inst = institutions.get(program.institution_id)
            inst_name = inst.name if inst else None
            deadline, deadline_name = next_program_deadline(program.rounds, today)
            docs, recs = doc_counts.get(program.id, 0), rec_counts.get(program.id, 0)
            if item.status in ACTIVE_SHORTLIST:
                missing = [k for k, n in (("documents", docs), ("recommenders", recs)) if n == 0]
        elif item.kind == "institution" and (institution := institutions.get(item.ref_id)):
            name = institution.name
        elif item.kind == "scholarship" and (scholarship := scholarships.get(item.ref_id)):
            name = scholarship.name
            inst_name = scholarship.provider
            if scholarship.next_deadline and scholarship.next_deadline >= today:
                deadline = scholarship.next_deadline
        out.append(
            ShortlistItemRead(
                id=item.id,
                kind=item.kind,
                ref_id=item.ref_id,
                tier=item.tier,
                status=item.status,
                notes=item.notes,
                name=name,
                institution_name=inst_name,
                level=level,
                next_deadline=deadline,
                deadline_name=deadline_name,
                documents=docs,
                recommenders=recs,
                missing=missing,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
        )
    return out


@router.get("/shortlist", response_model=list[ShortlistItemRead])
async def list_shortlist(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[ShortlistItemRead]:
    items = await _all(
        db,
        select(ShortlistItem)
        .where(ShortlistItem.user_id == user.id)
        .order_by(ShortlistItem.created_at),
    )
    return await _shortlist_reads(db, user, items)


@router.post("/shortlist", status_code=201, response_model=ShortlistItemRead)
@limiter.limit(WRITE_LIMIT)
async def add_shortlist_item(
    request: Request,
    body: ShortlistCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShortlistItemRead:
    await _require_catalog(db, body.kind, body.ref_id)
    duplicate = await _first(
        db,
        select(ShortlistItem).where(
            ShortlistItem.user_id == user.id,
            ShortlistItem.kind == body.kind,
            ShortlistItem.ref_id == body.ref_id,
        ),
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="already_shortlisted")
    item = ShortlistItem(
        id=uuid.uuid4(),
        user_id=user.id,
        kind=body.kind,
        ref_id=body.ref_id,
        tier=body.tier,
        status=body.status,
        notes=body.notes,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return (await _shortlist_reads(db, user, [item]))[0]


@router.patch("/shortlist/{item_id}", response_model=ShortlistItemRead)
@limiter.limit(WRITE_LIMIT)
async def update_shortlist_item(
    request: Request,
    item_id: uuid.UUID,
    body: ShortlistUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShortlistItemRead:
    item = await _owned(db, ShortlistItem, item_id, user)
    changes = _changes(body)
    if "status" in changes and changes["status"] is None:
        raise HTTPException(status_code=422, detail="status cannot be empty")
    for field, value in changes.items():
        setattr(item, field, value)
    await db.commit()
    await db.refresh(item)
    return (await _shortlist_reads(db, user, [item]))[0]


@router.delete("/shortlist/{item_id}", status_code=204)
@limiter.limit(WRITE_LIMIT)
async def delete_shortlist_item(
    request: Request,
    item_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await db.delete(await _owned(db, ShortlistItem, item_id, user))
    await db.commit()


@router.get("/catalog/search", response_model=list[CatalogHit])
@limiter.limit("60/minute")
async def search_catalog(
    request: Request,
    kind: Literal["program", "institution", "scholarship"],
    q: str = Query(min_length=2, max_length=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CatalogHit]:
    """Verified catalog rows by name, for adding to the shortlist and linking documents."""
    term = q.strip()
    if kind == "scholarship":
        rows = await _all(
            db,
            select(Scholarship)
            .where(
                Scholarship.verified_at.is_not(None),
                Scholarship.name.icontains(term, autoescape=True),
            )
            .order_by(Scholarship.name)
            .limit(20),
        )
        return [
            CatalogHit(kind=kind, id=s.id, name=s.name, institution_name=s.provider, level=None)
            for s in rows
        ]
    matching_institutions = await _all(
        db,
        select(Institution)
        .where(
            Institution.verified_at.is_not(None),
            Institution.name.icontains(term, autoescape=True),
        )
        .order_by(Institution.name)
        .limit(20),
    )
    if kind == "institution":
        return [
            CatalogHit(kind=kind, id=i.id, name=i.name, institution_name=None, level=None)
            for i in matching_institutions
        ]
    programs = await _all(
        db,
        select(Program)
        .where(
            Program.verified_at.is_not(None),
            or_(
                Program.name.icontains(term, autoescape=True),
                Program.institution_id.in_([i.id for i in matching_institutions]),
            ),
        )
        .order_by(Program.name)
        .limit(20),
    )
    institutions = await _institutions(db, {p.institution_id for p in programs})
    return [
        CatalogHit(
            kind=kind,
            id=p.id,
            name=p.name,
            institution_name=inst.name if (inst := institutions.get(p.institution_id)) else None,
            level=p.level,
        )
        for p in programs
    ]


# ── Documents and versions ───────────────────────────────────────────────────


def _version_summary(v: DocumentVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "word_count": v.word_count,
        "created_by": v.created_by,
        "created_at": v.created_at,
        "has_coach_feedback": v.coach_feedback is not None,
    }


def _version_read(v: DocumentVersion) -> VersionRead:
    return VersionRead(
        **_version_summary(v),
        body=v.body,
        coach_feedback=v.coach_feedback,
        coach_rubric_version=v.coach_rubric_version,
    )


def _document_fields(
    doc: ApplicationDocument, program: Program | None, word_count: int | None
) -> dict[str, Any]:
    return {
        "id": doc.id,
        "kind": doc.kind,
        "title": doc.title,
        "program_id": doc.program_id,
        "program_name": program.name if program else None,
        "resume_id": doc.resume_id,
        "prompt_text": doc.prompt_text,
        "word_limit": doc.word_limit,
        "current_version_id": doc.current_version_id,
        "word_count": word_count,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }


async def _version_of(
    db: AsyncSession, doc: ApplicationDocument, version_id: uuid.UUID | None
) -> DocumentVersion:
    version = None
    if version_id is not None:
        version = await _first(
            db,
            select(DocumentVersion).where(
                DocumentVersion.id == version_id, DocumentVersion.document_id == doc.id
            ),
        )
    if version is None:
        raise HTTPException(status_code=404, detail="Not found")
    return version


async def _document_detail(db: AsyncSession, doc: ApplicationDocument) -> DocumentDetail:
    programs = await _programs(db, {doc.program_id} if doc.program_id else set())
    current = None
    if doc.current_version_id is not None:
        current = await _first(
            db, select(DocumentVersion).where(DocumentVersion.id == doc.current_version_id)
        )
    program = programs.get(doc.program_id) if doc.program_id else None
    return DocumentDetail(
        **_document_fields(doc, program, current.word_count if current else None),
        current_version=_version_read(current) if current else None,
    )


async def _check_document_refs(
    db: AsyncSession, user: User, program_id: uuid.UUID | None, resume_id: uuid.UUID | None
) -> None:
    if program_id is not None:
        await _require_catalog(db, "program", program_id)
    if resume_id is not None:
        resume = await _first(
            db, select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
        )
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")


@router.get("/documents", response_model=list[DocumentRead])
async def list_documents(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[DocumentRead]:
    docs = await _all(
        db,
        select(ApplicationDocument)
        .where(ApplicationDocument.user_id == user.id)
        .order_by(ApplicationDocument.updated_at.desc()),
    )
    current_ids = [d.current_version_id for d in docs if d.current_version_id]
    counts: dict[uuid.UUID, int] = {}
    if current_ids:
        for v in await _all(db, select(DocumentVersion).where(DocumentVersion.id.in_(current_ids))):
            counts[v.id] = v.word_count
    programs = await _programs(db, {d.program_id for d in docs if d.program_id})
    return [
        DocumentRead(
            **_document_fields(
                d,
                programs.get(d.program_id) if d.program_id else None,
                counts.get(d.current_version_id) if d.current_version_id else None,
            )
        )
        for d in docs
    ]


@router.post("/documents", status_code=201, response_model=DocumentDetail)
@limiter.limit(WRITE_LIMIT)
async def create_document(
    request: Request,
    body: DocumentCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentDetail:
    await _check_document_refs(db, user, body.program_id, body.resume_id)
    doc = ApplicationDocument(
        id=uuid.uuid4(),
        user_id=user.id,
        kind=body.kind,
        title=body.title,
        program_id=body.program_id,
        resume_id=body.resume_id,
        prompt_text=body.prompt_text,
        word_limit=body.word_limit,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return await _document_detail(db, doc)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
async def get_document(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentDetail:
    return await _document_detail(db, await _owned(db, ApplicationDocument, document_id, user))


@router.patch("/documents/{document_id}", response_model=DocumentDetail)
@limiter.limit(WRITE_LIMIT)
async def update_document(
    request: Request,
    document_id: uuid.UUID,
    body: DocumentUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentDetail:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    changes = _changes(body)
    if "title" in changes and changes["title"] is None:
        raise HTTPException(status_code=422, detail="title cannot be empty")
    await _check_document_refs(db, user, changes.get("program_id"), changes.get("resume_id"))
    for field, value in changes.items():
        setattr(doc, field, value)
    await db.commit()
    await db.refresh(doc)
    return await _document_detail(db, doc)


@router.delete("/documents/{document_id}", status_code=204)
@limiter.limit(WRITE_LIMIT)
async def delete_document(
    request: Request,
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await db.delete(await _owned(db, ApplicationDocument, document_id, user))
    await db.commit()


@router.post("/documents/{document_id}/versions", status_code=201, response_model=VersionRead)
@limiter.limit(WRITE_LIMIT)
async def save_version(
    request: Request,
    document_id: uuid.UUID,
    body: VersionCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VersionRead:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    version = DocumentVersion(
        id=uuid.uuid4(),
        document_id=doc.id,
        body=body.body,
        word_count=count_words(body.body),
        created_by="user",
    )
    db.add(version)
    # Flushed first: the FK from application_documents.current_version_id is not deferrable.
    await db.flush()
    doc.current_version_id = version.id
    for actor, chars in (("user_typed", body.typed_chars), ("user_pasted", body.paste_chars)):
        if chars:
            db.add(
                AuthorshipEvent(document_id=doc.id, version_id=version.id, actor=actor, chars=chars)
            )
    await db.commit()
    await db.refresh(version)
    return _version_read(version)


@router.get("/documents/{document_id}/versions", response_model=list[VersionSummary])
async def list_versions(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[VersionSummary]:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    versions = await _all(
        db,
        select(DocumentVersion)
        .where(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.created_at.desc()),
    )
    return [VersionSummary(**_version_summary(v)) for v in versions]


@router.get("/documents/{document_id}/versions/{version_id}", response_model=VersionRead)
async def get_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VersionRead:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    return _version_read(await _version_of(db, doc, version_id))


@router.get("/documents/{document_id}/authorship", response_model=AuthorshipSummary)
async def get_authorship(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuthorshipSummary:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    events = await _all(
        db,
        select(AuthorshipEvent)
        .where(AuthorshipEvent.document_id == doc.id)
        .order_by(AuthorshipEvent.at.desc()),
    )
    totals: dict[str, AuthorshipTotals] = {}
    for e in events:
        t = totals.setdefault(e.actor, AuthorshipTotals(events=0, chars=0))
        t.events += 1
        t.chars += e.chars
    typed = totals["user_typed"].chars if "user_typed" in totals else 0
    pasted = totals["user_pasted"].chars if "user_pasted" in totals else 0
    return AuthorshipSummary(
        totals=totals,
        pasted_share=round(pasted / (typed + pasted), 3) if typed + pasted else None,
        events=[
            AuthorshipEventRead(actor=e.actor, chars=e.chars, at=e.at, version_id=e.version_id)
            for e in events[:200]
        ],
    )


# ── Coach ────────────────────────────────────────────────────────────────────


async def _trial_used(db: AsyncSession, user: User) -> bool:
    marker = await _first(
        db,
        select(CreditTransaction).where(
            CreditTransaction.user_id == user.id,
            CreditTransaction.reference_id == coach.TRIAL_REFERENCE,
        ),
    )
    return marker is not None


async def _claim_trial(db: AsyncSession, user: User) -> CreditTransaction | None:
    """Claim the lifetime free pass before the model call, under a lock on the user's row, so
    concurrent first requests cannot all get it. Returns the marker, or None when used."""
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if await _trial_used(db, user):
        await db.commit()
        return None
    marker = CreditTransaction(
        user_id=user.id,
        delta=0,
        action=CreditAction.suggest_content,
        reference_id=coach.TRIAL_REFERENCE,
    )
    db.add(marker)
    await db.commit()
    return marker


async def _release_trial(db: AsyncSession, marker: CreditTransaction) -> None:
    try:
        await db.delete(marker)
        await db.commit()
    except Exception:
        logger.warning("could not release a coach trial claim", exc_info=True)
        await db.rollback()


@router.get("/coach/status", response_model=CoachStatus)
async def coach_status(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> CoachStatus:
    consent = await consents.active_consent(db, user.id, ConsentPurpose.ai_document_feedback)
    return CoachStatus(
        consented=consent is not None,
        free_trial_available=not await _trial_used(db, user),
        cost=ai_gate.AI_FEATURE_COSTS[coach.FEATURE],
    )


@router.post("/documents/{document_id}/coach", response_model=CoachResult)
@limiter.limit("10/hour")
async def coach_document(
    request: Request,
    document_id: uuid.UUID,
    body: CoachRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CoachResult:
    """One coach pass: comments and questions only. The first pass per user is free."""
    doc = await _owned(db, ApplicationDocument, document_id, user)
    version = await _version_of(db, doc, body.version_id or doc.current_version_id)
    if doc.kind == "cv_ref" or not version.body.strip():
        raise HTTPException(status_code=422, detail="Nothing to coach in this version")
    # Checked before anything is charged or sent: documents need their own consent purpose.
    if await consents.active_consent(db, user.id, ConsentPurpose.ai_document_feedback) is None:
        raise HTTPException(status_code=403, detail=AI_DOC_CONSENT_REQUIRED)

    programs = await _programs(db, {doc.program_id} if doc.program_id else set())
    program = programs.get(doc.program_id) if doc.program_id else None
    institutions = await _institutions(db, {program.institution_id} if program else set())
    institution = institutions.get(program.institution_id) if program else None
    sentences = split_sentences(version.body)

    # Consent and budget first, so a refused call never uses up the free pass.
    await ai_gate.ensure_ai_allowed(db, user)
    trial_marker = await _claim_trial(db, user)
    free_trial = trial_marker is not None
    charge: ai_gate.CreditCharge | None = None
    if not free_trial:
        charge = await ai_gate.charge_ai_feature(db, user, coach.FEATURE, str(doc.id))

    try:
        fit = await check_faculty_fit(
            db,
            extract_professor_names(version.body, body.professor_names),
            institution.name if institution else None,
        )
        data = await coach.call_model(
            db,
            coach.coach_prompt(
                kind=doc.kind,
                program=_program_label(program, institutions) if program else None,
                prompt_text=doc.prompt_text,
                word_limit=doc.word_limit,
                sentences=sentences,
                language=body.language,
            ),
        )
        ai = coach.validate_coach_output(data, sentences, version.body)
        comments = coach.rule_comments(sentences, version.word_count, doc.word_limit)
        comments += ai["comments"]
        comments.sort(key=lambda c: (c["sentence_index"] is None, c["sentence_index"] or 0))
        result = CoachResult.model_validate(
            {
                "version_id": version.id,
                "rubric_version": coach.RUBRIC_VERSION,
                "comments": comments,
                "rubric": ai["rubric"],
                "questions": ai["questions"],
                "word_count": version.word_count,
                "word_limit": doc.word_limit,
                "faculty_fit": fit,
                "free_trial": free_trial,
                "credits_charged": charge.cost if charge else 0,
                "language": body.language,
                "created_at": _now(),
            }
        )
        version.coach_feedback = result.model_dump(mode="json")
        version.coach_rubric_version = coach.RUBRIC_VERSION
        db.add(
            AuthorshipEvent(
                document_id=doc.id, version_id=version.id, actor="ai_feedback_viewed", chars=0
            )
        )
        await db.commit()
    except Exception as exc:
        logger.warning("coach pass failed: %s", type(exc).__name__)
        await db.rollback()
        if charge is not None:
            await ai_gate.refund_credits(db, charge)
        if trial_marker is not None:
            await _release_trial(db, trial_marker)
        raise HTTPException(
            status_code=503,
            detail="Could not coach this draft right now. You were not charged.",
        ) from exc
    return result


# ── Private mentor review: student side ──────────────────────────────────────


def _comment_read(c: ReviewComment) -> ReviewCommentRead:
    return ReviewCommentRead(
        id=c.id, version_id=c.version_id, anchor=c.anchor, body=c.body, created_at=c.created_at
    )


async def _comments_for(
    db: AsyncSession, assignment_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[ReviewCommentRead]]:
    out: dict[uuid.UUID, list[ReviewCommentRead]] = {a: [] for a in assignment_ids}
    if assignment_ids:
        rows = await _all(
            db,
            select(ReviewComment)
            .where(ReviewComment.assignment_id.in_(assignment_ids))
            .order_by(ReviewComment.created_at),
        )
        for c in rows:
            out[c.assignment_id].append(_comment_read(c))
    return out


async def _emails(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {u.id: u.email for u in await _all(db, select(User).where(User.id.in_(list(ids))))}


@router.get("/documents/{document_id}/reviews", response_model=list[StudentReviewRead])
async def list_document_reviews(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[StudentReviewRead]:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    assignments = await _all(
        db,
        select(ReviewAssignment)
        .where(ReviewAssignment.document_id == doc.id, ReviewAssignment.student_user_id == user.id)
        .order_by(ReviewAssignment.created_at),
    )
    comments = await _comments_for(db, [a.id for a in assignments])
    emails = await _emails(db, {a.mentor_user_id for a in assignments})
    return [
        StudentReviewRead(
            id=a.id,
            document_id=a.document_id,
            mentor_email=emails.get(a.mentor_user_id),
            round=a.round,
            status=a.status,
            due_at=a.due_at,
            revoked_at=a.revoked_at,
            created_at=a.created_at,
            comments=comments[a.id],
        )
        for a in assignments
    ]


@router.post("/documents/{document_id}/reviews", status_code=201, response_model=StudentReviewRead)
@limiter.limit("20/hour")
async def request_review(
    request: Request,
    document_id: uuid.UUID,
    body: ReviewRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudentReviewRead:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    if doc.current_version_id is None:
        raise HTTPException(status_code=409, detail="Save a version before requesting a review")
    mentor = await _first(
        db,
        select(User)
        .options(selectinload(User.roles))
        .where(func.lower(User.email) == body.mentor_email),
    )
    # One answer for unknown emails and non-mentors, so the endpoint does not reveal accounts.
    if mentor is None or mentor.id == user.id or not has_role(mentor, Role.pathwise_mentor):
        raise HTTPException(status_code=404, detail="mentor_not_found")
    previous = await _all(
        db, select(ReviewAssignment).where(ReviewAssignment.document_id == doc.id)
    )
    if any(
        a.mentor_user_id == mentor.id and a.revoked_at is None and a.status in OPEN_REVIEW
        for a in previous
    ):
        raise HTTPException(status_code=409, detail="already_assigned")
    assignment = ReviewAssignment(
        id=uuid.uuid4(),
        document_id=doc.id,
        mentor_user_id=mentor.id,
        student_user_id=user.id,
        round=len(previous) + 1,
        status="assigned",
        due_at=body.due_at,
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return StudentReviewRead(
        id=assignment.id,
        document_id=doc.id,
        mentor_email=mentor.email,
        round=assignment.round,
        status=assignment.status,
        due_at=assignment.due_at,
        revoked_at=None,
        created_at=assignment.created_at,
        comments=[],
    )


@router.delete("/documents/{document_id}/reviews/{assignment_id}", status_code=204)
@limiter.limit(WRITE_LIMIT)
async def revoke_review(
    request: Request,
    document_id: uuid.UUID,
    assignment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    doc = await _owned(db, ApplicationDocument, document_id, user)
    assignment = await _first(
        db,
        select(ReviewAssignment).where(
            ReviewAssignment.id == assignment_id,
            ReviewAssignment.document_id == doc.id,
            ReviewAssignment.student_user_id == user.id,
        ),
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Not found")
    if assignment.revoked_at is None:
        assignment.revoked_at = _now()
        assignment.status = "revoked"
        await db.commit()


# ── Private mentor review: mentor side ───────────────────────────────────────


def _require_mentor(user: User) -> None:
    if not has_role(user, Role.pathwise_mentor):
        raise HTTPException(status_code=403, detail="mentor_role_required")


async def _mentor_assignment(
    db: AsyncSession, assignment_id: uuid.UUID, user: User
) -> ReviewAssignment:
    _require_mentor(user)
    assignment = await _first(
        db,
        select(ReviewAssignment).where(
            ReviewAssignment.id == assignment_id,
            ReviewAssignment.mentor_user_id == user.id,
            ReviewAssignment.revoked_at.is_(None),
        ),
    )
    if assignment is None or assignment.status == "revoked":
        raise HTTPException(status_code=404, detail="Not found")
    return assignment


def _mentor_read(
    a: ReviewAssignment, doc: ApplicationDocument | None, email: str | None
) -> MentorAssignmentRead:
    return MentorAssignmentRead(
        id=a.id,
        document_id=a.document_id,
        document_title=doc.title if doc else "",
        document_kind=doc.kind if doc else "",
        student_email=email,
        round=a.round,
        status=a.status,
        due_at=a.due_at,
        created_at=a.created_at,
    )


@mentor_router.get("/reviews", response_model=list[MentorAssignmentRead])
async def list_my_reviews(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[MentorAssignmentRead]:
    _require_mentor(user)
    assignments = await _all(
        db,
        select(ReviewAssignment)
        .where(ReviewAssignment.mentor_user_id == user.id, ReviewAssignment.revoked_at.is_(None))
        .order_by(ReviewAssignment.created_at.desc()),
    )
    doc_ids = {a.document_id for a in assignments}
    docs: dict[uuid.UUID, ApplicationDocument] = {}
    if doc_ids:
        rows = await _all(
            db, select(ApplicationDocument).where(ApplicationDocument.id.in_(list(doc_ids)))
        )
        docs = {d.id: d for d in rows}
    emails = await _emails(db, {a.student_user_id for a in assignments})
    return [
        _mentor_read(a, docs.get(a.document_id), emails.get(a.student_user_id)) for a in assignments
    ]


@mentor_router.get("/reviews/{assignment_id}", response_model=MentorReviewDetail)
async def get_review(
    assignment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MentorReviewDetail:
    """The assigned mentor's view: the document's latest version and this round's comments."""
    assignment = await _mentor_assignment(db, assignment_id, user)
    doc = await _first(
        db, select(ApplicationDocument).where(ApplicationDocument.id == assignment.document_id)
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="Not found")
    version = None
    if doc.current_version_id is not None:
        version = await _first(
            db, select(DocumentVersion).where(DocumentVersion.id == doc.current_version_id)
        )
    emails = await _emails(db, {assignment.student_user_id})
    comments = await _comments_for(db, [assignment.id])
    return MentorReviewDetail(
        assignment=_mentor_read(assignment, doc, emails.get(assignment.student_user_id)),
        prompt_text=doc.prompt_text,
        word_limit=doc.word_limit,
        version=(
            ReviewVersionRead(
                id=version.id,
                body=version.body,
                word_count=version.word_count,
                created_at=version.created_at,
            )
            if version
            else None
        ),
        comments=comments[assignment.id],
    )


@mentor_router.post(
    "/reviews/{assignment_id}/comments", status_code=201, response_model=ReviewCommentRead
)
@limiter.limit(WRITE_LIMIT)
async def add_review_comment(
    request: Request,
    assignment_id: uuid.UUID,
    body: ReviewCommentCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReviewCommentRead:
    assignment = await _mentor_assignment(db, assignment_id, user)
    if assignment.status == "returned":
        raise HTTPException(status_code=409, detail="This review was already returned")
    version = await _first(
        db,
        select(DocumentVersion).where(
            DocumentVersion.id == body.version_id,
            DocumentVersion.document_id == assignment.document_id,
        ),
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Not found")
    anchor = body.anchor
    if not (anchor.start < anchor.end <= len(version.body)) or (
        version.body[anchor.start : anchor.end].strip() != anchor.quote.strip()
    ):
        # Browsers count UTF-16 units, so relocate by the quoted text before rejecting.
        found = version.body.find(anchor.quote) if anchor.quote.strip() else -1
        if found < 0:
            raise HTTPException(status_code=422, detail="anchor_mismatch")
        anchor = Anchor(start=found, end=found + len(anchor.quote), quote=anchor.quote)
    comment = ReviewComment(
        id=uuid.uuid4(),
        assignment_id=assignment.id,
        version_id=version.id,
        anchor=anchor.model_dump(),
        body=body.body,
    )
    db.add(comment)
    db.add(
        AuthorshipEvent(
            document_id=assignment.document_id,
            version_id=version.id,
            actor="mentor_comment",
            chars=len(body.body),
        )
    )
    assignment.status = "in_review"
    await db.commit()
    await db.refresh(comment)
    return _comment_read(comment)


@mentor_router.post("/reviews/{assignment_id}/return")
@limiter.limit(WRITE_LIMIT)
async def return_review(
    request: Request,
    assignment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    assignment = await _mentor_assignment(db, assignment_id, user)
    assignment.status = "returned"
    await db.commit()
    return {"id": str(assignment.id), "status": "returned"}


# ── Recommenders ─────────────────────────────────────────────────────────────


def _recommender_read(r: Recommender) -> RecommenderRead:
    return RecommenderRead(
        id=r.id,
        display_name=r.display_name,
        relationship=r.relationship,
        contact_email=r.contact_email,
        program_ids=list(r.program_ids or []),
        status=r.status,
        brief_md=r.brief_md,
        requested_on=r.requested_on,
        due_on=r.due_on,
        confirmed_submitted_on=r.confirmed_submitted_on,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


@router.get("/recommenders", response_model=list[RecommenderRead])
async def list_recommenders(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[RecommenderRead]:
    rows = await _all(
        db,
        select(Recommender).where(Recommender.user_id == user.id).order_by(Recommender.created_at),
    )
    return [_recommender_read(r) for r in rows]


@router.post("/recommenders", status_code=201, response_model=RecommenderRead)
@limiter.limit(WRITE_LIMIT)
async def create_recommender(
    request: Request,
    body: RecommenderCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RecommenderRead:
    rec = Recommender(
        id=uuid.uuid4(),
        user_id=user.id,
        display_name=body.display_name,
        relationship=body.relationship,
        contact_email=body.contact_email,
        program_ids=await _require_programs(db, body.program_ids),
        status=body.status,
        requested_on=body.requested_on,
        due_on=body.due_on,
        confirmed_submitted_on=body.confirmed_submitted_on,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    return _recommender_read(rec)


@router.patch("/recommenders/{recommender_id}", response_model=RecommenderRead)
@limiter.limit(WRITE_LIMIT)
async def update_recommender(
    request: Request,
    recommender_id: uuid.UUID,
    body: RecommenderUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RecommenderRead:
    rec = await _owned(db, Recommender, recommender_id, user)
    changes = _changes(body)
    for required in ("display_name", "status", "program_ids"):
        if required in changes and changes[required] is None:
            raise HTTPException(status_code=422, detail=f"{required} cannot be empty")
    if "program_ids" in changes:
        changes["program_ids"] = await _require_programs(db, changes["program_ids"])
    for field, value in changes.items():
        setattr(rec, field, value)
    await db.commit()
    await db.refresh(rec)
    return _recommender_read(rec)


@router.delete("/recommenders/{recommender_id}", status_code=204)
@limiter.limit(WRITE_LIMIT)
async def delete_recommender(
    request: Request,
    recommender_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await db.delete(await _owned(db, Recommender, recommender_id, user))
    await db.commit()


@router.post("/recommenders/{recommender_id}/brief", response_model=RecommenderRead)
@limiter.limit("10/hour")
async def draft_recommender_brief(
    request: Request,
    recommender_id: uuid.UUID,
    body: BriefRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RecommenderRead:
    """A fact sheet for the recommender from the student's own notes; never the letter."""
    rec = await _owned(db, Recommender, recommender_id, user)
    programs = await _programs(db, set(rec.program_ids or []))
    institutions = await _institutions(db, {p.institution_id for p in programs.values()})
    today = date.today()
    listed = [
        (_program_label(p, institutions), next_program_deadline(p.rounds, today)[0])
        for pid in rec.program_ids or []
        if (p := programs.get(pid))
    ]
    charge = await ai_gate.charge_ai_feature(db, user, brief.FEATURE, str(rec.id))
    try:
        data = await brief.call_model(
            db,
            brief.brief_prompt(
                relationship=rec.relationship,
                programs=[label for label, _ in listed],
                achievements=body.achievements,
                emphasis=body.emphasis,
                language=body.language,
            ),
        )
        content = brief.validate_brief(data)
        rec.brief_md = brief.render_brief(
            content, programs=listed, due_on=rec.due_on, language=body.language
        )
        await db.commit()
    except Exception as exc:
        logger.warning("recommender brief failed: %s", type(exc).__name__)
        await db.rollback()
        await ai_gate.refund_credits(db, charge)
        raise HTTPException(
            status_code=503,
            detail="Could not draft the brief right now. You were not charged.",
        ) from exc
    await db.refresh(rec)
    return _recommender_read(rec)


# ── Financial-aid offers ─────────────────────────────────────────────────────


def _offer_read(offer: AidOffer, lines: list[AidOfferLine]) -> AidOfferRead:
    return AidOfferRead(
        id=offer.id,
        program_id=offer.program_id,
        label=offer.label,
        level=offer.level,
        currency=offer.currency,
        duration_years=offer.duration_years,
        assistantship=offer.assistantship,
        years_guaranteed=offer.years_guaranteed,
        renewal_conditions=offer.renewal_conditions,
        assumptions=offer.assumptions,
        lines=[
            AidLineRead(
                id=line.id,
                year_index=line.year_index,
                kind=line.kind,
                amount=line.amount,
                is_cost=line.is_cost,
            )
            for line in sorted(lines, key=lambda x: (x.year_index, x.kind))
        ],
        created_at=offer.created_at,
        updated_at=offer.updated_at,
    )


async def _offer_lines(
    db: AsyncSession, offer_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[AidOfferLine]]:
    out: dict[uuid.UUID, list[AidOfferLine]] = {o: [] for o in offer_ids}
    if offer_ids:
        for line in await _all(
            db, select(AidOfferLine).where(AidOfferLine.offer_id.in_(offer_ids))
        ):
            out[line.offer_id].append(line)
    return out


def _check_line_years(year_indexes: list[int], duration: int) -> None:
    if any(year >= duration for year in year_indexes):
        raise HTTPException(status_code=422, detail="line year is beyond the offer duration")


def _add_lines(db: AsyncSession, offer_id: uuid.UUID, lines: list[AidLineIn]) -> list[AidOfferLine]:
    rows = [
        AidOfferLine(
            id=uuid.uuid4(),
            offer_id=offer_id,
            year_index=line.year_index,
            kind=line.kind,
            amount=line.amount,
            is_cost=funding.is_cost(line.kind),
        )
        for line in lines
    ]
    for row in rows:
        db.add(row)
    return rows


def _decimals_as_strings(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _decimals_as_strings(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decimals_as_strings(v) for v in value]
    return value


@router.get("/aid-offers", response_model=list[AidOfferRead])
async def list_aid_offers(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[AidOfferRead]:
    offers = await _all(
        db, select(AidOffer).where(AidOffer.user_id == user.id).order_by(AidOffer.created_at)
    )
    lines = await _offer_lines(db, [o.id for o in offers])
    return [_offer_read(o, lines[o.id]) for o in offers]


@router.get("/aid-offers/compare")
async def compare_aid_offers(
    view: Literal["net_cost", "phd_funding"] = "net_cost",
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Amounts are decimal strings; offers in different currencies are not converted."""
    offers = await _all(
        db, select(AidOffer).where(AidOffer.user_id == user.id).order_by(AidOffer.created_at)
    )
    lines = await _offer_lines(db, [o.id for o in offers])
    result = funding.compare(
        [
            funding.Offer(
                id=str(o.id),
                label=o.label,
                level=o.level,
                currency=o.currency,
                duration_years=o.duration_years,
                assistantship=o.assistantship,
                years_guaranteed=o.years_guaranteed,
                renewal_conditions=o.renewal_conditions,
                assumptions=o.assumptions,
                lines=tuple(
                    funding.Line(year_index=x.year_index, kind=x.kind, amount=Decimal(x.amount))
                    for x in lines[o.id]
                ),
            )
            for o in offers
        ],
        view,
    )
    return _decimals_as_strings(result)


@router.post("/aid-offers", status_code=201, response_model=AidOfferRead)
@limiter.limit(WRITE_LIMIT)
async def create_aid_offer(
    request: Request,
    body: AidOfferCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AidOfferRead:
    _check_line_years([line.year_index for line in body.lines], body.duration_years)
    if body.program_id is not None:
        await _require_catalog(db, "program", body.program_id)
    offer = AidOffer(
        id=uuid.uuid4(),
        user_id=user.id,
        program_id=body.program_id,
        label=body.label,
        level=body.level,
        currency=body.currency.upper(),
        duration_years=body.duration_years,
        assistantship=body.assistantship,
        years_guaranteed=body.years_guaranteed,
        renewal_conditions=body.renewal_conditions,
        assumptions=body.assumptions,
    )
    db.add(offer)
    await db.flush()
    lines = _add_lines(db, offer.id, body.lines)
    await db.commit()
    await db.refresh(offer)
    return _offer_read(offer, lines)


@router.patch("/aid-offers/{offer_id}", response_model=AidOfferRead)
@limiter.limit(WRITE_LIMIT)
async def update_aid_offer(
    request: Request,
    offer_id: uuid.UUID,
    body: AidOfferUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AidOfferRead:
    """Updates the offer fields that are present; ``lines``, when given, replaces every line."""
    offer = await _owned(db, AidOffer, offer_id, user)
    changes = _changes(body)
    replacement = changes.pop("lines", None)
    for required in ("label", "level", "currency", "duration_years", "assistantship"):
        if required in changes and changes[required] is None:
            raise HTTPException(status_code=422, detail=f"{required} cannot be empty")
    if changes.get("program_id") is not None:
        await _require_catalog(db, "program", changes["program_id"])
    existing = (await _offer_lines(db, [offer.id]))[offer.id]
    kept = replacement if replacement is not None else existing
    _check_line_years(
        [line.year_index for line in kept], changes.get("duration_years", offer.duration_years)
    )
    if "currency" in changes:
        changes["currency"] = changes["currency"].upper()
    for field, value in changes.items():
        setattr(offer, field, value)
    lines = existing
    if replacement is not None:
        for line in existing:
            await db.delete(line)
        lines = _add_lines(db, offer.id, replacement)
    await db.commit()
    await db.refresh(offer)
    return _offer_read(offer, lines)


@router.delete("/aid-offers/{offer_id}", status_code=204)
@limiter.limit(WRITE_LIMIT)
async def delete_aid_offer(
    request: Request,
    offer_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await db.delete(await _owned(db, AidOffer, offer_id, user))
    await db.commit()
