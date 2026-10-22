"""Newsletter subscribers and sent issues.

Tables are created by ``scripts/apply_v9_newsletter_schema.py`` rather than by
Alembic, matching how the other v6+ content tables were created. These models
exist so the app and Alembic's autogenerate can both see the shape.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.user import User


class SubscriberStatus:
    """String constants, not an enum type.

    The column is a VARCHAR with a CHECK constraint, which is what
    ``apply_v9_newsletter_schema.py`` creates. Declaring a Postgres ENUM here
    instead would make SQLAlchemy emit DDL for a type the migration script never
    creates.
    """

    pending = "pending"
    confirmed = "confirmed"
    unsubscribed = "unsubscribed"


class NewsletterSubscriber(Base):
    __tablename__ = "newsletter_subscribers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Stored lowercased, so the plain UNIQUE index is the real uniqueness rule.
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default=SubscriberStatus.pending, nullable=False
    )
    career_track: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # Where the address came from: the site footer, a job page, an import.
    source: Mapped[str | None] = mapped_column(String(60), nullable=True)

    confirm_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confirm_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirm_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Never rotated and never expires. This is the link in every email already
    # in someone's inbox, so it has to keep working indefinitely.
    unsubscribe_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)

    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped[Optional["User"]] = relationship("User")


class NewsletterIssue(Base):
    __tablename__ = "newsletter_issues"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # ISO week, e.g. "2026-W41". UNIQUE so a re-run of the weekly send is
    # detectable rather than a second copy of the same digest.
    issue_key: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    html_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    text_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    job_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recipient_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
