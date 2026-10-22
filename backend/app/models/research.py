"""Research route: external API cache, advisor watchlist, outreach drafts, citation checks.

No person table: the watchlist keeps identifiers plus the user's own notes, and profile
details render live from cached public APIs (people-finder invariant).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mixins import TimestampMixin


class ExternalApiCache(Base):
    """Shared TTL cache for public scholarly APIs; key is sha256(source + normalized URL)."""

    __tablename__ = "external_api_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


class AdvisorWatchlist(TimestampMixin, Base):
    __tablename__ = "advisor_watchlist"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    openalex_author_id: Mapped[str] = mapped_column(String(40), nullable=False)
    orcid: Mapped[str | None] = mapped_column(String(40), nullable=True)
    s2_author_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    display_name: Mapped[str] = mapped_column(String(300), nullable=False)
    institution_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    fit_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="saved")
    last_contacted_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    follow_up_due: Mapped[date | None] = mapped_column(Date, nullable=True)


class OutreachDraft(TimestampMixin, Base):
    """User-written outreach email. There is no send path: the user copies it or opens mailto."""

    __tablename__ = "outreach_drafts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    watchlist_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("advisor_watchlist.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    personal_paragraph: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # [{"title": ..., "url": ..., "doi": ...}]
    cited_works: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    checks: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    is_follow_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    marked_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CitationCheck(Base):
    """Parsed references and per-reference results only; the source document is never stored."""

    __tablename__ = "citation_checks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    refs: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    results: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
