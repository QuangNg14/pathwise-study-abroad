"""Mock interview platform: sessions and per-phase answers.

Adds:
  - interview_sessions: one row per started interview attempt
  - interview_phase_answers: one row per phase submission within a session

Revision ID: 011
Revises: 010
Create Date: 2026-06-04
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "011"
down_revision: Union[str, None] = "010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("CREATE TYPE interview_status AS ENUM ('in_progress', 'completed', 'abandoned')"))

    op.execute(sa.text("""
        CREATE TABLE interview_sessions (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            problem_id UUID NOT NULL REFERENCES practice_problems(id) ON DELETE CASCADE,
            track_slug VARCHAR(100) NOT NULL,
            status interview_status NOT NULL DEFAULT 'in_progress',
            current_phase_key VARCHAR(60),
            final_report JSONB,
            started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            completed_at TIMESTAMPTZ
        )
    """))
    op.create_index("ix_interview_sessions_user_id", "interview_sessions", ["user_id"])
    op.create_index("ix_interview_sessions_problem_id", "interview_sessions", ["problem_id"])
    op.create_index("ix_interview_sessions_status", "interview_sessions", ["status"])

    op.execute(sa.text("""
        CREATE TABLE interview_phase_answers (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            session_id UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            phase_key VARCHAR(60) NOT NULL,
            user_answer TEXT NOT NULL DEFAULT '',
            ai_feedback JSONB,
            score INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(session_id, phase_key)
        )
    """))
    op.create_index("ix_interview_phase_answers_session_id", "interview_phase_answers", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_interview_phase_answers_session_id")
    op.drop_table("interview_phase_answers")
    op.drop_index("ix_interview_sessions_status")
    op.drop_index("ix_interview_sessions_problem_id")
    op.drop_index("ix_interview_sessions_user_id")
    op.drop_table("interview_sessions")
    op.execute(sa.text("DROP TYPE IF EXISTS interview_status"))
