import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.user import CareerTrack, UserTier

# ── User ──────────────────────────────────────────────────────────────────────


class UserRead(BaseModel):
    id: uuid.UUID
    clerk_id: str
    email: str
    tier: UserTier
    stripe_customer_id: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Education entry (nested inside UserProfile) ───────────────────────────────


class EducationEntry(BaseModel):
    institution: str
    degree: str
    field_of_study: str | None = None
    graduation_date: str | None = None  # "May 2025" — freeform string from resume
    gpa: float | None = None


# ── UserProfile ───────────────────────────────────────────────────────────────

SearchStage = Literal["exploring", "applying", "interviewing", "offer"]
Timeline = Literal["this_week", "within_month", "one_to_three_months", "no_date"]
Market = Literal["us", "vietnam", "remote", "other"]


class PrepContext(BaseModel):
    """Onboarding answers that drive the personalized prep plan."""

    model_config = ConfigDict(extra="forbid")

    search_stage: SearchStage | None = None
    timeline: Timeline | None = None
    field: str | None = Field(default=None, max_length=40)
    markets: list[Market] = Field(default_factory=list, max_length=4)


class UserProfileRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str | None
    current_role: str | None
    years_experience: int | None
    career_track: CareerTrack
    target_roles: list[str]
    target_companies: list[str]
    education: list[EducationEntry]
    skills: list[str]
    background_summary: str | None
    extracted_experiences: list[str]
    inferred_strengths: list[str]
    inferred_gaps: list[str]
    goals: list[str] | None = None
    linkedin_url: str | None = None
    is_job_seeking: bool | None = None
    onboarding_completed: bool = False
    prep_context: PrepContext = Field(default_factory=PrepContext)
    # True once the caller answered or skipped the acquisition survey (user_acquisition row).
    acquisition_completed: bool = False

    model_config = {"from_attributes": True}


class UserProfileUpdate(BaseModel):
    full_name: str | None = None
    current_role: str | None = None
    years_experience: int | None = None
    career_track: CareerTrack | None = None
    target_roles: list[str] | None = None
    target_companies: list[str] | None = None
    education: list[EducationEntry] | None = None
    skills: list[str] | None = None
    background_summary: str | None = None
    goals: list[str] | None = None
    linkedin_url: str | None = None
    is_job_seeking: bool | None = None
    onboarding_completed: bool | None = None
    prep_context: PrepContext | None = None
