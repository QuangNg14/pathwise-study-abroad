import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.user import CareerTrack

if TYPE_CHECKING:
    from app.models.user import User


class TemplateId(str, enum.Enum):
    jakes = "jakes"
    sb2nov = "sb2nov"
    engineeringresumes = "engineeringresumes"


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String, nullable=False, default="Untitled Resume")
    career_track: Mapped[CareerTrack] = mapped_column(
        SAEnum(CareerTrack, name="career_track", create_type=False),
        nullable=False,
    )
    template_id: Mapped[TemplateId] = mapped_column(
        SAEnum(TemplateId, name="template_id", create_type=False),
        default=TemplateId.jakes,
        nullable=False,
    )
    # Pasted job description for JD-matched ATS scoring (Pro tier)
    target_jd: Mapped[str | None] = mapped_column(Text, nullable=True)
    # R2 URL of the original uploaded file (PDF or DOCX), if resume was created via upload
    original_file_url: Mapped[str | None] = mapped_column(String, nullable=True)

    # Full resume content stored as JSONB: list[Section] (see schemas/resume.py)
    sections: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    ats_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="resumes")
    snapshots: Mapped[list["ResumeSnapshot"]] = relationship(
        "ResumeSnapshot",
        back_populates="resume",
        cascade="all, delete-orphan",
        order_by="ResumeSnapshot.created_at.desc()",
    )


class ResumeSnapshot(Base):
    """Named point-in-time snapshot of a resume (versioning feature)."""

    __tablename__ = "resume_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String, nullable=False)  # e.g. "Before Google interview"
    sections_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    resume: Mapped["Resume"] = relationship("Resume", back_populates="snapshots")
