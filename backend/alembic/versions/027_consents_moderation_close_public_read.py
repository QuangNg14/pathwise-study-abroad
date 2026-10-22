"""Consent records, content reports, user blocks; close the public Data API read path

Revision: 027
Create Date: 2026-10-08

user_consents keeps one row per grant (purpose, policy version, evidence) and stamps
withdrawn_at on withdrawal. content_reports and user_blocks back the report/block
controls and the moderator queue. All three have RLS enabled with no policies: the
backend connects as the table owner, and the Supabase Data API gets nothing.

The anon/authenticated SELECT policies on resume_profiles and company_metadata let anyone
holding the publishable key read resume data (names, universities, resume_json) through
the Data API. Every policy on those two tables is dropped; RLS stays enabled, so the
tables become unreachable from the Data API while the backend (postgres role, bypasses
RLS) is unaffected.

Depends on 026 (question_solutions), which merges first.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "027"
down_revision: str | None = "026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CREATE_USER_CONSENTS = """
CREATE TABLE IF NOT EXISTS user_consents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose VARCHAR(40) NOT NULL,
    policy_version VARCHAR(20) NOT NULL,
    granted BOOLEAN NOT NULL DEFAULT true,
    granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    withdrawn_at TIMESTAMPTZ NULL,
    ip_hash VARCHAR(64) NULL,
    user_agent VARCHAR(400) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT user_consents_purpose_check CHECK (
        purpose IN ('ai_processing', 'marketing_email', 'cross_border_transfer', 'terms')
    )
)
"""

CREATE_USER_CONSENTS_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_user_consents_user_id_purpose "
    "ON user_consents (user_id, purpose)"
)

CREATE_CONTENT_REPORTS = """
CREATE TABLE IF NOT EXISTS content_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reporter_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    target_type VARCHAR(40) NOT NULL,
    target_id VARCHAR(120) NOT NULL,
    reason VARCHAR(40) NOT NULL,
    details TEXT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    resolved_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT content_reports_target_type_check CHECK (
        target_type IN ('resume_profile', 'interview_question', 'structured_question',
                        'oa_problem', 'practice_problem', 'solution', 'user')
    ),
    CONSTRAINT content_reports_status_check CHECK (status IN ('open', 'resolved', 'dismissed'))
)
"""

CREATE_CONTENT_REPORTS_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_content_reports_reporter_id ON content_reports (reporter_id)",
    "CREATE INDEX IF NOT EXISTS ix_content_reports_status_created_at "
    "ON content_reports (status, created_at)",
)

CREATE_USER_BLOCKS = """
CREATE TABLE IF NOT EXISTS user_blocks (
    blocker_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blocked_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (blocker_id, blocked_id),
    CONSTRAINT user_blocks_not_self CHECK (blocker_id <> blocked_id)
)
"""

ENABLE_RLS = (
    "ALTER TABLE user_consents ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE content_reports ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE user_blocks ENABLE ROW LEVEL SECURITY",
)

DROP_PUBLIC_READ_POLICIES = """
DO $$
DECLARE
    pol record;
BEGIN
    FOR pol IN
        SELECT policyname, schemaname, tablename
        FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename IN ('resume_profiles', 'company_metadata')
    LOOP
        EXECUTE format(
            'DROP POLICY IF EXISTS %I ON %I.%I', pol.policyname, pol.schemaname, pol.tablename
        );
    END LOOP;
END
$$
"""

DROP_TABLES = (
    "DROP TABLE IF EXISTS user_blocks",
    "DROP TABLE IF EXISTS content_reports",
    "DROP TABLE IF EXISTS user_consents",
)


def upgrade() -> None:
    op.execute(sa.text(CREATE_USER_CONSENTS))
    op.execute(sa.text(CREATE_USER_CONSENTS_INDEX))
    op.execute(sa.text(CREATE_CONTENT_REPORTS))
    for stmt in CREATE_CONTENT_REPORTS_INDEXES:
        op.execute(sa.text(stmt))
    op.execute(sa.text(CREATE_USER_BLOCKS))
    for stmt in ENABLE_RLS:
        op.execute(sa.text(stmt))
    op.execute(sa.text(DROP_PUBLIC_READ_POLICIES))


def downgrade() -> None:
    # The dropped resume_profiles/company_metadata policies are not recreated: no public read.
    for stmt in DROP_TABLES:
        op.execute(sa.text(stmt))
