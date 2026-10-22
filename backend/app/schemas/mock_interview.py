"""Pydantic schemas for the mock interview API (sessions, phases, feedback)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class PhaseRead(BaseModel):
    key: str
    label: str
    minutes: int
    instructions: str
    rubric: list[str]


class ProblemRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    difficulty: str
    category: str | None
    is_free: bool


class TrackCardRead(BaseModel):
    slug: str
    title: str
    description: str
    icon: str | None
    is_popular: bool = False
    problem_count: int = 0
    minutes_per_problem: int = 30
    sample_problem_titles: list[str] = []


class PhaseAnswerRead(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    phase_key: str
    user_answer: str
    ai_feedback: dict | None
    score: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


class InterviewSessionRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    problem_id: uuid.UUID
    track_slug: str
    status: str
    current_phase_key: str | None
    final_report: dict | None
    started_at: datetime
    completed_at: datetime | None
    problem: ProblemRead
    phases: list[PhaseRead]
    answers: list[PhaseAnswerRead] = []

    model_config = {"from_attributes": True}


class CreateSessionRequest(BaseModel):
    problem_id: uuid.UUID | None = None
    problem_slug: str | None = None


class SubmitPhaseRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=20000)


class AskInterviewerRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    phase_key: str | None = None


class AskInterviewerResponse(BaseModel):
    reply: str


class PhaseFeedback(BaseModel):
    score: int
    strengths: list[str]
    gaps: list[str]
    suggestion: str
    referenced_lesson_slugs: list[str] = []


class FinalReport(BaseModel):
    overall_score: int
    total_phases: int
    completed_phases: int
    summary: str
    strengths: list[str]
    next_steps: list[str]
    recommended_lessons: list[str] = []
    per_phase_scores: dict[str, int] = {}


# ── Tailored mock (job description + resume) ─────────────────────────────────


class TailoredMockRequest(BaseModel):
    job_description: str = Field(min_length=80, max_length=20000)
    resume_id: uuid.UUID | None = None
    question_count: int = Field(5, ge=3, le=8)


class TailoredQuestion(BaseModel):
    key: str
    kind: str
    question: str
    good_answer_covers: list[str]
    minutes: int


class TailoredPlan(BaseModel):
    role_title: str
    company: str | None
    focus_areas: list[str]
    questions: list[TailoredQuestion]


class TailoredGradeRequest(BaseModel):
    job_description: str = Field(min_length=80, max_length=20000)
    question: str = Field(min_length=5, max_length=1000)
    good_answer_covers: list[str] = Field(default_factory=list, max_length=6)
    answer: str = Field(min_length=1, max_length=8000)
