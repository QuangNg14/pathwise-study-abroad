"""Discord account link columns on users

Revision: 040
Create Date: 2026-10-15

Nullable columns only, so the previous release keeps working against the new schema.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "040"
down_revision: str | None = "039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS discord_user_id VARCHAR(32)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS discord_username VARCHAR(64)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS discord_linked_at TIMESTAMPTZ",
    # NULLs never collide in a unique index, so unlinked users are unaffected.
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_discord_user_id ON users (discord_user_id)",
)
DOWNGRADE = (
    "DROP INDEX IF EXISTS ix_users_discord_user_id",
    "ALTER TABLE users DROP COLUMN IF EXISTS discord_linked_at",
    "ALTER TABLE users DROP COLUMN IF EXISTS discord_username",
    "ALTER TABLE users DROP COLUMN IF EXISTS discord_user_id",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(sa.text(statement))
