import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class JobCategory(str, enum.Enum):
    intern = "intern"
    new_grad = "new_grad"
    entry_level = "entry_level"
    experienced = "experienced"
    senior = "senior"
    other = "other"


class Job(Base):
    """Legacy job board table, kept so Alembic metadata still matches the database.

    Nothing reads or writes it; the /jobs board is served from ``job_postings``.
    """

    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Core Job Info
    title: Mapped[str] = mapped_column(String, nullable=False, index=True)
    company: Mapped[str] = mapped_column(String, nullable=False, index=True)
    company_logo_url: Mapped[str | None] = mapped_column(String, nullable=True)
    location: Mapped[str | None] = mapped_column(String, nullable=True)

    # Links & Sources
    link: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    source: Mapped[str | None] = mapped_column(
        String, nullable=True
    )  # e.g. "LinkedIn", "Discord-Bot"
    external_id: Mapped[str | None] = mapped_column(
        String, nullable=True, index=True
    )  # ID from MongoDB or source

    # Content
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    snippet: Mapped[str | None] = mapped_column(String, nullable=True)

    # Metadata
    # Use String for category in DB to avoid enum migration issues
    category: Mapped[str] = mapped_column(String, default="other", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # JSON for extra fields (salary, skills, etc.)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
