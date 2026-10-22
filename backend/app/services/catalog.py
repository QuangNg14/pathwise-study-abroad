"""Curated study-abroad catalog: verified-only public queries, the merged deadline calendar,
and admin curation (verify / unverify / pending)."""

import hashlib
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.applications import ShortlistItem
from app.models.catalog import CalendarEvent, Institution, Program, Scholarship
from app.services.ics import IcsEvent

CatalogKind = Literal["scholarship", "program", "institution", "event"]
MODELS: dict[str, Any] = {
    "scholarship": Scholarship,
    "program": Program,
    "institution": Institution,
    "event": CalendarEvent,
}
UID_DOMAIN = "pathwiseprep.com"
PENDING_LIMIT = 200


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def scholarships_query(
    *,
    country: str | None = None,
    level: str | None = None,
    field: str | None = None,
    coverage: str | None = None,
    upcoming_from: date | None = None,
) -> Select[tuple[Scholarship]]:
    stmt = select(Scholarship).where(Scholarship.verified_at.is_not(None))
    if country:
        stmt = stmt.where(Scholarship.countries.contains([country]))
    if level:
        stmt = stmt.where(Scholarship.levels.contains([level]))
    if field:
        # An empty fields list means the scholarship is open to every field.
        stmt = stmt.where(
            or_(Scholarship.fields.contains([field]), func.cardinality(Scholarship.fields) == 0)
        )
    if coverage:
        stmt = stmt.where(Scholarship.coverage == coverage)
    if upcoming_from:
        stmt = stmt.where(Scholarship.next_deadline >= upcoming_from)
    return stmt.order_by(Scholarship.next_deadline.asc().nulls_last(), Scholarship.name)


def programs_query(
    *, level: str | None = None, field: str | None = None, country: str | None = None
) -> Select[tuple[Program, Institution]]:
    stmt = (
        select(Program, Institution)
        .join(Institution, Program.institution_id == Institution.id)
        .where(Program.verified_at.is_not(None), Institution.verified_at.is_not(None))
    )
    if level:
        stmt = stmt.where(Program.level == level)
    if field:
        stmt = stmt.where(Program.field.ilike(_like(field), escape="\\"))
    if country:
        stmt = stmt.where(Institution.country == country)
    return stmt.order_by(Institution.name, Program.name)


def institutions_query(
    *, q: str | None = None, country: str | None = None
) -> Select[tuple[Institution]]:
    stmt = select(Institution).where(Institution.verified_at.is_not(None))
    if q:
        stmt = stmt.where(Institution.name.ilike(_like(q), escape="\\"))
    if country:
        stmt = stmt.where(Institution.country == country)
    return stmt.order_by(Institution.name)


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


def scholarship_out(row: Scholarship) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "slug": row.slug,
        "name": row.name,
        "provider": row.provider,
        "countries": list(row.countries or []),
        "levels": list(row.levels or []),
        "fields": list(row.fields or []),
        "coverage": row.coverage,
        "amount_text": row.amount_text,
        "eligibility_vn": row.eligibility_vn,
        "deadline_rule": row.deadline_rule,
        "next_deadline": _iso(row.next_deadline),
        "url": row.url,
        "language": row.language,
        "source_url": row.source_url,
        "verified_at": _iso(row.verified_at),
    }


def institution_out(row: Institution) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "country": row.country,
        "city": row.city,
        "website": row.website,
        "intl_aid_policy": row.intl_aid_policy,
        "source_url": row.source_url,
        "verified_at": _iso(row.verified_at),
    }


def program_out(row: Program, institution: Institution) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "institution": {
            "id": str(institution.id),
            "name": institution.name,
            "country": institution.country,
            "city": institution.city,
        },
        "level": row.level,
        "name": row.name,
        "field": row.field,
        "track": row.track,
        "funding_typical": row.funding_typical,
        "gre_policy": row.gre_policy,
        "english_req": row.english_req or {},
        "rounds": row.rounds or [],
        "app_fee_usd": row.app_fee_usd,
        "url": row.url,
        "source_url": row.source_url,
        "verified_at": _iso(row.verified_at),
    }


# ── Calendar ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CalendarItem:
    uid: str
    day: date
    kind: str
    title: str
    ref_kind: str
    ref_id: str
    url: str | None
    source_url: str | None
    verified_at: datetime | None
    levels: tuple[str, ...] = ()

    def out(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "date": self.day.isoformat(),
            "kind": self.kind,
            "title": self.title,
            "ref_kind": self.ref_kind,
            "ref_id": self.ref_id,
            "url": self.url,
            "source_url": self.source_url,
            "verified_at": _iso(self.verified_at),
            "levels": list(self.levels),
        }


def _parse_day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def scholarship_items(rows: Iterable[Scholarship]) -> list[CalendarItem]:
    return [
        CalendarItem(
            uid=f"scholarship-{row.id}@{UID_DOMAIN}",
            day=row.next_deadline,
            kind="scholarship",
            title=row.name,
            ref_kind="scholarship",
            ref_id=str(row.id),
            url=row.url,
            source_url=row.source_url,
            verified_at=row.verified_at,
            levels=tuple(row.levels or ()),
        )
        for row in rows
        if row.next_deadline is not None
    ]


def program_items(rows: Iterable[tuple[Program, Institution]]) -> list[CalendarItem]:
    items = []
    for program, institution in rows:
        for round_ in program.rounds or []:
            if not isinstance(round_, dict):
                continue
            day = _parse_day(round_.get("deadline"))
            if day is None:
                continue
            name = str(round_.get("name") or "Deadline")[:80]
            round_key = hashlib.sha256(name.encode()).hexdigest()[:10]
            items.append(
                CalendarItem(
                    uid=f"program-{program.id}-{round_key}@{UID_DOMAIN}",
                    day=day,
                    kind="program_round",
                    title=f"{institution.name}, {program.name}: {name}",
                    ref_kind="program",
                    ref_id=str(program.id),
                    url=program.url,
                    source_url=program.source_url,
                    verified_at=program.verified_at,
                    levels=(program.level,),
                )
            )
    return items


def event_items(rows: Iterable[CalendarEvent]) -> list[CalendarItem]:
    return [
        CalendarItem(
            uid=f"event-{row.id}@{UID_DOMAIN}",
            day=row.starts_on,
            kind=row.kind,
            title=row.title,
            ref_kind="event",
            ref_id=str(row.id),
            url=None,
            source_url=row.source_url,
            verified_at=row.verified_at,
        )
        for row in rows
    ]


def merge_items(items: Iterable[CalendarItem], start: date, end: date) -> list[CalendarItem]:
    return sorted(
        (i for i in items if start <= i.day <= end), key=lambda i: (i.day, i.title, i.uid)
    )


async def load_calendar(db: AsyncSession, start: date, end: date) -> list[CalendarItem]:
    """Every verified dated item in [start, end]."""
    scholarships = await db.execute(
        select(Scholarship).where(
            Scholarship.verified_at.is_not(None),
            Scholarship.next_deadline >= start,
            Scholarship.next_deadline <= end,
        )
    )
    programs = await db.execute(programs_query())
    events = await db.execute(
        select(CalendarEvent).where(
            CalendarEvent.verified_at.is_not(None),
            CalendarEvent.starts_on >= start,
            CalendarEvent.starts_on <= end,
        )
    )
    return merge_items(
        [
            *scholarship_items(scholarships.scalars().all()),
            *program_items(programs.tuples().all()),
            *event_items(events.scalars().all()),
        ],
        start,
        end,
    )


async def load_user_calendar(
    db: AsyncSession, user_id: uuid.UUID, start: date, end: date
) -> list[CalendarItem]:
    """Verified deadlines for the user's shortlisted programs and saved scholarships."""
    result = await db.execute(
        select(ShortlistItem.kind, ShortlistItem.ref_id).where(
            ShortlistItem.user_id == user_id,
            ShortlistItem.kind.in_(("program", "scholarship")),
        )
    )
    refs = result.tuples().all()
    program_ids = [ref for kind, ref in refs if kind == "program"]
    scholarship_ids = [ref for kind, ref in refs if kind == "scholarship"]
    items: list[CalendarItem] = []
    if scholarship_ids:
        found = await db.execute(
            select(Scholarship).where(
                Scholarship.verified_at.is_not(None), Scholarship.id.in_(scholarship_ids)
            )
        )
        items.extend(scholarship_items(found.scalars().all()))
    if program_ids:
        matched = await db.execute(programs_query().where(Program.id.in_(program_ids)))
        items.extend(program_items(matched.tuples().all()))
    return merge_items(items, start, end)


def ics_events(items: Sequence[CalendarItem]) -> list[IcsEvent]:
    events = []
    for item in items:
        verified = item.verified_at.date().isoformat() if item.verified_at else "?"
        notes = [f"Nguồn / Source: {item.source_url}"] if item.source_url else []
        notes.append(f"Đã xác minh / Verified: {verified}")
        notes.append("Luôn kiểm tra trang chính thức. Always check the official page.")
        events.append(
            IcsEvent(
                uid=item.uid,
                day=item.day,
                summary=item.title,
                description="\n".join(notes),
                url=item.url or item.source_url,
                stamp=item.verified_at,
            )
        )
    return events


# ── Admin curation ───────────────────────────────────────────────────────────


def _title(row: Any) -> str:
    return str(getattr(row, "name", None) or getattr(row, "title", ""))


async def set_verified(
    db: AsyncSession, kind: CatalogKind, row_id: uuid.UUID, verified: bool
) -> dict[str, Any] | None:
    row = await db.get(MODELS[kind], row_id)
    if row is None:
        return None
    if verified:
        row.verified_at = datetime.now(UTC)
        row.needs_review = False
    else:
        row.verified_at = None
    await db.commit()
    return {
        "kind": kind,
        "id": str(row.id),
        "title": _title(row),
        "verified_at": _iso(row.verified_at),
        "needs_review": row.needs_review,
    }


async def pending(db: AsyncSession) -> list[dict[str, Any]]:
    """Rows awaiting a human publish decision: never verified, or flagged by the link check."""
    out: list[dict[str, Any]] = []
    for kind, model in MODELS.items():
        result = await db.execute(
            select(model)
            .where(or_(model.verified_at.is_(None), model.needs_review.is_(True)))
            .order_by(model.updated_at.desc())
            .limit(PENDING_LIMIT)
        )
        out.extend(
            {
                "kind": kind,
                "id": str(row.id),
                "title": _title(row),
                "source_url": row.source_url,
                "needs_review": row.needs_review,
                "verified_at": _iso(row.verified_at),
                "updated_at": _iso(row.updated_at),
            }
            for row in result.scalars().all()
        )
    return out
