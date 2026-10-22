"""talent_pool consent purpose

Revision: 047
Create Date: 2026-10-19

Adds 'talent_pool' to the user_consents purpose check so members can opt in to being
introduced to hiring companies. Downgrade removes those grants before restoring the old check.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "047"
down_revision: str | None = "046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "ALTER TABLE user_consents DROP CONSTRAINT IF EXISTS user_consents_purpose_check",
    "ALTER TABLE user_consents ADD CONSTRAINT user_consents_purpose_check CHECK ("
    "purpose IN ('ai_processing', 'marketing_email', 'cross_border_transfer', 'terms', "
    "'talent_pool'))",
)

DOWNGRADE = (
    "DELETE FROM user_consents WHERE purpose = 'talent_pool'",
    "ALTER TABLE user_consents DROP CONSTRAINT IF EXISTS user_consents_purpose_check",
    "ALTER TABLE user_consents ADD CONSTRAINT user_consents_purpose_check CHECK ("
    "purpose IN ('ai_processing', 'marketing_email', 'cross_border_transfer', 'terms'))",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
