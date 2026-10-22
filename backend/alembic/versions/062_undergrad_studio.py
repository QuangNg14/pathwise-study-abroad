"""Undergrad admissions studio: activity list and honors

Revision: 062
Create Date: 2026-10-17

Common App field limits are enforced in the schema (position 50, organization 100,
description 150, honor title 100 characters). Rows cascade on account deletion; RLS enabled
with no policies. The studio ships behind feature_undergrad and stays adults-only until the
minors DPIA is signed off.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "062"
down_revision: str | None = "061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS activities (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        category VARCHAR(40) NOT NULL,
        role VARCHAR(50) NOT NULL DEFAULT '',
        org VARCHAR(100) NOT NULL DEFAULT '',
        grades INTEGER[] NOT NULL DEFAULT '{}',
        hours_week INTEGER NULL CHECK (hours_week BETWEEN 0 AND 168),
        weeks_year INTEGER NULL CHECK (weeks_year BETWEEN 0 AND 52),
        desc_150 VARCHAR(150) NOT NULL DEFAULT '',
        impact_metric VARCHAR(200) NULL,
        position INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_activities_user_id ON activities (user_id)",
    """
    CREATE TABLE IF NOT EXISTS honors (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title VARCHAR(100) NOT NULL,
        level VARCHAR(15) NOT NULL
            CHECK (level IN ('school', 'provincial', 'national', 'international')),
        grades INTEGER[] NOT NULL DEFAULT '{}',
        position INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_honors_user_id ON honors (user_id)",
    "ALTER TABLE activities ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE honors ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = (
    "DROP TABLE IF EXISTS honors",
    "DROP TABLE IF EXISTS activities",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
