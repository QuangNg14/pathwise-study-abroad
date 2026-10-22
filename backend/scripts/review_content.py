"""Review gated content: report, list, approve, reject or reset rows before users see them.

Every user-facing content table (app.services.publication.GATED_TABLES) carries review_status.
Rows a script ingests arrive as pending and stay out of the product until approved here. Each
change is recorded in content_review_audit (table, row, previous and new status, reviewer, note).
Status changes are a dry run unless --apply: they run in a transaction that is rolled back.

Rows are selected with --ids, or with --status plus an optional --match COLUMN=LIKE pattern on
any column of the table (for example slug=aiw-% for the AI@Work lessons).

Usage (from backend/):
    uv run python scripts/review_content.py stats
    uv run python scripts/review_content.py list resources --status pending
    uv run python scripts/review_content.py approve resources --ids <id> <id> --reviewer you
    uv run python scripts/review_content.py approve learning_lessons --status pending \\
        --match slug=aiw-% --reviewer you --note "AI@Work lessons" --apply
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from app.services.publication import GATED_TABLES, REVIEW_STATUSES  # noqa: E402

NEW_STATUS = {"approve": "approved", "reject": "rejected", "reset": "pending"}
LABEL_SQL = {
    "interview_questions": "concat_ws(' / ', company, interview_stage, left(body_text, 60))",
    "interview_question_details": "concat_ws(' / ', company, title)",
    "practice_problems": "title",
    "oa_problems": "concat_ws(' / ', company, title)",
    "company_prep_pages": "company",
    "resources": "concat_ws(' / ', resource_type, title)",
    "pathwise_kb_entries": "concat_ws(' / ', entry_type::text, title)",
    "learning_lessons": "concat_ws(' / ', slug, title)",
}


async def stats(db: AsyncSession) -> dict[str, dict[str, int]]:
    """Row counts per review status for every gated table."""
    out: dict[str, dict[str, int]] = {}
    for table in GATED_TABLES:
        counts = dict.fromkeys(REVIEW_STATUSES, 0)
        rows = await db.execute(text(f"SELECT review_status, count(*) FROM {table} GROUP BY 1"))
        counts.update({status: int(n) for status, n in rows})
        out[table] = counts
    return out


async def _selection(
    db: AsyncSession,
    table: str,
    alias: str,
    ids: list[str] | None,
    status: str | None,
    match: str | None,
) -> tuple[str, dict[str, object]]:
    clauses: list[str] = []
    params: dict[str, object] = {}
    if ids:
        clauses.append(f"{alias}.id = ANY(CAST(:ids AS uuid[]))")
        params["ids"] = ids
    if status:
        clauses.append(f"{alias}.review_status = :status")
        params["status"] = status
    if match:
        column, sep, pattern = match.partition("=")
        known = await db.execute(
            text(
                "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
                "AND table_name = :table AND column_name = :column"
            ),
            {"table": table, "column": column},
        )
        if not sep or known.first() is None:
            raise ValueError(f"--match needs COLUMN=PATTERN with a column of {table}")
        clauses.append(f'CAST({alias}."{column}" AS text) LIKE :pattern')
        params["pattern"] = pattern
    return " AND ".join(clauses) or "TRUE", params


async def list_rows(
    db: AsyncSession,
    table: str,
    *,
    status: str | None = None,
    match: str | None = None,
    limit: int = 50,
) -> list[tuple[str, str, str]]:
    """(id, review_status, label) of the selected rows."""
    where, params = await _selection(db, table, "r", None, status, match)
    rows = await db.execute(
        text(
            f"SELECT CAST(r.id AS text), r.review_status, {LABEL_SQL[table]} FROM {table} r "
            f"WHERE {where} ORDER BY 3, 1 LIMIT :limit"
        ),
        {**params, "limit": limit},
    )
    return [(row[0], row[1], row[2] or "") for row in rows]


async def set_status(
    db: AsyncSession,
    table: str,
    action: str,
    *,
    reviewer: str,
    ids: list[str] | None = None,
    status: str | None = None,
    match: str | None = None,
    note: str | None = None,
) -> int:
    """Move the selected rows to the action's status and audit each change; returns the count."""
    if not (ids or status):
        raise ValueError("select rows with --ids or --status")
    new = NEW_STATUS[action]
    where, params = await _selection(db, table, "prev", ids, status, match)
    # Joining the table to itself exposes each row's status from before the update; requiring the
    # current status to still match it skips rows another review changed in the meantime.
    result = await db.execute(
        text(f"""
            WITH changed AS (
                UPDATE {table} AS t SET review_status = :new
                FROM {table} AS prev
                WHERE t.id = prev.id AND prev.review_status <> :new
                  AND t.review_status = prev.review_status AND {where}
                RETURNING t.id, prev.review_status AS previous
            )
            INSERT INTO content_review_audit
                (content_table, content_id, action, previous_status, new_status, reviewer, note)
            SELECT :table, id, :action, previous, :new, :reviewer, :note FROM changed
        """),
        {
            **params,
            "new": new,
            "table": table,
            "action": action,
            "reviewer": reviewer,
            "note": note,
        },
    )
    return int(result.rowcount or 0)


async def main(args: argparse.Namespace) -> int:
    from app.database import _get_engine

    _get_engine()
    from app.database import _AsyncSessionLocal

    assert _AsyncSessionLocal is not None
    async with _AsyncSessionLocal() as db:
        if args.command == "stats":
            for table, counts in (await stats(db)).items():
                print(f"{table:28} " + "  ".join(f"{s}={n}" for s, n in counts.items()))
            return 0
        if args.command == "list":
            rows = await list_rows(
                db, args.table, status=args.status, match=args.match, limit=args.limit
            )
            for row_id, row_status, label in rows:
                print(f"{row_id}  {row_status:8}  {label[:100]}")
            print(f"{len(rows)} rows")
            return 0
        changed = await set_status(
            db,
            args.table,
            args.command,
            reviewer=args.reviewer,
            ids=args.ids,
            status=args.status,
            match=args.match,
            note=args.note,
        )
        if args.apply:
            await db.commit()
            print(f"{args.table}: {changed} rows set to {NEW_STATUS[args.command]}")
        else:
            await db.rollback()
            print(f"dry run: {changed} {args.table} rows would change; rerun with --apply")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats", help="counts per review status")
    listing = commands.add_parser("list", help="show rows")
    listing.add_argument("table", choices=GATED_TABLES)
    listing.add_argument("--status", choices=REVIEW_STATUSES)
    listing.add_argument("--match", metavar="COLUMN=PATTERN")
    listing.add_argument("--limit", type=int, default=50)
    for action in NEW_STATUS:
        change = commands.add_parser(action, help=f"set review_status to {NEW_STATUS[action]}")
        change.add_argument("table", choices=GATED_TABLES)
        change.add_argument("--ids", nargs="+", metavar="ID")
        change.add_argument("--status", choices=REVIEW_STATUSES)
        change.add_argument("--match", metavar="COLUMN=PATTERN")
        change.add_argument("--reviewer", required=True)
        change.add_argument("--note")
        change.add_argument("--apply", action="store_true", help="commit the change")
    return parser


if __name__ == "__main__":
    sys.exit(asyncio.run(main(_parser().parse_args())))
