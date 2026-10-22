"""User acquisition survey ("How did you hear about us?") and first-visit attribution

Revision: 044
Create Date: 2026-10-16

user_acquisition holds one row per user (app.api.acquisition): the self-reported sources,
optional free text, whether the survey was skipped, and the passive first-visit attribution
(utm_*, referrer host, landing path, client-inferred source). Rows cascade on account
deletion. RLS is enabled with no policies, so the Supabase Data API gets nothing while the
backend (table owner) is unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "044"
down_revision: str | None = "043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS user_acquisition (
        user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        sources TEXT[] NOT NULL DEFAULT '{}',
        other_text VARCHAR(200) NULL,
        inferred_source VARCHAR(32) NULL,
        utm_source VARCHAR(100) NULL,
        utm_medium VARCHAR(100) NULL,
        utm_campaign VARCHAR(100) NULL,
        referrer_host VARCHAR(255) NULL,
        landing_path VARCHAR(500) NULL,
        skipped BOOLEAN NOT NULL DEFAULT false,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_user_acquisition_created_at ON user_acquisition (created_at)",
    "ALTER TABLE user_acquisition ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = ("DROP TABLE IF EXISTS user_acquisition",)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
