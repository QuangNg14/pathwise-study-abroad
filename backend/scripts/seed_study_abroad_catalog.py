"""Upsert the curated study-abroad catalog seed from backend/data/study_abroad/*.json.

Rows land unverified (verified_at NULL): an admin publishes each one with
POST /catalog/admin/{kind}/{id}/verify. Re-running is idempotent; a row whose seed values
changed is unpublished and flagged needs_review so the new values get a human check.

    uv run python scripts/seed_study_abroad_catalog.py --dry-run   # validate only, no database
    uv run python scripts/seed_study_abroad_catalog.py             # upsert into DATABASE_URL
    uv run python scripts/seed_study_abroad_catalog.py --publish   # dev preview only: also verify
"""

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent.parent))

DATA_DIR = Path(__file__).parent.parent / "data" / "study_abroad"
LEVELS = {"bachelor", "master", "phd"}
COVERAGE = {"full", "tuition", "stipend", "partial"}
TRACKS = {"professional", "thesis", "research"}
FUNDING = {"full", "partial", "self"}
AID_POLICIES = {
    "need_blind_full_need",
    "need_aware_full_need",
    "merit_only",
    "limited",
    "unknown",
}
_COUNTRY = re.compile(r"^[A-Z]{2}$")
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DASHES = ("\u2014", "\u2013")


def load(data_dir: Path = DATA_DIR) -> dict[str, list[dict[str, Any]]]:
    return {
        kind: json.loads((data_dir / f"{kind}.json").read_text(encoding="utf-8"))
        for kind in ("scholarships", "institutions", "programs")
    }


def _https(value: object) -> bool:
    return isinstance(value, str) and value.startswith("https://") and " " not in value


def _iso_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _texts(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for v in value.values() for t in _texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v)]
    return []


def validate(seed: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Every problem found; an empty list means the seed can be loaded."""
    errors: list[str] = []
    slugs: set[str] = set()
    for row in seed["scholarships"]:
        tag = f"scholarship {row.get('slug')!r}"
        if not isinstance(row.get("slug"), str) or not _SLUG.match(row["slug"]):
            errors.append(f"{tag}: bad slug")
        elif row["slug"] in slugs:
            errors.append(f"{tag}: duplicate slug")
        else:
            slugs.add(row["slug"])
        if not row.get("name") or len(row["name"]) > 300:
            errors.append(f"{tag}: name missing or too long")
        if not all(isinstance(c, str) and _COUNTRY.match(c) for c in row.get("countries", [])):
            errors.append(f"{tag}: countries must be ISO-2")
        if not row.get("levels") or not set(row["levels"]) <= LEVELS:
            errors.append(f"{tag}: bad levels")
        if row.get("coverage") is not None and row["coverage"] not in COVERAGE:
            errors.append(f"{tag}: bad coverage")
        for key in ("amount_text", "deadline_rule"):
            if row.get(key) is not None and len(row[key]) > 300:
                errors.append(f"{tag}: {key} over 300 characters")
        if row.get("next_deadline") is None and not row.get("deadline_rule"):
            errors.append(f"{tag}: needs next_deadline or deadline_rule")
        if row.get("next_deadline") is not None and not _iso_date(row["next_deadline"]):
            errors.append(f"{tag}: next_deadline must be YYYY-MM-DD")
        if not _https(row.get("source_url")) or not _https(row.get("url")):
            errors.append(f"{tag}: url and source_url must be https")
        if row.get("verified_at") is not None:
            errors.append(f"{tag}: the seed must not set verified_at")
    names: set[str] = set()
    for row in seed["institutions"]:
        tag = f"institution {row.get('name')!r}"
        if not row.get("name") or len(row["name"]) > 300:
            errors.append(f"{tag}: name missing or too long")
        elif row["name"].lower() in names:
            errors.append(f"{tag}: duplicate name")
        else:
            names.add(row["name"].lower())
        if not isinstance(row.get("country"), str) or not _COUNTRY.match(row["country"]):
            errors.append(f"{tag}: country must be ISO-2")
        if row.get("intl_aid_policy", "unknown") not in AID_POLICIES:
            errors.append(f"{tag}: bad intl_aid_policy")
        if not _https(row.get("source_url")) or not _https(row.get("website")):
            errors.append(f"{tag}: website and source_url must be https")
    for row in seed["programs"]:
        tag = f"program {row.get('institution')!r} / {row.get('name')!r}"
        if str(row.get("institution", "")).lower() not in names:
            errors.append(f"{tag}: unknown institution")
        if row.get("level") not in LEVELS or not row.get("name"):
            errors.append(f"{tag}: bad level or name")
        if row.get("track") is not None and row["track"] not in TRACKS:
            errors.append(f"{tag}: bad track")
        if row.get("funding_typical") is not None and row["funding_typical"] not in FUNDING:
            errors.append(f"{tag}: bad funding_typical")
        if not _https(row.get("source_url")) or not _https(row.get("url")):
            errors.append(f"{tag}: url and source_url must be https")
        for round_ in row.get("rounds", []):
            if not round_.get("name"):
                errors.append(f"{tag}: round without a name")
            if round_.get("deadline") is None and not round_.get("rule"):
                errors.append(f"{tag}: round needs a deadline or a rule")
            if round_.get("deadline") is not None and not _iso_date(round_["deadline"]):
                errors.append(f"{tag}: round deadline must be YYYY-MM-DD")
    for kind, rows in seed.items():
        for row in rows:
            if any(d in text for text in _texts(row) for d in _DASHES):
                errors.append(f"{kind} {row.get('slug') or row.get('name')!r}: uses a dash")
    return errors


def _scholarship_values(row: dict[str, Any]) -> dict[str, Any]:
    values = {k: v for k, v in row.items() if k != "slug"}
    values["next_deadline"] = (
        date.fromisoformat(row["next_deadline"]) if row.get("next_deadline") else None
    )
    return values


def _apply(target: Any, values: dict[str, Any]) -> bool:
    changed = False
    for key, value in values.items():
        if getattr(target, key) != value:
            setattr(target, key, value)
            changed = True
    return changed


def _unpublish(row: Any) -> None:
    row.verified_at = None
    row.needs_review = True


async def upsert(
    session: Any, seed: dict[str, list[dict[str, Any]]], publish: bool = False
) -> Counter[str]:
    from sqlalchemy import func, select

    from app.models.catalog import Institution, Program, Scholarship

    counts: Counter[str] = Counter()
    institutions: dict[str, Any] = {}
    seeded: list[Any] = []
    for row in seed["institutions"]:
        found = await session.execute(
            select(Institution).where(
                func.lower(Institution.name) == row["name"].lower(),
                Institution.country == row["country"],
            )
        )
        inst = found.scalar_one_or_none()
        if inst is None:
            inst = Institution(**row)
            session.add(inst)
            await session.flush()
            counts["institutions_inserted"] += 1
        elif _apply(inst, row):
            _unpublish(inst)
            counts["institutions_updated"] += 1
        institutions[row["name"].lower()] = inst
        seeded.append(inst)

    for row in seed["programs"]:
        inst = institutions[row["institution"].lower()]
        values = {k: v for k, v in row.items() if k != "institution"}
        found = await session.execute(
            select(Program).where(
                Program.institution_id == inst.id,
                func.lower(Program.name) == row["name"].lower(),
                Program.level == row["level"],
            )
        )
        program = found.scalar_one_or_none()
        if program is None:
            program = Program(institution_id=inst.id, **values)
            session.add(program)
            counts["programs_inserted"] += 1
        elif _apply(program, values):
            _unpublish(program)
            counts["programs_updated"] += 1
        seeded.append(program)

    for row in seed["scholarships"]:
        found = await session.execute(select(Scholarship).where(Scholarship.slug == row["slug"]))
        scholarship = found.scalar_one_or_none()
        values = _scholarship_values(row)
        if scholarship is None:
            scholarship = Scholarship(slug=row["slug"], **values)
            session.add(scholarship)
            counts["scholarships_inserted"] += 1
        elif _apply(scholarship, values):
            _unpublish(scholarship)
            counts["scholarships_updated"] += 1
        seeded.append(scholarship)

    if publish:
        now = datetime.now(UTC)
        for row in seeded:
            if row.verified_at is None:
                row.verified_at = now
                row.needs_review = False
                counts["published"] += 1
    return counts


async def _run(publish: bool = False) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.database import _get_engine

    seed = load()
    engine = _get_engine()
    async with AsyncSession(engine, expire_on_commit=False) as session:
        counts = await upsert(session, seed, publish)
        await session.commit()
    await engine.dispose()
    print(dict(counts) or "no changes")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="validate the seed; no database")
    parser.add_argument(
        "--publish",
        action="store_true",
        help="dev preview only: mark every seeded row verified, skipping admin review",
    )
    args = parser.parse_args()
    seed = load()
    errors = validate(seed)
    for error in errors:
        print(f"ERROR {error}", file=sys.stderr)
    if errors:
        return 1
    dated = sum(1 for r in seed["scholarships"] if r.get("next_deadline")) + sum(
        1 for p in seed["programs"] for r in p.get("rounds", []) if r.get("deadline")
    )
    print(
        f"{len(seed['scholarships'])} scholarships, {len(seed['institutions'])} institutions, "
        f"{len(seed['programs'])} programs, {dated} confirmed dates; "
        + ("published on load (--publish)" if args.publish else "all unverified on load")
    )
    if args.dry_run:
        return 0
    asyncio.run(_run(args.publish))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
