"""Practice problem origin, rewrite stamp and private archive of third-party wording

Revision: 028
Create Date: 2026-10-08

practice_problems.content_origin records where a row's wording came from, backfilled from
the source_url host (mapping mirrored by app.services.content_origin.ORIGIN_HOSTS).
rewritten_at is stamped once a third-party row has been reworded; until then the product
hides it from non-staff (see app.services.entitlements.exposure_filter).

archive.practice_problems_original keeps the pre-rewrite title, description, hints and
source_url of every third-party row for private reference. Like the other archive tables
it is outside the ORM; RLS is enabled with no policies so the Data API gets nothing.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "028"
down_revision: str | None = "027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORIGIN_HOSTS: tuple[tuple[str, str], ...] = (
    ("tryexponent.com", "tryexponent"),
    ("geeksforgeeks.org", "geeksforgeeks"),
    ("mergersandinquisitions.com", "mergers_inquisitions"),
    ("leetcode.com", "leetcode"),
    ("github.com", "open_license"),
)

THIRD_PARTY_ORIGINS: tuple[str, ...] = (
    "tryexponent",
    "geeksforgeeks",
    "mergers_inquisitions",
    "leetcode",
)

_HOST_SQL = (
    "lower(substring(btrim(source_url) "
    "FROM '^[A-Za-z][A-Za-z0-9+.-]*://(?:[^@/?#]*@)?([^/:?#]+)'))"
)
_ORIGIN_CASE = (
    "CASE "
    + " ".join(
        f"WHEN host = '{domain}' OR host LIKE '%.{domain}' THEN '{origin}'"
        for domain, origin in ORIGIN_HOSTS
    )
    + " ELSE 'original' END"
)
_THIRD_PARTY_SQL = ", ".join(f"'{o}'" for o in THIRD_PARTY_ORIGINS)

ADD_COLUMNS = (
    "ALTER TABLE practice_problems "
    "ADD COLUMN content_origin VARCHAR(32) NOT NULL DEFAULT 'original'",
    "ALTER TABLE practice_problems ADD COLUMN rewritten_at TIMESTAMPTZ NULL",
)

BACKFILL_ORIGIN = (
    "UPDATE practice_problems p SET content_origin = m.origin "
    f"FROM (SELECT id, {_ORIGIN_CASE} AS origin "
    f"FROM (SELECT id, {_HOST_SQL} AS host FROM practice_problems) h) m "
    "WHERE m.id = p.id AND m.origin <> 'original'"
)

CREATE_ORIGIN_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_practice_problems_content_origin "
    "ON practice_problems (content_origin)"
)

CREATE_ARCHIVE = """
CREATE TABLE IF NOT EXISTS archive.practice_problems_original (
    id           uuid PRIMARY KEY,
    title        text,
    description  text,
    hints        jsonb,
    source_url   text,
    archived_at  timestamptz NOT NULL DEFAULT now()
)
"""

COPY_ARCHIVE = (
    "INSERT INTO archive.practice_problems_original (id, title, description, hints, source_url) "
    "SELECT id, title, description, hints, source_url FROM practice_problems "
    f"WHERE content_origin IN ({_THIRD_PARTY_SQL}) "
    "ON CONFLICT (id) DO NOTHING"
)

ARCHIVE_RLS = "ALTER TABLE archive.practice_problems_original ENABLE ROW LEVEL SECURITY"

ARCHIVE_COMMENT = (
    "COMMENT ON TABLE archive.practice_problems_original IS "
    "'INTERNAL PRIVATE ARCHIVE - not a product read path'"
)

UPGRADE = (
    *ADD_COLUMNS,
    BACKFILL_ORIGIN,
    CREATE_ORIGIN_INDEX,
    "CREATE SCHEMA IF NOT EXISTS archive",
    CREATE_ARCHIVE,
    COPY_ARCHIVE,
    ARCHIVE_RLS,
    ARCHIVE_COMMENT,
)

DOWNGRADE = (
    "DROP INDEX IF EXISTS ix_practice_problems_content_origin",
    "ALTER TABLE practice_problems DROP COLUMN IF EXISTS rewritten_at",
    "ALTER TABLE practice_problems DROP COLUMN IF EXISTS content_origin",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    # Rewritten rows keep their new wording; the archive stays as the only copy of the originals.
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
