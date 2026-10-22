"""Request and response models for the /apply router."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.api.feedback import strip_control_chars

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean(value: str) -> str:
    return strip_control_chars(value).strip()


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return _clean(value) or None


def _email(value: str | None) -> str | None:
    value = _clean_optional(value)
    if value is not None and not _EMAIL_RE.match(value):
        raise ValueError("invalid email address")
    return value.lower() if value else None


Text = Annotated[str, AfterValidator(_clean)]
OptText = Annotated[str | None, AfterValidator(_clean_optional)]
Email = Annotated[str | None, AfterValidator(_email)]

ShortlistKind = Literal["program", "institution", "scholarship"]
Tier = Literal["reach", "target", "likely"]
ShortlistStatus = Literal[
    "considering",
    "applying",
    "submitted",
    "interview",
    "admitted",
    "waitlisted",
    "rejected",
    "declined",
    "enrolled",
]
DocumentKind = Literal[
    "common_app_main",
    "supplement",
    "why_us",
    "sop",
    "personal_statement",
    "research_statement",
    "diversity_statement",
    "writing_sample",
    "cv_ref",
]
RecommenderStatus = Literal["planned", "asked", "agreed", "declined", "submitted"]
Level = Literal["bachelor", "master", "phd"]
Assistantship = Literal["ta", "ra", "fellowship", "none"]
LineKind = Literal[
    "tuition",
    "fees",
    "housing",
    "insurance",
    "travel",
    "living",
    "grant",
    "scholarship",
    "stipend",
    "tuition_waiver",
    "loan",
    "work",
]
Language = Literal["en", "vi"]

BODY_MAX_CHARS = 20_000


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── Shortlist ────────────────────────────────────────────────────────────────


class ShortlistCreate(_In):
    kind: ShortlistKind
    ref_id: uuid.UUID
    tier: Tier | None = None
    status: ShortlistStatus = "considering"
    notes: OptText = Field(default=None, max_length=2000)


class ShortlistUpdate(_In):
    tier: Tier | None = None
    status: ShortlistStatus | None = None
    notes: OptText = Field(default=None, max_length=2000)


class ShortlistItemRead(BaseModel):
    id: uuid.UUID
    kind: str
    ref_id: uuid.UUID
    tier: str | None
    status: str
    notes: str | None
    name: str
    institution_name: str | None
    level: str | None
    next_deadline: date | None
    deadline_name: str | None
    documents: int
    recommenders: int
    missing: list[str]
    created_at: datetime | None
    updated_at: datetime | None


class CatalogHit(BaseModel):
    kind: ShortlistKind
    id: uuid.UUID
    name: str
    institution_name: str | None
    level: str | None


# ── Documents and versions ───────────────────────────────────────────────────


class DocumentCreate(_In):
    kind: DocumentKind
    title: Text = Field(default="", max_length=200)
    program_id: uuid.UUID | None = None
    resume_id: uuid.UUID | None = None
    prompt_text: OptText = Field(default=None, max_length=4000)
    word_limit: int | None = Field(default=None, ge=1, le=10_000)


class DocumentUpdate(_In):
    title: Text | None = Field(default=None, max_length=200)
    program_id: uuid.UUID | None = None
    resume_id: uuid.UUID | None = None
    prompt_text: OptText = Field(default=None, max_length=4000)
    word_limit: int | None = Field(default=None, ge=1, le=10_000)


class VersionCreate(_In):
    body: str = Field(max_length=BODY_MAX_CHARS)
    paste_chars: int = Field(default=0, ge=0, le=1_000_000)
    typed_chars: int = Field(default=0, ge=0, le=1_000_000)

    @field_validator("body")
    @classmethod
    def _strip(cls, value: str) -> str:
        return strip_control_chars(value)


class VersionSummary(BaseModel):
    id: uuid.UUID
    word_count: int
    created_by: str
    created_at: datetime | None
    has_coach_feedback: bool


class VersionRead(VersionSummary):
    body: str
    coach_feedback: dict[str, Any] | None
    coach_rubric_version: str | None


class DocumentRead(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    program_id: uuid.UUID | None
    program_name: str | None
    resume_id: uuid.UUID | None
    prompt_text: str | None
    word_limit: int | None
    current_version_id: uuid.UUID | None
    word_count: int | None
    created_at: datetime | None
    updated_at: datetime | None


class DocumentDetail(DocumentRead):
    current_version: VersionRead | None


class AuthorshipTotals(BaseModel):
    events: int
    chars: int


class AuthorshipEventRead(BaseModel):
    actor: str
    chars: int
    at: datetime | None
    version_id: uuid.UUID | None


class AuthorshipSummary(BaseModel):
    totals: dict[str, AuthorshipTotals]
    pasted_share: float | None
    events: list[AuthorshipEventRead]


# ── Coach ────────────────────────────────────────────────────────────────────


class CoachRequest(_In):
    version_id: uuid.UUID | None = None
    professor_names: list[Annotated[Text, Field(max_length=120)]] = Field(
        default_factory=list, max_length=10
    )
    language: Language = "en"


class Anchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: int = Field(ge=0, le=BODY_MAX_CHARS)
    end: int = Field(ge=1, le=BODY_MAX_CHARS)
    quote: str = Field(max_length=1000)


class CoachComment(BaseModel):
    sentence_index: int | None
    anchor: Anchor | None
    criterion: str
    kind: Literal["comment", "question"]
    text: str
    code: str | None
    vars: dict[str, int | str] | None
    source: Literal["ai", "rule"]


class RubricItem(BaseModel):
    criterion: str
    level: Literal["strong", "developing", "missing"]
    note: str
    code: str | None


class FacultyCandidate(BaseModel):
    display_name: str
    institutions: list[str]
    source_url: str | None


class FacultyFit(BaseModel):
    name: str
    institution: str | None
    status: Literal[
        "listed_at_target",
        "check_official_page",
        "not_found",
        "could_not_check",
        "no_target_program",
    ]
    candidates: list[FacultyCandidate]


class CoachResult(BaseModel):
    version_id: uuid.UUID
    rubric_version: str
    comments: list[CoachComment]
    rubric: list[RubricItem]
    questions: list[str]
    word_count: int
    word_limit: int | None
    faculty_fit: list[FacultyFit]
    free_trial: bool
    credits_charged: int
    language: Language
    created_at: datetime


class CoachStatus(BaseModel):
    consented: bool
    free_trial_available: bool
    cost: int


# ── Private mentor review ────────────────────────────────────────────────────


class ReviewRequest(_In):
    mentor_email: Annotated[str, AfterValidator(_email)] = Field(min_length=3, max_length=320)
    due_at: datetime | None = None


class ReviewCommentCreate(_In):
    version_id: uuid.UUID
    anchor: Anchor
    body: Text = Field(min_length=1, max_length=2000)


class ReviewCommentRead(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    anchor: dict[str, Any]
    body: str
    created_at: datetime | None


class StudentReviewRead(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    mentor_email: str | None
    round: int
    status: str
    due_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime | None
    comments: list[ReviewCommentRead]


class MentorAssignmentRead(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    document_kind: str
    student_email: str | None
    round: int
    status: str
    due_at: datetime | None
    created_at: datetime | None


class ReviewVersionRead(BaseModel):
    id: uuid.UUID
    body: str
    word_count: int
    created_at: datetime | None


class MentorReviewDetail(BaseModel):
    assignment: MentorAssignmentRead
    prompt_text: str | None
    word_limit: int | None
    version: ReviewVersionRead | None
    comments: list[ReviewCommentRead]


# ── Recommenders ─────────────────────────────────────────────────────────────


class RecommenderCreate(_In):
    display_name: Text = Field(min_length=1, max_length=200)
    relationship: OptText = Field(default=None, max_length=100)
    contact_email: Email = Field(default=None, max_length=320)
    program_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    status: RecommenderStatus = "planned"
    requested_on: date | None = None
    due_on: date | None = None
    confirmed_submitted_on: date | None = None


class RecommenderUpdate(_In):
    display_name: Text | None = Field(default=None, min_length=1, max_length=200)
    relationship: OptText = Field(default=None, max_length=100)
    contact_email: Email = Field(default=None, max_length=320)
    program_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    status: RecommenderStatus | None = None
    requested_on: date | None = None
    due_on: date | None = None
    confirmed_submitted_on: date | None = None
    brief_md: OptText = Field(default=None, max_length=8000)


class RecommenderRead(BaseModel):
    id: uuid.UUID
    display_name: str
    relationship: str | None
    contact_email: str | None
    program_ids: list[uuid.UUID]
    status: str
    brief_md: str | None
    requested_on: date | None
    due_on: date | None
    confirmed_submitted_on: date | None
    created_at: datetime | None
    updated_at: datetime | None


class BriefRequest(_In):
    achievements: Text = Field(min_length=20, max_length=4000)
    emphasis: Text = Field(default="", max_length=2000)
    language: Language = "en"


# ── Financial-aid offers ─────────────────────────────────────────────────────

Amount = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class AidLineIn(_In):
    year_index: int = Field(default=0, ge=0, le=7)
    kind: LineKind
    amount: Amount


class AidOfferCreate(_In):
    program_id: uuid.UUID | None = None
    label: Text = Field(min_length=1, max_length=200)
    level: Level
    currency: str = Field(default="USD", pattern=r"^[A-Za-z]{3}$")
    duration_years: int = Field(default=1, ge=1, le=8)
    assistantship: Assistantship = "none"
    years_guaranteed: int | None = Field(default=None, ge=0, le=8)
    renewal_conditions: OptText = Field(default=None, max_length=2000)
    assumptions: OptText = Field(default=None, max_length=2000)
    lines: list[AidLineIn] = Field(default_factory=list, max_length=200)


class AidOfferUpdate(_In):
    program_id: uuid.UUID | None = None
    label: Text | None = Field(default=None, min_length=1, max_length=200)
    level: Level | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    duration_years: int | None = Field(default=None, ge=1, le=8)
    assistantship: Assistantship | None = None
    years_guaranteed: int | None = Field(default=None, ge=0, le=8)
    renewal_conditions: OptText = Field(default=None, max_length=2000)
    assumptions: OptText = Field(default=None, max_length=2000)
    lines: list[AidLineIn] | None = Field(default=None, max_length=200)


class AidLineRead(BaseModel):
    id: uuid.UUID
    year_index: int
    kind: str
    amount: Decimal
    is_cost: bool


class AidOfferRead(BaseModel):
    id: uuid.UUID
    program_id: uuid.UUID | None
    label: str
    level: str
    currency: str
    duration_years: int
    assistantship: str
    years_guaranteed: int | None
    renewal_conditions: str | None
    assumptions: str | None
    lines: list[AidLineRead]
    created_at: datetime | None
    updated_at: datetime | None
