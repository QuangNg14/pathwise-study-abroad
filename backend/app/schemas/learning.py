import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.solution import SolutionRead

# ── Learning Track ──────────────────────────────────────────────────────────────


class LearningTrackRead(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    description: str
    icon: str | None
    order: int
    career_track: str
    is_active: bool
    module_count: int = 0
    completed_lessons: int = 0
    total_lessons: int = 0

    model_config = {"from_attributes": True}


# ── Learning Module ─────────────────────────────────────────────────────────────


class LearningLessonSummary(BaseModel):
    id: uuid.UUID
    module_id: uuid.UUID
    title: str
    slug: str
    order: int
    is_free: bool
    estimated_minutes: int | None
    is_completed: bool = False

    model_config = {"from_attributes": True}


class LearningModuleRead(BaseModel):
    id: uuid.UUID
    track_id: uuid.UUID
    title: str
    slug: str
    description: str | None
    order: int
    is_free: bool
    estimated_minutes: int | None
    lessons: list[LearningLessonSummary] = []

    model_config = {"from_attributes": True}


class TrackDetailRead(LearningTrackRead):
    modules: list[LearningModuleRead] = []


# ── Learning Lesson ─────────────────────────────────────────────────────────────


class LearningLessonRead(BaseModel):
    id: uuid.UUID
    module_id: uuid.UUID
    title: str
    slug: str
    order: int
    is_free: bool
    estimated_minutes: int | None
    content: str
    is_completed: bool = False

    model_config = {"from_attributes": True}


# ── User Progress ───────────────────────────────────────────────────────────────


class UserProgressSummary(BaseModel):
    total_lessons: int = 0
    completed_lessons: int = 0
    completion_percentage: float = 0.0
    tracks: list["TrackProgress"] = []


class TrackProgress(BaseModel):
    track_slug: str
    track_title: str
    completed: int = 0
    total: int = 0


# ── Practice ────────────────────────────────────────────────────────────────────


class PracticeProblemRead(BaseModel):
    id: uuid.UUID
    track_id: uuid.UUID
    title: str
    difficulty: str
    category: str | None
    hints: list = []
    is_free: bool

    model_config = {"from_attributes": True}


class PracticeProblemDetail(BaseModel):
    id: uuid.UUID
    track_id: uuid.UUID
    title: str
    description: str
    difficulty: str
    category: str | None
    hints: list = []
    solution_guide: str | None
    is_free: bool
    solution: SolutionRead | None = None
    solution_locked: bool = False
    # None when there is no solution; see services.solution_reveals.reveal_state.
    solution_reveal: dict[str, Any] | None = None

    model_config = {"from_attributes": True}


class PracticeSubmitRequest(BaseModel):
    answer: str


class PracticeSubmissionRead(BaseModel):
    id: uuid.UUID
    problem_id: uuid.UUID
    answer: str
    ai_feedback: str | None
    score: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Company Guides ──────────────────────────────────────────────────────────────


class CompanyGuideRead(BaseModel):
    id: uuid.UUID
    company: str
    track_id: uuid.UUID
    title: str
    content: str
    sections: list = []
    is_free: bool

    model_config = {"from_attributes": True}
