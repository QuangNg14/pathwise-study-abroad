"""Codify resume_contributions and company_metadata

Revision: 041
Create Date: 2026-10-15

Both tables exist in production but were created outside Alembic
(scripts/apply_contributions_schema.py and a manual load), so a database built with
`alembic upgrade head` lacked them and /admin/contributions and
/interviews/company-meta/{company} returned 500. The DDL mirrors the live production schema and
is idempotent, so this revision is a no-op for those tables in production.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "041"
down_revision: str | None = "040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS resume_contributions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid REFERENCES users(id) ON DELETE CASCADE,
        kind varchar(20) NOT NULL DEFAULT 'resume',
        claimed_name varchar(160),
        claimed_company varchar(160),
        resume_key text,
        screenshot_key text,
        status varchar(20) NOT NULL DEFAULT 'pending',
        verification jsonb,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_resume_contrib_user ON resume_contributions (user_id)",
    """
    CREATE TABLE IF NOT EXISTS company_metadata (
        slug varchar(120) PRIMARY KEY,
        name varchar(160) NOT NULL,
        tagline text,
        description text,
        industry varchar(120),
        website text,
        linkedin text,
        twitter text,
        careers text,
        jobs_url text,
        culture_url text,
        engineering_blog_url text,
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "ALTER TABLE resume_contributions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE company_metadata ENABLE ROW LEVEL SECURITY",
)

# Production rows predate this revision, so only empty tables (those this revision created on a
# fresh database) are dropped.
DOWNGRADE = """
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM company_metadata) THEN
        DROP TABLE company_metadata;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM resume_contributions) THEN
        DROP TABLE resume_contributions;
    END IF;
END $$
"""


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(sa.text(statement))


def downgrade() -> None:
    op.execute(sa.text(DOWNGRADE))
