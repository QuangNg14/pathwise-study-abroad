"""Curated study-abroad catalog: institutions, programs, scholarships and dated events.

Rows are public only once a human sets verified_at. The link-check job sets needs_review when
a source page changes; it never edits or publishes a row by itself.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mixins import TimestampMixin


class CuratedMixin(TimestampMixin):
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Institution(CuratedMixin, Base):
    __tablename__ = "institutions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    scorecard_unitid: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    openalex_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ror_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    intl_aid_policy: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")


class Program(CuratedMixin, Base):
    __tablename__ = "programs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    institution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("institutions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    level: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    field: Mapped[str | None] = mapped_column(String(120), nullable=True)
    track: Mapped[str | None] = mapped_column(String(20), nullable=True)
    funding_typical: Mapped[str | None] = mapped_column(String(10), nullable=True)
    gre_policy: Mapped[str | None] = mapped_column(String(20), nullable=True)
    english_req: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # [{"name": "Round 1", "deadline": "2026-12-01", "decision_by": "2027-03-15"}]
    rounds: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    app_fee_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class Scholarship(CuratedMixin, Base):
    __tablename__ = "scholarships"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Host countries (ISO 3166-1 alpha-2).
    countries: Mapped[list[str]] = mapped_column(
        ARRAY(String(2)), nullable=False, server_default=text("'{}'")
    )
    levels: Mapped[list[str]] = mapped_column(
        ARRAY(String(10)), nullable=False, server_default=text("'{}'")
    )
    fields: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    coverage: Mapped[str | None] = mapped_column(String(10), nullable=True)
    amount_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    eligibility_vn: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline_rule: Mapped[str | None] = mapped_column(String(300), nullable=True)
    next_deadline: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    language: Mapped[str | None] = mapped_column(String(5), nullable=True)


class CalendarEvent(CuratedMixin, Base):
    __tablename__ = "calendar_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    ref_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    tz: Mapped[str] = mapped_column(String(40), nullable=False, default="UTC")
