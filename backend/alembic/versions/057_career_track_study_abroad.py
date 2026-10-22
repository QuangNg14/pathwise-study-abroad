"""career_track values for the study-abroad courses

Revision: 057
Create Date: 2026-10-17

Adds ai_work, undergrad_admissions and grad_admissions. A new enum value cannot be used in
the transaction that adds it, so no migration seeds rows with them; seed scripts run later.
Postgres cannot drop enum values, so the downgrade is a no-op (unused values are harmless).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "057"
down_revision: str | None = "056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TYPE career_track ADD VALUE IF NOT EXISTS 'ai_work'",
    "ALTER TYPE career_track ADD VALUE IF NOT EXISTS 'undergrad_admissions'",
    "ALTER TYPE career_track ADD VALUE IF NOT EXISTS 'grad_admissions'",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    pass
