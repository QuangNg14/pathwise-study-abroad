import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.user import CareerTrack


class ExampleResume(Base):
    __tablename__ = "example_resumes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    track: Mapped[CareerTrack] = mapped_column(
        SAEnum(CareerTrack, name="career_track", create_type=False),
        nullable=False,
        index=True,
    )
    # Human-readable label shown in the UI, e.g. "Senior Software Engineer"
    role_label: Mapped[str] = mapped_column(String(120), nullable=False)
    # Level tag shown as a badge, e.g. "L5/Senior", "New Grad", "IB Analyst"
    seniority: Mapped[str] = mapped_column(String(60), nullable=False)
    # Optional company this resume got an offer from (e.g. "Google", "Goldman Sachs")
    company: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Path inside R2 bucket "example-resumes-company" (e.g. "Software/swe_google_l3.pdf")
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    # Publicly accessible URL returned to the client for inline viewing
    public_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    # One-line description shown below the role label
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Controls whether this example is shown to users
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
