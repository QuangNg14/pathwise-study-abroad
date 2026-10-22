"""Career pillar hub and the pillar expert workflow.

Public (teaser for anonymous callers, min_level gating for signed-in ones):
  GET   /pillars                                   pillars with per-stage entry counts
  GET   /pillars/{slug}                            pillar entries grouped by stage

Editors (pillar_expert scoped to the slug, content_moderator, admin):
  GET   /pillars/{slug}/entries                    every entry incl. drafts (?status=)
  POST  /pillars/{slug}/entries                    create a draft
  PATCH /pillars/{slug}/entries/{id}               edit; a verified entry returns to in_review
  POST  /pillars/{slug}/entries/{id}/submit        draft | rejected -> in_review
  POST  /pillars/{slug}/entries/{id}/reject        in_review | verified -> rejected (note)

Pillar experts for the slug (and admins):
  POST  /pillars/{slug}/entries/{id}/verify        in_review -> verified (not the author)
"""

import logging
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user_optional, require_role
from app.database import get_db
from app.models.pillar import PillarEntryStatus, PillarLinkKind, PillarStage
from app.models.user import User
from app.models.user_role import Role
from app.services import pillars as svc
from app.services.entitlements import entitlements_for

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/pillars", tags=["pillars"])

require_editor = require_role(Role.pillar_expert, Role.content_moderator, scope_param="slug")
require_verifier = require_role(Role.pillar_expert, scope_param="slug")

EntryLevel = Literal["free", "contributor", "insider", "expert", "legend", "pro", "max"]


class LinkIn(BaseModel):
    kind: PillarLinkKind
    ref: str = Field(..., min_length=1, max_length=300)
    label: str = Field("", max_length=200)


class EntryCreate(BaseModel):
    stage: PillarStage
    title: str = Field(..., min_length=3, max_length=200)
    summary: str = Field("", max_length=400)
    body_md: str = Field("", max_length=20000)
    min_level: EntryLevel = "free"
    sort_order: int = Field(0, ge=0, le=1000)
    links: list[LinkIn] = Field(default_factory=list, max_length=10)


class EntryUpdate(BaseModel):
    stage: PillarStage | None = None
    title: str | None = Field(None, min_length=3, max_length=200)
    summary: str | None = Field(None, max_length=400)
    body_md: str | None = Field(None, max_length=20000)
    min_level: EntryLevel | None = None
    sort_order: int | None = Field(None, ge=0, le=1000)
    links: list[LinkIn] | None = Field(None, max_length=10)
    # Optimistic concurrency: the updated_at the editor loaded; a mismatch is a 409.
    expected_updated_at: datetime | None = None


class RejectBody(BaseModel):
    note: str = Field(..., min_length=3, max_length=2000)


async def _pillar(db: AsyncSession, slug: str) -> dict:
    row = (
        (
            await db.execute(
                text("SELECT slug, name, sort_order FROM pillars WHERE slug = :slug"),
                {"slug": slug},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Pillar not found")
    return dict(row)


async def _entry_row(db: AsyncSession, slug: str, entry_id: uuid.UUID) -> Any:
    row = (
        (
            await db.execute(
                text(
                    f"SELECT {svc.ENTRY_COLS} FROM pillar_entries e "
                    "WHERE e.id = :id AND e.pillar_slug = :slug"
                ),
                {"id": entry_id, "slug": slug},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Entry not found")
    return row


async def _editor_view(db: AsyncSession, slug: str, entry_id: uuid.UUID) -> dict:
    row = await _entry_row(db, slug, entry_id)
    links = await svc.links_for(db, [row["id"]])
    return svc.editor_entry(row, links.get(str(row["id"]), []))


@router.get("")
async def list_pillars(db: AsyncSession = Depends(get_db)) -> dict:
    rows = (
        (
            await db.execute(
                text(
                    "SELECT p.slug, p.name, p.sort_order, e.stage, COUNT(e.id) AS total, "
                    "COUNT(e.id) FILTER (WHERE e.status = :verified) AS verified "
                    "FROM pillars p LEFT JOIN pillar_entries e "
                    "ON e.pillar_slug = p.slug AND e.status = ANY(:public) "
                    "GROUP BY p.slug, p.name, p.sort_order, e.stage "
                    "ORDER BY p.sort_order, p.slug"
                ),
                {
                    "verified": PillarEntryStatus.verified.value,
                    "public": list(svc.PUBLIC_STATUSES),
                },
            )
        )
        .mappings()
        .all()
    )
    pillars: dict[str, dict] = {}
    for r in rows:
        p = pillars.setdefault(
            r["slug"],
            {
                "slug": r["slug"],
                "name": r["name"],
                "entry_count": 0,
                "verified_count": 0,
                "stages": {stage: 0 for stage in svc.STAGES},
            },
        )
        if r["stage"] is not None:
            p["stages"][r["stage"]] = int(r["total"])
            p["entry_count"] += int(r["total"])
            p["verified_count"] += int(r["verified"])
    return {"stages": list(svc.STAGES), "pillars": list(pillars.values())}


@router.get("/{slug}")
async def get_pillar(
    slug: str,
    user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pillar = await _pillar(db, slug)
    rows = (
        (
            await db.execute(
                text(
                    f"SELECT {svc.ENTRY_COLS} FROM pillar_entries e "
                    "WHERE e.pillar_slug = :slug AND e.status = ANY(:public) "
                    "ORDER BY e.sort_order, e.created_at, e.id"
                ),
                {"slug": slug, "public": list(svc.PUBLIC_STATUSES)},
            )
        )
        .mappings()
        .all()
    )
    links = await svc.links_for(db, [r["id"] for r in rows])
    ent = entitlements_for(user)
    entries = [svc.public_entry(r, links.get(str(r["id"]), []), user, ent) for r in rows]
    return {
        "slug": pillar["slug"],
        "name": pillar["name"],
        "can_edit": svc.can_edit(user, slug),
        "can_verify": svc.can_verify(user, slug),
        "stages": svc.group_by_stage(entries),
    }


@router.get("/{slug}/entries")
async def list_entries(
    slug: str,
    status: PillarEntryStatus | None = None,
    _editor: User = Depends(require_editor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _pillar(db, slug)
    where = "e.pillar_slug = :slug"
    params: dict[str, Any] = {"slug": slug}
    if status is not None:
        where += " AND e.status = :status"
        params["status"] = status.value
    rows = (
        (
            await db.execute(
                text(
                    f"SELECT {svc.ENTRY_COLS} FROM pillar_entries e WHERE {where} "
                    "ORDER BY e.stage, e.sort_order, e.created_at, e.id"
                ),
                params,
            )
        )
        .mappings()
        .all()
    )
    links = await svc.links_for(db, [r["id"] for r in rows])
    return {"items": [svc.editor_entry(r, links.get(str(r["id"]), [])) for r in rows]}


@router.post("/{slug}/entries", status_code=201)
async def create_entry(
    slug: str,
    body: EntryCreate,
    editor: User = Depends(require_editor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _pillar(db, slug)
    row = (
        await db.execute(
            text(
                "INSERT INTO pillar_entries (pillar_slug, stage, title, summary, body_md, "
                "min_level, sort_order, status, author_id) VALUES (:slug, :stage, :title, "
                ":summary, :body_md, :min_level, :sort_order, :status, :author) RETURNING id"
            ),
            {
                "slug": slug,
                "stage": body.stage.value,
                "title": body.title.strip(),
                "summary": body.summary.strip(),
                "body_md": body.body_md,
                "min_level": body.min_level,
                "sort_order": body.sort_order,
                "status": PillarEntryStatus.draft.value,
                "author": editor.id,
            },
        )
    ).first()
    assert row is not None
    entry_id = row[0]
    await svc.replace_links(db, entry_id, [link.model_dump(mode="json") for link in body.links])
    await db.commit()
    logger.info("editor=%s created pillar entry=%s pillar=%s", editor.id, entry_id, slug)
    return await _editor_view(db, slug, entry_id)


@router.patch("/{slug}/entries/{entry_id}")
async def update_entry(
    slug: str,
    entry_id: uuid.UUID,
    body: EntryUpdate,
    editor: User = Depends(require_editor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    changes = body.model_dump(exclude_unset=True, mode="json")
    changes.pop("expected_updated_at", None)
    for field, value in changes.items():
        if value is None:
            raise HTTPException(400, f"{field} cannot be null")
    if not changes:
        raise HTTPException(400, "No editable fields supplied")
    current = await _entry_row(db, slug, entry_id)
    if body.expected_updated_at is not None and body.expected_updated_at != current["updated_at"]:
        raise HTTPException(409, "Entry changed since it was loaded; reload and retry")

    columns = ("stage", "title", "summary", "body_md", "min_level", "sort_order")
    assignments = [f"{f} = :{f}" for f in columns if f in changes]
    params: dict[str, Any] = {"id": entry_id, "slug": slug, "seen": current["updated_at"]}
    params.update({f: changes[f] for f in columns if f in changes})
    for f in ("title", "summary"):
        if f in params:
            params[f] = params[f].strip()
    content_changed = any(f in changes for f in svc.CONTENT_FIELDS)
    if content_changed and current["status"] == PillarEntryStatus.verified.value:
        assignments += ["status = :in_review", "verifier_id = NULL", "verified_at = NULL"]
        params["in_review"] = PillarEntryStatus.in_review.value
    updated = (
        await db.execute(
            text(
                f"UPDATE pillar_entries SET {', '.join(assignments + ['updated_at = now()'])} "
                "WHERE id = :id AND pillar_slug = :slug AND updated_at = :seen RETURNING id"
            ),
            params,
        )
    ).first()
    if updated is None:
        raise HTTPException(409, "Entry changed since it was loaded; reload and retry")
    if "links" in changes:
        await svc.replace_links(db, entry_id, changes["links"])
    await db.commit()
    logger.info("editor=%s updated pillar entry=%s fields=%s", editor.id, entry_id, list(changes))
    return await _editor_view(db, slug, entry_id)


async def _transition(
    db: AsyncSession,
    slug: str,
    entry_id: uuid.UUID,
    from_statuses: tuple[PillarEntryStatus, ...],
    assignments: str,
    params: dict[str, Any],
) -> None:
    updated = (
        await db.execute(
            text(
                f"UPDATE pillar_entries SET {assignments}, updated_at = now() "
                "WHERE id = :id AND pillar_slug = :slug AND status = ANY(:from_statuses) "
                "RETURNING id"
            ),
            {
                **params,
                "id": entry_id,
                "slug": slug,
                "from_statuses": [s.value for s in from_statuses],
            },
        )
    ).first()
    if updated is None:
        await _entry_row(db, slug, entry_id)
        allowed = ", ".join(s.value for s in from_statuses)
        raise HTTPException(409, f"Entry must be {allowed}")
    await db.commit()


@router.post("/{slug}/entries/{entry_id}/submit")
async def submit_entry(
    slug: str,
    entry_id: uuid.UUID,
    editor: User = Depends(require_editor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _transition(
        db,
        slug,
        entry_id,
        (PillarEntryStatus.draft, PillarEntryStatus.rejected),
        "status = :status, review_note = NULL",
        {"status": PillarEntryStatus.in_review.value},
    )
    logger.info("editor=%s submitted pillar entry=%s", editor.id, entry_id)
    return await _editor_view(db, slug, entry_id)


@router.post("/{slug}/entries/{entry_id}/verify")
async def verify_entry(
    slug: str,
    entry_id: uuid.UUID,
    expert: User = Depends(require_verifier),
    db: AsyncSession = Depends(get_db),
) -> dict:
    current = await _entry_row(db, slug, entry_id)
    if svc.is_self_verification(expert, current["author_id"]):
        raise HTTPException(403, "Another expert must verify your own entry")
    await _transition(
        db,
        slug,
        entry_id,
        (PillarEntryStatus.in_review,),
        "status = :status, verifier_id = :verifier, verified_at = now(), review_note = NULL",
        {"status": PillarEntryStatus.verified.value, "verifier": expert.id},
    )
    logger.info("expert=%s verified pillar entry=%s", expert.id, entry_id)
    return await _editor_view(db, slug, entry_id)


@router.post("/{slug}/entries/{entry_id}/reject")
async def reject_entry(
    slug: str,
    entry_id: uuid.UUID,
    body: RejectBody,
    editor: User = Depends(require_editor),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _transition(
        db,
        slug,
        entry_id,
        (PillarEntryStatus.in_review, PillarEntryStatus.verified),
        "status = :status, review_note = :note, verifier_id = NULL, verified_at = NULL",
        {"status": PillarEntryStatus.rejected.value, "note": body.note.strip()},
    )
    logger.info("editor=%s rejected pillar entry=%s", editor.id, entry_id)
    return await _editor_view(db, slug, entry_id)
