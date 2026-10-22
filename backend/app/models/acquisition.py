import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AcquisitionSource(str, enum.Enum):
    """Answers to "How did you hear about us?"; also the inferred passive source."""

    google = "google"
    friend = "friend"
    newsletter = "newsletter"
    hackernews = "hackernews"
    reddit = "reddit"
    x = "x"
    linkedin = "linkedin"
    youtube = "youtube"
    instagram = "instagram"
    facebook = "facebook"
    tiktok = "tiktok"
    threads = "threads"
    discord = "discord"
    zalo = "zalo"
    university = "university"
    billboard = "billboard"
    podcast = "podcast"
    ai_assistant = "ai_assistant"
    other = "other"


class UserAcquisition(Base):
    """One row per user: the self-reported survey answer plus first-visit attribution."""

    __tablename__ = "user_acquisition"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    sources: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    other_text: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Source derived on the client from utm_source / referrer (e.g. chatgpt.com -> ai_assistant).
    inferred_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    utm_source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    utm_medium: Mapped[str | None] = mapped_column(String(100), nullable=True)
    utm_campaign: Mapped[str | None] = mapped_column(String(100), nullable=True)
    referrer_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    landing_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    skipped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
