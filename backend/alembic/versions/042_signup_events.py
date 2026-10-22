"""Signup events for signup velocity checks

Revision: 042
Create Date: 2026-10-15

signup_events gets one row per new account (app.services.signup_guard): the keyed hash of
the client IP and, when the welcome credits were withheld, the reason. user_id is SET NULL on
account deletion; rows older than the retention window are purged on later signups. RLS is
enabled with no policies, so the Supabase Data API gets nothing while the backend (table owner)
is unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "042"
down_revision: str | None = "041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS signup_events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
        ip_hash VARCHAR(64) NULL,
        flagged_reason VARCHAR(32) NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_signup_events_user_id ON signup_events (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_signup_events_ip_hash_created_at "
    "ON signup_events (ip_hash, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_signup_events_created_at ON signup_events (created_at)",
    "ALTER TABLE signup_events ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = ("DROP TABLE IF EXISTS signup_events",)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
