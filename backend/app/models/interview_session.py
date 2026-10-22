"""SQLAlchemy models for mock interview sessions and per-phase answers."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class InterviewStatus(str, enum.Enum):
    in_progress = "in_progress"
    completed = "completed"
    abandoned = "abandoned"


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    problem_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("practice_problems.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    track_slug: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[InterviewStatus] = mapped_column(
        SAEnum(InterviewStatus, name="interview_status", create_type=False),
        nullable=False,
        default=InterviewStatus.in_progress,
        index=True,
    )
    current_phase_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    final_report: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    phase_answers: Mapped[list[InterviewPhaseAnswer]] = relationship(
        "InterviewPhaseAnswer",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewPhaseAnswer.created_at",
    )


class InterviewPhaseAnswer(Base):
    __tablename__ = "interview_phase_answers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    phase_key: Mapped[str] = mapped_column(String(60), nullable=False)
    user_answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_feedback: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (sa.UniqueConstraint("session_id", "phase_key"),)

    session: Mapped[InterviewSession] = relationship(
        "InterviewSession", back_populates="phase_answers"
    )
