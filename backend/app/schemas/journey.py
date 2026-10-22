"""Request models for the study-abroad journey endpoints."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.feedback import strip_control_chars

JourneyGoalName = Literal["job", "undergrad", "master", "phd", "ai_skills"]
JourneyStage = Literal["exploring", "preparing", "applying", "submitted", "deciding"]
BudgetBand = Literal["lt_10k", "10k_25k", "25k_50k", "50k_plus", "need_full_funding"]
WaitlistPillarName = Literal["undergrad", "master", "phd", "ai_work"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
_INTAKE_RE = re.compile(r"^(spring|summer|fall|winter)_20\d{2}$")


class JourneyProfileIn(BaseModel):
    """Partial update; birth_year is always required so the minor gate runs first."""

    model_config = ConfigDict(extra="forbid")

    birth_year: int = Field(ge=1900, le=2100)
    consent: bool = False
    goal: JourneyGoalName | None = None
    stage: JourneyStage | None = None
    target_countries: list[str] | None = Field(default=None, max_length=10)
    intake_term: str | None = Field(default=None, max_length=20)
    fields: list[str] | None = Field(default=None, max_length=10)
    budget_band: BudgetBand | None = None

    @field_validator("target_countries")
    @classmethod
    def _countries(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        codes = [c.strip().upper() for c in value]
        if any(not _COUNTRY_RE.match(c) for c in codes):
            raise ValueError("target_countries must be ISO 3166-1 alpha-2 codes")
        return list(dict.fromkeys(codes))

    @field_validator("intake_term")
    @classmethod
    def _intake(cls, value: str | None) -> str | None:
        if value is not None and not _INTAKE_RE.match(value):
            raise ValueError("intake_term must look like fall_2027")
        return value

    @field_validator("fields")
    @classmethod
    def _fields(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [strip_control_chars(f).strip() for f in value]
        if any(not f or len(f) > 80 for f in cleaned):
            raise ValueError("each field must be 1 to 80 characters")
        return list(dict.fromkeys(cleaned))


class StepUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: bool


class WaitlistIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=320)
    pillar: WaitlistPillarName
    role: Literal["student", "parent"]
    is_adult_confirmed: bool
    locale: Literal["vi", "en"] | None = None
    source: str | None = Field(default=None, max_length=100)
    # Honeypot: hidden in the form, so only bots fill it.
    website: str | None = Field(default=None, max_length=500)

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: object) -> object:
        return strip_control_chars(value).strip().lower() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def _valid_email(cls, value: str) -> str:
        if not _EMAIL_RE.match(value):
            raise ValueError("invalid email address")
        return value

    @field_validator("is_adult_confirmed")
    @classmethod
    def _adult(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("adult_confirmation_required")
        return value

    @field_validator("source", mode="before")
    @classmethod
    def _clean_source(cls, value: object) -> object:
        if isinstance(value, str):
            value = strip_control_chars(value).strip()
            return value or None
        return value
