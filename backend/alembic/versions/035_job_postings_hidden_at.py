"""Add job_postings.hidden_at and hidden_reason so a hidden posting stays hidden

Revision: 035
Create Date: 2026-10-15

The crawler upsert reactivates every posting a feed still lists. A row with hidden_at set
keeps is_active = false instead, so a dead link hidden by hand is not shown again by the
next crawl.

Backfill:
* dead_link: rows the 2026-10-15 link check deactivated (archive.content_backup_20261014,
  tbl = 'job_postings', col = 'is_active', true -> false) that are still inactive. The
  archive table exists only where that check ran, so the backfill is guarded.
* source_disabled: active zapply.jobs postings. Their only source (the codicate feed) is
  turned off because about half of its links were dead, and nothing rechecks them.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "035"
down_revision: str | None = "034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_COLUMNS = """
ALTER TABLE job_postings
    ADD COLUMN IF NOT EXISTS hidden_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS hidden_reason VARCHAR(40) NULL
"""
HIDE_DEAD_LINKS = """
DO $$
BEGIN
    IF to_regclass('archive.content_backup_20261014') IS NOT NULL THEN
        UPDATE job_postings SET hidden_at = now(), hidden_reason = 'dead_link'
        WHERE hidden_at IS NULL
          AND NOT is_active
          AND id::text IN (
              SELECT row_id FROM archive.content_backup_20261014
              WHERE tbl = 'job_postings'
                AND col = 'is_active'
                AND lower(old_value) LIKE 'true%'
                AND lower(new_value) = 'false'
          );
    END IF;
END $$
"""
HIDE_ZAPPLY = """
UPDATE job_postings
SET is_active = false, hidden_at = now(), hidden_reason = 'source_disabled'
WHERE hidden_at IS NULL AND is_active AND apply_url ILIKE '%://zapply.jobs/%'
"""
DROP_COLUMNS = """
ALTER TABLE job_postings
    DROP COLUMN IF EXISTS hidden_reason,
    DROP COLUMN IF EXISTS hidden_at
"""


def upgrade() -> None:
    op.execute(sa.text(ADD_COLUMNS))
    op.execute(sa.text(HIDE_DEAD_LINKS))
    op.execute(sa.text(HIDE_ZAPPLY))


def downgrade() -> None:
    op.execute(sa.text(DROP_COLUMNS))
