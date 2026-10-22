"""Add users.market for region-aware pricing

Revision: 031
Create Date: 2026-10-12

market is the pricing market the user picked (vn | us | other). It only selects which offers
and currency the pricing pages show; NULL means not chosen yet, so request headers decide.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "031"
down_revision: str | None = "030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_COLUMN = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS market VARCHAR(8) NULL "
    "CONSTRAINT users_market_check CHECK (market IN ('vn', 'us', 'other'))"
)
DROP_COLUMN = "ALTER TABLE users DROP COLUMN IF EXISTS market"


def upgrade() -> None:
    op.execute(sa.text(ADD_COLUMN))


def downgrade() -> None:
    op.execute(sa.text(DROP_COLUMN))
