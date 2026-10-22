"""Add users.tier_expires_at for time-limited (PayOS) Pro access

Revision: 021
Create Date: 2026-10-06

PayOS is one-time payment only, so a Pro/Max purchase through it grants a fixed
period of access. tier_expires_at records when that access ends; it stays NULL for
Stripe subscriptions, whose webhooks manage downgrades.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "021"
down_revision: str | None = "020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_COLUMN = "ALTER TABLE users ADD COLUMN IF NOT EXISTS tier_expires_at TIMESTAMPTZ NULL"
DROP_COLUMN = "ALTER TABLE users DROP COLUMN IF EXISTS tier_expires_at"


def upgrade() -> None:
    op.execute(sa.text(ADD_COLUMN))


def downgrade() -> None:
    op.execute(sa.text(DROP_COLUMN))
