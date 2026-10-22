"""Add job_postings.text_locked_at for hand-translated posting text

Revision: 034
Create Date: 2026-10-14

When set, the crawler upsert leaves company, role, location and description_snippet as
stored, so a translated row is not reverted by the next crawl. Rows translated on
2026-10-14 (archive.content_backup_20261014, tbl = 'job_postings') are locked here; that
archive table exists only where the translation ran, so the backfill is guarded.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "034"
down_revision: str | None = "033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_COLUMN = "ALTER TABLE job_postings ADD COLUMN IF NOT EXISTS text_locked_at TIMESTAMPTZ NULL"
LOCK_TRANSLATED = """
DO $$
BEGIN
    IF to_regclass('archive.content_backup_20261014') IS NOT NULL THEN
        UPDATE job_postings SET text_locked_at = now()
        WHERE text_locked_at IS NULL
          AND id::text IN (
              SELECT DISTINCT row_id::text FROM archive.content_backup_20261014
              WHERE tbl = 'job_postings'
          );
    END IF;
END $$
"""
DROP_COLUMN = "ALTER TABLE job_postings DROP COLUMN IF EXISTS text_locked_at"


def upgrade() -> None:
    op.execute(sa.text(ADD_COLUMN))
    op.execute(sa.text(LOCK_TRANSLATED))


def downgrade() -> None:
    op.execute(sa.text(DROP_COLUMN))
