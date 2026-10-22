"""Add interview_question_details table for structured Q&A.

Revision ID: 010
Revises: 009
Create Date: 2026-06-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "010"
down_revision: str | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        CREATE TABLE interview_question_details (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            narrative_id UUID REFERENCES interview_questions(id) ON DELETE SET NULL,
            source VARCHAR(20) NOT NULL,
            source_question_id VARCHAR(100),
            company VARCHAR(120) NOT NULL,
            career_track career_track NOT NULL,
            question_type VARCHAR(30) NOT NULL,
            language VARCHAR(30) DEFAULT '',
            title TEXT NOT NULL,
            full_description TEXT NOT NULL,
            difficulty VARCHAR(20) DEFAULT '',
            leetcode_number INTEGER DEFAULT 0,
            hints JSONB DEFAULT '[]'::jsonb,
            solutions JSONB DEFAULT '[]'::jsonb,
            followups JSONB DEFAULT '[]'::jsonb,
            related_topics JSONB DEFAULT '[]'::jsonb,
            embedding vector(1536),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    op.create_index("ix_qd_company", "interview_question_details", ["company"])
    op.create_index("ix_qd_type", "interview_question_details", ["question_type"])
    op.create_index("ix_qd_source", "interview_question_details", ["source"])
    op.create_index("ix_qd_difficulty", "interview_question_details", ["difficulty"])
    op.create_index(
        "ix_qd_company_type",
        "interview_question_details",
        ["company", "question_type"],
    )
    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_qd_embedding "
        "ON interview_question_details USING ivfflat (embedding vector_cosine_ops) WITH (lists = 50)"
    ))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_qd_embedding"))
    op.drop_index("ix_qd_company_type", table_name="interview_question_details")
    op.drop_index("ix_qd_difficulty", table_name="interview_question_details")
    op.drop_index("ix_qd_source", table_name="interview_question_details")
    op.drop_index("ix_qd_type", table_name="interview_question_details")
    op.drop_index("ix_qd_company", table_name="interview_question_details")
    op.drop_table("interview_question_details")
