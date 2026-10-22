"""Add original_file_url to resumes

Revision ID: 003
Revises: 002
Create Date: 2026-03-21
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column("original_file_url", sa.String(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("resumes", "original_file_url")
