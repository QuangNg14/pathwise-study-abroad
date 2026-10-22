"""Add company_prep_pages.rewritten_at for third-party role guides

Revision: 032
Create Date: 2026-10-14

Prep pages imported from a third-party guide site (source_vault_path contains "tryexponent")
are served to staff only until they are rewritten as original Pathwise text; rewritten_at
marks that rewrite. NULL for every existing row, so nothing new becomes public.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "032"
down_revision: str | None = "031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ADD_COLUMN = (
    "ALTER TABLE company_prep_pages ADD COLUMN IF NOT EXISTS rewritten_at TIMESTAMPTZ NULL"
)
DROP_COLUMN = "ALTER TABLE company_prep_pages DROP COLUMN IF EXISTS rewritten_at"


def upgrade() -> None:
    op.execute(sa.text(ADD_COLUMN))


def downgrade() -> None:
    op.execute(sa.text(DROP_COLUMN))
