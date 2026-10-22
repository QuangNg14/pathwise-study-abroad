import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SolutionStatus(str, enum.Enum):
    ai_pending_review = "ai_pending_review"
    expert_approved = "expert_approved"
    rejected = "rejected"


class QuestionSolution(Base):
    """Worked solution for one question-bank item, kept apart from the source row for review."""

    __tablename__ = "question_solutions"
    __table_args__ = (UniqueConstraint("source_table", "source_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_table: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    approach: Mapped[str] = mapped_column(Text, nullable=False)
    solution_md: Mapped[str] = mapped_column(Text, nullable=False)
    complexity: Mapped[str | None] = mapped_column(Text, nullable=True)
    pitfalls: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_ups: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SolutionStatus.ai_pending_review.value,
        server_default=SolutionStatus.ai_pending_review.value,
    )
    generated_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vault_refs: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, onupdate=func.now()
    )
