"""Request models for the undergrad admissions studio (Common App field limits)."""

import unicodedata
import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.api.feedback import strip_control_chars
from app.services.admissions import (
    GRADE_LEVELS,
    ActivityCategory,
    BudgetBand,
    GpaBand,
    HonorLevel,
)


def clean_line(value: object) -> object:
    """Single-line text as Common App counts it: NFC, no control characters, single spaces."""
    if not isinstance(value, str):
        return value
    return " ".join(unicodedata.normalize("NFC", strip_control_chars(value)).split())


def _grades(value: list[int]) -> list[int]:
    if any(g not in GRADE_LEVELS for g in value):
        raise ValueError("grades must be 9, 10, 11, 12 or 13 (post-graduate)")
    return sorted(set(value))


class ActivityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ActivityCategory
    role: str = Field("", max_length=50)
    org: str = Field("", max_length=100)
    grades: list[int] = Field(default_factory=list, max_length=5)
    hours_week: int | None = Field(None, ge=0, le=168)
    weeks_year: int | None = Field(None, ge=0, le=52)
    desc_150: str = Field("", max_length=150)
    impact_metric: str | None = Field(None, max_length=200)

    _clean = field_validator("role", "org", "desc_150", "impact_metric", mode="before")(clean_line)
    _check_grades = field_validator("grades")(_grades)


class HonorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    level: HonorLevel
    grades: list[int] = Field(default_factory=list, max_length=5)

    _clean = field_validator("title", mode="before")(clean_line)
    _check_grades = field_validator("grades")(_grades)


class ActivityOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


class ExamScoresIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sat: int | None = Field(None, ge=400, le=1600)
    act: int | None = Field(None, ge=1, le=36)
    ielts: float | None = Field(None, ge=0, le=9)
    toefl: int | None = Field(None, ge=0, le=120)
    duolingo: int | None = Field(None, ge=10, le=160)


CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2}$", to_upper=True)]
FieldTerm = Annotated[str, StringConstraints(min_length=2, max_length=80)]


class SchoolListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gpa_band: GpaBand
    test_scores: ExamScoresIn | None = None
    budget_band: BudgetBand
    countries: list[CountryCode] = Field(default_factory=list, max_length=10)
    intended_fields: list[FieldTerm] = Field(default_factory=list, max_length=5)
    institution_ids: list[uuid.UUID] | None = Field(None, max_length=30)

    @field_validator("intended_fields", mode="before")
    @classmethod
    def _clean_fields(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        return [clean_line(v) for v in value]
