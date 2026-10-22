"""Personal data export (GDPR Art. 15 access, Art. 20 portability).

Every query is scoped to the requesting user's id; rows are serialized column by column
so new columns appear in the export without code changes.
"""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import Select, TextClause, func, inspect, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acquisition import UserAcquisition
from app.models.admissions import Activity, Honor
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
from app.models.consent import UserConsent
from app.models.content_view import ContentView
from app.models.credit_transaction import CreditTransaction
from app.models.interview_session import InterviewPhaseAnswer, InterviewSession
from app.models.journey import CourseEntitlement, GuardianLink, JourneyProfile, JourneyWaitlist
from app.models.learning import PracticeSubmission, UserProgress
from app.models.moderation import ContentReport, UserBlock
from app.models.newsletter import NewsletterSubscriber
from app.models.payos_transaction import PayOSTransaction
from app.models.research import AdvisorWatchlist, CitationCheck, OutreachDraft
from app.models.resume import Resume, ResumeSnapshot
from app.models.sepay_transaction import SePayTransaction
from app.models.user import User, UserProfile
from app.models.user_role import UserRole
from app.models.v5_job_search import JobApplication

EXPORT_FORMAT_VERSION = 1


def _row(obj: Any) -> dict[str, Any]:
    return {attr.key: getattr(obj, attr.key) for attr in inspect(obj).mapper.column_attrs}


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (bytes, bytearray)):
        return None
    return str(value)


def export_queries(user_id: uuid.UUID, email: str | None = None) -> dict[str, Select]:
    """Section name -> query. Every query is filtered to ``user_id`` (newsletter also by email)."""
    subscriber_match = NewsletterSubscriber.user_id == user_id
    waitlist_match = JourneyWaitlist.user_id == user_id
    if email:
        # Footer signups are stored by address only, without a user_id.
        subscriber_match = or_(subscriber_match, NewsletterSubscriber.email == email.lower())
        waitlist_match = or_(waitlist_match, func.lower(JourneyWaitlist.email) == email.lower())
    own_documents = select(ApplicationDocument.id).where(ApplicationDocument.user_id == user_id)
    own_reviews = select(ReviewAssignment.id).where(
        or_(
            ReviewAssignment.student_user_id == user_id,
            ReviewAssignment.mentor_user_id == user_id,
        )
    )
    return {
        "user": select(User).where(User.id == user_id),
        "profile": select(UserProfile).where(UserProfile.user_id == user_id),
        "roles": select(UserRole).where(UserRole.user_id == user_id),
        "resumes": select(Resume).where(Resume.user_id == user_id),
        "resume_snapshots": select(ResumeSnapshot)
        .join(Resume, ResumeSnapshot.resume_id == Resume.id)
        .where(Resume.user_id == user_id),
        "applications": select(JobApplication).where(JobApplication.user_id == user_id),
        "consents": select(UserConsent).where(UserConsent.user_id == user_id),
        "credit_transactions": select(CreditTransaction).where(
            CreditTransaction.user_id == user_id
        ),
        "sepay_transactions": select(SePayTransaction).where(SePayTransaction.user_id == user_id),
        "payos_transactions": select(PayOSTransaction).where(PayOSTransaction.user_id == user_id),
        "interview_sessions": select(InterviewSession).where(InterviewSession.user_id == user_id),
        "interview_phase_answers": select(InterviewPhaseAnswer)
        .join(InterviewSession, InterviewPhaseAnswer.session_id == InterviewSession.id)
        .where(InterviewSession.user_id == user_id),
        "practice_submissions": select(PracticeSubmission).where(
            PracticeSubmission.user_id == user_id
        ),
        "learning_progress": select(UserProgress).where(UserProgress.user_id == user_id),
        "reports_filed": select(ContentReport).where(ContentReport.reporter_id == user_id),
        "blocks": select(UserBlock).where(UserBlock.blocker_id == user_id),
        "content_views": select(ContentView).where(ContentView.user_id == user_id),
        "newsletter_subscriptions": select(NewsletterSubscriber).where(subscriber_match),
        "acquisition": select(UserAcquisition).where(UserAcquisition.user_id == user_id),
        "journey_profile": select(JourneyProfile).where(JourneyProfile.user_id == user_id),
        "journey_waitlist": select(JourneyWaitlist).where(waitlist_match),
        "guardian_links": select(GuardianLink).where(
            or_(GuardianLink.guardian_user_id == user_id, GuardianLink.student_user_id == user_id)
        ),
        "entitlements": select(CourseEntitlement).where(CourseEntitlement.user_id == user_id),
        "advisor_watchlist": select(AdvisorWatchlist).where(AdvisorWatchlist.user_id == user_id),
        "outreach_drafts": select(OutreachDraft).where(OutreachDraft.user_id == user_id),
        "citation_checks": select(CitationCheck).where(CitationCheck.user_id == user_id),
        "shortlist": select(ShortlistItem).where(ShortlistItem.user_id == user_id),
        "application_documents": select(ApplicationDocument).where(
            ApplicationDocument.user_id == user_id
        ),
        "document_versions": select(DocumentVersion).where(
            DocumentVersion.document_id.in_(own_documents)
        ),
        "authorship_events": select(AuthorshipEvent).where(
            AuthorshipEvent.document_id.in_(own_documents)
        ),
        "review_assignments": select(ReviewAssignment).where(ReviewAssignment.id.in_(own_reviews)),
        "review_comments": select(ReviewComment).where(
            ReviewComment.assignment_id.in_(own_reviews)
        ),
        "recommenders": select(Recommender).where(Recommender.user_id == user_id),
        "aid_offers": select(AidOffer).where(AidOffer.user_id == user_id),
        "aid_offer_lines": select(AidOfferLine)
        .join(AidOffer, AidOfferLine.offer_id == AidOffer.id)
        .where(AidOffer.user_id == user_id),
        "activities": select(Activity).where(Activity.user_id == user_id),
        "honors": select(Honor).where(Honor.user_id == user_id),
    }


def raw_export_queries(user_id: uuid.UUID) -> dict[str, TextClause]:
    """Sections for tables without an ORM model; every query is filtered to ``user_id``."""
    return {
        "resume_contributions": text(
            "SELECT * FROM resume_contributions WHERE user_id = :uid ORDER BY created_at"
        ).bindparams(uid=user_id),
    }


async def collect_personal_data(
    db: AsyncSession, user_id: uuid.UUID, email: str | None = None
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "format_version": EXPORT_FORMAT_VERSION,
        "generated_at": datetime.now(UTC),
        "user_id": user_id,
    }
    for name, query in export_queries(user_id, email).items():
        rows = [_row(obj) for obj in (await db.execute(query)).scalars().all()]
        data[name] = (rows[0] if rows else None) if name in ("user", "profile") else rows
    for name, raw in raw_export_queries(user_id).items():
        data[name] = [dict(r) for r in (await db.execute(raw)).mappings().all()]
    return data


def stream_json(data: dict[str, Any]) -> Iterator[str]:
    """Serialize one top-level section at a time so large exports are not built as one string."""
    yield "{"
    for i, (key, value) in enumerate(data.items()):
        prefix = "," if i else ""
        yield f"{prefix}{json.dumps(key)}:{json.dumps(value, default=_json_default)}"
    yield "}"
