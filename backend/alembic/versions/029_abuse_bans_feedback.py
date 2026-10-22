"""Abuse bans and user feedback

Revision: 029
Create Date: 2026-10-09

abuse_bans holds one row per banned subject ("ip:<addr>" or "user:<clerk_id>") written by
the abuse-protection middleware (app.services.abuse) and the admin ban endpoints. strikes
counts automatic bans and selects the next rung of the escalation ladder.

feedback stores in-app feedback; user_id is SET NULL on account deletion and the client IP
is kept only as a keyed hash. Both tables have RLS enabled with no policies, so the
Supabase Data API gets nothing while the backend (table owner) is unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "029"
down_revision: str | None = "028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CREATE_ABUSE_BANS = """
CREATE TABLE IF NOT EXISTS abuse_bans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subject VARCHAR(200) NOT NULL,
    reason VARCHAR(200) NOT NULL,
    strikes INTEGER NOT NULL DEFAULT 0,
    banned_until TIMESTAMPTZ NULL,
    permanent BOOLEAN NOT NULL DEFAULT false,
    last_path VARCHAR(300) NULL,
    last_user_agent VARCHAR(300) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT abuse_bans_subject_key UNIQUE (subject)
)
"""

CREATE_ABUSE_BANS_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_abuse_bans_active "
    "ON abuse_bans (banned_until) WHERE permanent OR banned_until IS NOT NULL",
)

CREATE_FEEDBACK = """
CREATE TABLE IF NOT EXISTS feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    email VARCHAR(320) NULL,
    category VARCHAR(20) NOT NULL,
    message TEXT NOT NULL,
    page_url VARCHAR(500) NULL,
    locale VARCHAR(20) NULL,
    user_agent VARCHAR(400) NULL,
    ip_hash VARCHAR(64) NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'new',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT feedback_category_check CHECK (category IN ('bug', 'idea', 'content', 'other')),
    CONSTRAINT feedback_status_check CHECK (status IN ('new', 'read', 'resolved'))
)
"""

CREATE_FEEDBACK_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_feedback_user_id ON feedback (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_feedback_status_created_at ON feedback (status, created_at)",
)

ENABLE_RLS = (
    "ALTER TABLE abuse_bans ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE feedback ENABLE ROW LEVEL SECURITY",
)

DROP_TABLES = (
    "DROP TABLE IF EXISTS feedback",
    "DROP TABLE IF EXISTS abuse_bans",
)


def upgrade() -> None:
    op.execute(sa.text(CREATE_ABUSE_BANS))
    for stmt in CREATE_ABUSE_BANS_INDEXES:
        op.execute(sa.text(stmt))
    op.execute(sa.text(CREATE_FEEDBACK))
    for stmt in CREATE_FEEDBACK_INDEXES:
        op.execute(sa.text(stmt))
    for stmt in ENABLE_RLS:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DROP_TABLES:
        op.execute(sa.text(stmt))
