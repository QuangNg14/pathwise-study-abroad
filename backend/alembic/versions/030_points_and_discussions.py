"""Contribution points, content unlocks, referrals and discussions

Revision: 030
Create Date: 2026-10-10

points_transactions is the points ledger. UNIQUE(user_id, reason, ref_type, ref_id) makes
every award idempotent; users.points_balance / points_lifetime are the running totals kept in
step by app.services.points. content_unlocks records items bought with points (30 days).

users gains the points totals, the 90-day level decay anchor (last_contribution_at), streak
state, the one-time Pro trial marker and a referral code / referrer link.

discussion_threads / discussion_posts / post_votes / post_confirmations back the company and
question discussions. review_votes holds Level 3+ community review decisions on pending posts and
contributions; matched decisions earn review_match points once the item is resolved.
content_reports accepts discussion_post targets and gains a per-report weight (x3 for Level 3+). All new tables have RLS
enabled with no policies: the Supabase Data API gets nothing, the backend is unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "030"
down_revision: str | None = "029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALTER_USERS = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS points_balance INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS points_lifetime INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_contribution_at TIMESTAMPTZ NULL",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS streak_days INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_active_on DATE NULL",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS pro_trial_used_at TIMESTAMPTZ NULL",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code VARCHAR(16) NULL",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS referred_by_user_id UUID NULL "
    "REFERENCES users(id) ON DELETE SET NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_users_referral_code ON users (referral_code) "
    "WHERE referral_code IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_users_referred_by_user_id ON users (referred_by_user_id)",
)

CREATE_POINTS_TRANSACTIONS = """
CREATE TABLE IF NOT EXISTS points_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    delta INTEGER NOT NULL,
    reason VARCHAR(40) NOT NULL,
    ref_type VARCHAR(40) NOT NULL DEFAULT '',
    ref_id VARCHAR(160) NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT points_transactions_award_key UNIQUE (user_id, reason, ref_type, ref_id)
)
"""

CREATE_CONTENT_UNLOCKS = """
CREATE TABLE IF NOT EXISTS content_unlocks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_type VARCHAR(40) NOT NULL,
    item_id VARCHAR(120) NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT content_unlocks_item_key UNIQUE (user_id, item_type, item_id),
    CONSTRAINT content_unlocks_item_type_check CHECK (
        item_type IN ('resume', 'interview_question', 'structured_question')
    )
)
"""

CREATE_DISCUSSION_THREADS = """
CREATE TABLE IF NOT EXISTS discussion_threads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_type VARCHAR(20) NOT NULL,
    target_id VARCHAR(200) NOT NULL,
    title VARCHAR(200) NOT NULL,
    author_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'visible',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_activity_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT discussion_threads_target_type_check CHECK (
        target_type IN ('company', 'question', 'kb_entry')
    ),
    CONSTRAINT discussion_threads_status_check CHECK (
        status IN ('visible', 'pending', 'hidden', 'removed')
    )
)
"""

CREATE_DISCUSSION_POSTS = """
CREATE TABLE IF NOT EXISTS discussion_posts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id UUID NOT NULL REFERENCES discussion_threads(id) ON DELETE CASCADE,
    parent_id UUID NULL REFERENCES discussion_posts(id) ON DELETE CASCADE,
    author_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    body TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    helpful BOOLEAN NOT NULL DEFAULT false,
    score INTEGER NOT NULL DEFAULT 0,
    confirm_count INTEGER NOT NULL DEFAULT 0,
    prescreen JSONB NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT discussion_posts_status_check CHECK (
        status IN ('visible', 'pending', 'hidden', 'removed')
    )
)
"""

CREATE_POST_VOTES = """
CREATE TABLE IF NOT EXISTS post_votes (
    post_id UUID NOT NULL REFERENCES discussion_posts(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    weight SMALLINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (post_id, user_id)
)
"""

CREATE_POST_CONFIRMATIONS = """
CREATE TABLE IF NOT EXISTS post_confirmations (
    post_id UUID NOT NULL REFERENCES discussion_posts(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (post_id, user_id)
)
"""

CREATE_REVIEW_VOTES = """
CREATE TABLE IF NOT EXISTS review_votes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reviewer_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_type VARCHAR(20) NOT NULL,
    item_id VARCHAR(80) NOT NULL,
    decision VARCHAR(10) NOT NULL,
    outcome VARCHAR(10) NULL,
    matched BOOLEAN NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ NULL,
    CONSTRAINT review_votes_item_key UNIQUE (reviewer_id, item_type, item_id),
    CONSTRAINT review_votes_item_type_check CHECK (
        item_type IN ('discussion_post', 'contribution')
    ),
    CONSTRAINT review_votes_decision_check CHECK (decision IN ('approve', 'reject')),
    CONSTRAINT review_votes_outcome_check CHECK (
        outcome IS NULL OR outcome IN ('approve', 'reject')
    )
)
"""

CREATE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_points_transactions_user_created "
    "ON points_transactions (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_content_unlocks_user_expires "
    "ON content_unlocks (user_id, expires_at)",
    "CREATE INDEX IF NOT EXISTS ix_discussion_threads_target "
    "ON discussion_threads (target_type, target_id, last_activity_at)",
    "CREATE INDEX IF NOT EXISTS ix_discussion_posts_thread_created "
    "ON discussion_posts (thread_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_discussion_posts_author_created "
    "ON discussion_posts (author_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_post_votes_user ON post_votes (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_review_votes_item ON review_votes (item_type, item_id)",
)

NEW_TABLES = (
    "points_transactions",
    "content_unlocks",
    "discussion_threads",
    "discussion_posts",
    "post_votes",
    "post_confirmations",
    "review_votes",
)

REPORT_TARGETS = (
    "'resume_profile', 'interview_question', 'structured_question', "
    "'oa_problem', 'practice_problem', 'solution', 'user'"
)

SET_REPORT_TARGETS = (
    "ALTER TABLE content_reports DROP CONSTRAINT IF EXISTS content_reports_target_type_check",
    "ALTER TABLE content_reports ADD CONSTRAINT content_reports_target_type_check "
    f"CHECK (target_type IN ({REPORT_TARGETS}, 'discussion_post'))",
    "ALTER TABLE content_reports ADD COLUMN IF NOT EXISTS weight SMALLINT NOT NULL DEFAULT 1",
)

RESTORE_REPORT_TARGETS = (
    "ALTER TABLE content_reports DROP COLUMN IF EXISTS weight",
    "DELETE FROM content_reports WHERE target_type = 'discussion_post'",
    "ALTER TABLE content_reports DROP CONSTRAINT IF EXISTS content_reports_target_type_check",
    "ALTER TABLE content_reports ADD CONSTRAINT content_reports_target_type_check "
    f"CHECK (target_type IN ({REPORT_TARGETS}))",
)

DROP_TABLES = tuple(f"DROP TABLE IF EXISTS {table}" for table in reversed(NEW_TABLES))

DROP_USER_COLUMNS = (
    "DROP INDEX IF EXISTS ix_users_referred_by_user_id",
    "DROP INDEX IF EXISTS ux_users_referral_code",
    "ALTER TABLE users DROP COLUMN IF EXISTS referred_by_user_id",
    "ALTER TABLE users DROP COLUMN IF EXISTS referral_code",
    "ALTER TABLE users DROP COLUMN IF EXISTS pro_trial_used_at",
    "ALTER TABLE users DROP COLUMN IF EXISTS last_active_on",
    "ALTER TABLE users DROP COLUMN IF EXISTS streak_days",
    "ALTER TABLE users DROP COLUMN IF EXISTS last_contribution_at",
    "ALTER TABLE users DROP COLUMN IF EXISTS points_lifetime",
    "ALTER TABLE users DROP COLUMN IF EXISTS points_balance",
)


def upgrade() -> None:
    for stmt in ALTER_USERS:
        op.execute(sa.text(stmt))
    for ddl in (
        CREATE_POINTS_TRANSACTIONS,
        CREATE_CONTENT_UNLOCKS,
        CREATE_DISCUSSION_THREADS,
        CREATE_DISCUSSION_POSTS,
        CREATE_POST_VOTES,
        CREATE_POST_CONFIRMATIONS,
        CREATE_REVIEW_VOTES,
    ):
        op.execute(sa.text(ddl))
    for stmt in CREATE_INDEXES:
        op.execute(sa.text(stmt))
    for table in NEW_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
    for stmt in SET_REPORT_TARGETS:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in RESTORE_REPORT_TARGETS:
        op.execute(sa.text(stmt))
    for stmt in DROP_TABLES:
        op.execute(sa.text(stmt))
    for stmt in DROP_USER_COLUMNS:
        op.execute(sa.text(stmt))
