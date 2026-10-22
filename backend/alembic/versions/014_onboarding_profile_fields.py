"""Add onboarding fields to user_profiles

Revision: 014
Create Date: 2026-06-16

Adds goals, linkedin_url, is_job_seeking, onboarding_completed to user_profiles.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "014"
down_revision: str | None = "013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("goals", sa.JSON(), nullable=True))
    op.add_column("user_profiles", sa.Column("linkedin_url", sa.String(), nullable=True))
    op.add_column("user_profiles", sa.Column("is_job_seeking", sa.Boolean(), nullable=True))
    op.add_column("user_profiles", sa.Column("onboarding_completed", sa.Boolean(), server_default="false", nullable=False))


def downgrade() -> None:
    op.drop_column("user_profiles", "onboarding_completed")
    op.drop_column("user_profiles", "is_job_seeking")
    op.drop_column("user_profiles", "linkedin_url")
    op.drop_column("user_profiles", "goals")
