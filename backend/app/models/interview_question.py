import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.user import CareerTrack


class InterviewQuestion(Base):
    """Crawled interview experiences from 1point3acres per company."""

    __tablename__ = "interview_questions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    career_track: Mapped[CareerTrack] = mapped_column(
        SAEnum(CareerTrack, name="career_track", create_type=False),
        nullable=False,
        index=True,
    )
    company: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    role_category: Mapped[str | None] = mapped_column(String(200), nullable=True)
    year_range: Mapped[str | None] = mapped_column(String(50), nullable=True)
    degree_level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    interview_stage: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(50), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(50), nullable=True)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_thread_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding: Mapped[list | None] = mapped_column(Vector(1536), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationship to structured question details
    details: Mapped[list["InterviewQuestionDetail"]] = relationship(
        "InterviewQuestionDetail", back_populates="narrative", cascade="all, delete-orphan"
    )


class InterviewQuestionDetail(Base):
    """Individual structured Q&A extracted from interview narratives."""

    __tablename__ = "interview_question_details"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    narrative_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interview_questions.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    source_question_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    company: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    career_track: Mapped[CareerTrack] = mapped_column(
        SAEnum(CareerTrack, name="career_track", create_type=False),
        nullable=False,
    )
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    language: Mapped[str] = mapped_column(String(30), default="")
    title: Mapped[str] = mapped_column(Text, nullable=False)
    full_description: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), default="")
    leetcode_number: Mapped[int] = mapped_column(Integer, default=0)
    hints: Mapped[list] = mapped_column(JSONB, default=list)
    solutions: Mapped[list] = mapped_column(JSONB, default=list)
    followups: Mapped[list] = mapped_column(JSONB, default=list)
    related_topics: Mapped[list] = mapped_column(JSONB, default=list)
    embedding: Mapped[list | None] = mapped_column(Vector(1536), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationship back to parent narrative
    narrative: Mapped[InterviewQuestion | None] = relationship(
        "InterviewQuestion", back_populates="details"
    )
