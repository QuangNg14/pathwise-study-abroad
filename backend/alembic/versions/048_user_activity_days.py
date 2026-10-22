"""user_activity_days

Revision: 048
Create Date: 2026-10-19

One row per user, UTC day and action (visit, practice, mock, export) so daily/weekly
actives and cohort retention can be measured. Independent of users.last_active_on, which
only moves for streak-earning actions.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "048"
down_revision: str | None = "047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS user_activity_days (
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day DATE NOT NULL,
        action VARCHAR(16) NOT NULL,
        count INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (user_id, day, action)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_user_activity_days_day ON user_activity_days (day)",
    "ALTER TABLE user_activity_days ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = ("DROP TABLE IF EXISTS user_activity_days",)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
