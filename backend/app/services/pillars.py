"""Career pillar playbooks: stage-grouped entries with entitlement gating and expert verification.

Visibility: in_review entries are public and labelled unverified; verified entries carry the
expert badge; drafts and rejected entries are visible only to the pillar's editors. Anonymous
callers get a teaser (title and summary); signed-in callers below an entry's min_level get the
same teaser plus the level that unlocks it.

Editors of a pillar: pillar_expert scoped to its slug (or unscoped), content_moderator, admin.
Only pillar experts (and admins) verify, and never their own entry, so the badge always means a
second expert read it. Changing a verified entry's content sends it back to in_review.
"""

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pillar import PillarEntryStatus, PillarStage
from app.models.user import User
from app.models.user_role import Role
from app.services.entitlements import AccessLevel, Entitlements
from app.services.roles import has_role

PUBLIC_STATUSES = (PillarEntryStatus.in_review.value, PillarEntryStatus.verified.value)
STAGES = tuple(s.value for s in PillarStage)
ENTRY_LEVELS = tuple(level.name for level in AccessLevel if level > AccessLevel.anonymous)
# Fields whose change invalidates a verification.
CONTENT_FIELDS = ("stage", "title", "summary", "body_md", "min_level", "links")

ENTRY_COLS = (
    "e.id, e.pillar_slug, e.stage, e.title, e.summary, e.body_md, e.min_level, e.status, "
    "e.sort_order, e.author_id, e.verifier_id, e.verified_at, e.review_note, e.seed_key, "
    "e.created_at, e.updated_at"
)


def can_edit(user: User | None, slug: str) -> bool:
    return has_role(user, Role.pillar_expert, slug) or has_role(user, Role.content_moderator)


def can_verify(user: User | None, slug: str) -> bool:
    return has_role(user, Role.pillar_expert, slug)


# career_track of a question -> the pillars whose experts may review its solutions.
TRACK_PILLARS: dict[str, tuple[str, ...]] = {
    "swe_data": ("software-engineering", "data"),
    "finance": ("finance-ib",),
}


def solution_review_tracks(user: User) -> list[str] | None:
    """career_tracks whose solutions ``user`` may review; None means every solution.

    Content moderators, admins and unscoped pillar experts review everything; a scoped
    pillar expert only reviews questions whose track maps to one of their pillars.
    """
    if has_role(user, Role.content_moderator) or has_role(user, Role.pillar_expert, ""):
        return None
    return [
        track
        for track, slugs in TRACK_PILLARS.items()
        if any(has_role(user, Role.pillar_expert, slug) for slug in slugs)
    ]


def is_self_verification(user: User, author_id: object) -> bool:
    """Experts may not verify their own entry; admins are exempt (bootstrap and fixes)."""
    return (
        author_id is not None and str(author_id) == str(user.id) and not has_role(user, Role.admin)
    )


def entry_level(row: Mapping[Any, Any]) -> AccessLevel:
    try:
        return max(AccessLevel[str(row.get("min_level") or "free")], AccessLevel.free)
    except KeyError:
        return AccessLevel.free


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def public_entry(
    row: Mapping[Any, Any], links: list[dict], user: User | None, ent: Entitlements
) -> dict:
    needed = entry_level(row)
    locked = user is None or not ent.can_view(needed)
    return {
        "id": str(row["id"]),
        "stage": row["stage"],
        "title": row["title"],
        "summary": row["summary"],
        "status": row["status"],
        "verified": row["status"] == PillarEntryStatus.verified.value,
        "verified_at": _iso(row.get("verified_at")),
        "min_level": needed.name,
        "locked": locked,
        "required_level": needed.name if locked else None,
        "body_md": None if locked else row["body_md"],
        "links": [] if locked else links,
        "updated_at": _iso(row.get("updated_at")),
    }


def editor_entry(row: Mapping[Any, Any], links: list[dict]) -> dict:
    return {
        "id": str(row["id"]),
        "pillar_slug": row["pillar_slug"],
        "stage": row["stage"],
        "title": row["title"],
        "summary": row["summary"],
        "body_md": row["body_md"],
        "min_level": row["min_level"],
        "status": row["status"],
        "verified": row["status"] == PillarEntryStatus.verified.value,
        "sort_order": row["sort_order"],
        "author_id": str(row["author_id"]) if row.get("author_id") else None,
        "verifier_id": str(row["verifier_id"]) if row.get("verifier_id") else None,
        "verified_at": _iso(row.get("verified_at")),
        "review_note": row.get("review_note"),
        "seeded": row.get("seed_key") is not None,
        "links": links,
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row.get("updated_at")),
    }


def group_by_stage(entries: Iterable[dict]) -> list[dict]:
    stages: dict[str, list[dict]] = {stage: [] for stage in STAGES}
    for entry in entries:
        stages.setdefault(entry["stage"], []).append(entry)
    return [{"stage": stage, "entries": items} for stage, items in stages.items()]


async def links_for(db: AsyncSession, entry_ids: list[uuid.UUID]) -> dict[str, list[dict]]:
    if not entry_ids:
        return {}
    rows = (
        (
            await db.execute(
                text(
                    "SELECT entry_id, kind, ref, label FROM pillar_links "
                    "WHERE entry_id = ANY(:ids) ORDER BY created_at, id"
                ),
                {"ids": entry_ids},
            )
        )
        .mappings()
        .all()
    )
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(str(r["entry_id"]), []).append(
            {"kind": r["kind"], "ref": r["ref"], "label": r["label"]}
        )
    return out


async def replace_links(db: AsyncSession, entry_id: uuid.UUID, links: list[dict]) -> None:
    await db.execute(text("DELETE FROM pillar_links WHERE entry_id = :id"), {"id": entry_id})
    for link in links:
        await db.execute(
            text(
                "INSERT INTO pillar_links (entry_id, kind, ref, label) "
                "VALUES (:id, :kind, :ref, :label) ON CONFLICT DO NOTHING"
            ),
            {"id": entry_id, "kind": link["kind"], "ref": link["ref"], "label": link["label"]},
        )
