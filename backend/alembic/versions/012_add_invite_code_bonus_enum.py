"""Add invite_code_bonus to credit_action enum

Revision: 012
Create Date: 2026-06-11

The Python CreditAction enum defines 'invite_code_bonus' but the Postgres enum
type was created without this value. This migration adds it.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "012"
down_revision: str | None = "011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── Extend credit_action enum ─────────────────────────────────────────────
    op.execute(sa.text("ALTER TYPE credit_action ADD VALUE IF NOT EXISTS 'invite_code_bonus'"))


def downgrade() -> None:
    # PostgreSQL does not support removing values from enums.
    # The downgrade is a no-op.
    pass
