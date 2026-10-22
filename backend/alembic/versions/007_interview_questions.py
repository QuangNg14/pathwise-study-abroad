"""Interview questions table for crawled 1p3a data

Revision ID: 007
Revises: 006
Create Date: 2026-05-25

Adds:
  - interview_questions table with pgvector embeddings
  - New kb_entry_type values: interview_question, company_insight, oa_question
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Extend KB entry types
    op.execute(sa.text(
        "ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'interview_question'"
    ))
    op.execute(sa.text(
        "ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'company_insight'"
    ))
    op.execute(sa.text(
        "ALTER TYPE kb_entry_type ADD VALUE IF NOT EXISTS 'oa_question'"
    ))

    # Create interview_questions table
    # Use raw SQL to avoid SQLAlchemy's enum auto-creation issue
    op.execute(sa.text("""
        CREATE TABLE interview_questions (
            id UUID PRIMARY KEY,
            career_track career_track NOT NULL,
            company VARCHAR(120) NOT NULL,
            role_category VARCHAR(200),
            year_range VARCHAR(50),
            degree_level VARCHAR(100),
            interview_stage VARCHAR(100),
            sentiment VARCHAR(50),
            outcome VARCHAR(50),
            body_text TEXT NOT NULL,
            source_thread_id VARCHAR(50),
            source_url TEXT,
            embedding vector(1536),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    op.create_index("ix_interview_questions_company", "interview_questions", ["company"])
    op.create_index("ix_interview_questions_track", "interview_questions", ["career_track"])
    # IVFFlat index for pgvector similarity search
    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_interview_questions_embedding "
        "ON interview_questions USING ivfflat (embedding vector_cosine_ops) WITH (lists = 50)"
    ))


def downgrade() -> None:
    op.drop_index("ix_interview_questions_embedding")
    op.drop_index("ix_interview_questions_track")
    op.drop_index("ix_interview_questions_company")
    op.drop_table("interview_questions")
    # Enum values cannot be removed in PostgreSQL
