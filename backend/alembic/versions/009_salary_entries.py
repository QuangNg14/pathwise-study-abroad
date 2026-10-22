"""Add salary_entries table for compensation insights.

Revision ID: 009_salary
Revises: 008_learning
Create Date: 2026-05-25
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "009"
down_revision: str | None = "008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "salary_entries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("company", sa.String(150), nullable=False, index=True),
        sa.Column("role", sa.String(200), nullable=False),
        sa.Column("level", sa.String(50), nullable=True),
        sa.Column("location", sa.String(100), nullable=True),
        sa.Column("years_experience", sa.Float, nullable=True),
        sa.Column("base_salary", sa.Float, nullable=True),
        sa.Column("bonus", sa.Float, nullable=True),
        sa.Column("stock_annual", sa.Float, nullable=True),
        sa.Column("sign_on", sa.Float, nullable=True),
        sa.Column("total_comp", sa.Float, nullable=False, index=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("offer_year", sa.Integer, nullable=True),
        sa.Column("source", sa.String(100), nullable=True),
        sa.Column("is_verified", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_salary_company_role", "salary_entries", ["company", "role"])


def downgrade():
    op.drop_table("salary_entries")
