"""Dodo Payments customer id on users

Revision: 046
Create Date: 2026-10-17

users.dodo_customer_id links an account to its Dodo Payments customer (set from the first
verified Dodo webhook) so subscription events can be matched and the customer portal opened.
Nullable and additive: older application code ignores the column.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "046"
down_revision: str | None = "045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS dodo_customer_id VARCHAR NULL",
    "CREATE INDEX IF NOT EXISTS ix_users_dodo_customer_id ON users (dodo_customer_id)",
)

DOWNGRADE = (
    "DROP INDEX IF EXISTS ix_users_dodo_customer_id",
    "ALTER TABLE users DROP COLUMN IF EXISTS dodo_customer_id",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
