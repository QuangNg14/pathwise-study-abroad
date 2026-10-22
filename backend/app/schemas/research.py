"""Request models for the research route. Free text is stripped of control characters."""

from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.feedback import strip_control_chars

WatchlistStatus = Literal["saved", "emailed", "replied", "meeting", "declined", "not_taking"]
_TOPIC_ID = re.compile(r"^T\d{3,8}$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")


def clean(value: str) -> str:
    return strip_control_chars(value).strip()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AdvisorSearchIn(Strict):
    topic_ids: list[str] = Field(min_length=1, max_length=3)
    countries: list[str] = Field(default_factory=list, max_length=10)
    institutions: list[str] = Field(default_factory=list, max_length=20)
    career_stage_pref: Literal["any", "early", "established"] = "any"

    @field_validator("topic_ids")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        ids = list(dict.fromkeys(t.strip().rstrip("/").rsplit("/", 1)[-1].upper() for t in v))
        if not all(_TOPIC_ID.match(t) for t in ids):
            raise ValueError("topic ids look like T11273")
        return ids

    @field_validator("countries")
    @classmethod
    def _countries(cls, v: list[str]) -> list[str]:
        codes = list(dict.fromkeys(c.strip().upper() for c in v))
        if not all(_COUNTRY.match(c) for c in codes):
            raise ValueError("countries are ISO 3166 alpha-2 codes such as US")
        return codes

    @field_validator("institutions")
    @classmethod
    def _institutions(cls, v: list[str]) -> list[str]:
        names = [clean(n)[:200] for n in v]
        return [n for n in names if n]


class SummaryIn(Strict):
    language: Literal["vi", "en"] = "vi"


class WatchlistCreate(Strict):
    openalex_author_id: str = Field(pattern=r"^A\d{4,12}$")
    fit_note: str | None = Field(default=None, max_length=2000)

    @field_validator("fit_note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return clean(v) or None if v is not None else None


class WatchlistUpdate(Strict):
    status: WatchlistStatus | None = None
    fit_note: str | None = Field(default=None, max_length=2000)
    follow_up_due: date | None = None

    @field_validator("fit_note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return clean(v) or None if v is not None else None


class CitedWork(Strict):
    title: str = Field(min_length=3, max_length=500)
    url: str | None = Field(default=None, max_length=500)
    doi: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return clean(v)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if not v or not v.strip():
            return None
        v = v.strip()
        if not v.startswith(("https://", "http://")):
            raise ValueError("url must start with https://")
        return v

    @field_validator("doi")
    @classmethod
    def _doi(cls, v: str | None) -> str | None:
        return clean(v) or None if v else None


class OutreachFields(Strict):
    subject: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=6000)
    personal_paragraph: str = Field(default="", max_length=3000)
    cited_works: list[CitedWork] = Field(default_factory=list, max_length=5)

    @field_validator("subject", "body", "personal_paragraph")
    @classmethod
    def _text(cls, v: str) -> str:
        return clean(v)


class OutreachCreate(OutreachFields):
    watchlist_id: uuid.UUID
    is_follow_up: bool = False


class OutreachUpdate(Strict):
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=6000)
    personal_paragraph: str | None = Field(default=None, max_length=3000)
    cited_works: list[CitedWork] | None = Field(default=None, max_length=5)

    @field_validator("subject", "body", "personal_paragraph")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        return clean(v) if v is not None else None


class CitationCheckIn(Strict):
    text: str = Field(min_length=10, max_length=30000)

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        return strip_control_chars(v)
