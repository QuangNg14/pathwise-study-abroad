"""Schemas for question solutions shown on detail pages and edited in the review queue."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class SolutionRead(BaseModel):
    """Solution block attached to question, practice, OA and company-prep detail responses."""

    id: uuid.UUID
    status: str
    is_ai_generated: bool
    approach: str
    solution_md: str
    complexity: str | None = None
    pitfalls: str | None = None
    follow_ups: list[str] = []
    language: str | None = None
    reviewed_at: datetime | None = None
    updated_at: datetime | None = None


class SolutionReviewItem(SolutionRead):
    source_table: str
    source_id: uuid.UUID
    question_title: str | None = None
    career_track: str | None = None
    generated_by: str | None = None
    vault_refs: list[str] = []
    created_at: datetime | None = None


class SolutionUpdate(BaseModel):
    approach: str | None = Field(None, min_length=1)
    solution_md: str | None = Field(None, min_length=1)
    complexity: str | None = None
    pitfalls: str | None = None
    follow_ups: list[str] | None = None
    language: str | None = Field(None, max_length=20)
