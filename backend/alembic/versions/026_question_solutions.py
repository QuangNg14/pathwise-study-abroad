"""Generated and expert-reviewed solutions for question-bank items

Revision: 026
Create Date: 2026-10-08

One row per (source_table, source_id). Rows start as ai_pending_review and move to
expert_approved or rejected through the /solutions review endpoints. source_id is a
UUID because every source table keys on UUID; company prep common questions use a
uuid5 derived from the page id and question text.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "026"
down_revision: str | None = "025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CREATE_QUESTION_SOLUTIONS = """
CREATE TABLE IF NOT EXISTS question_solutions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_table VARCHAR(40) NOT NULL,
    source_id UUID NOT NULL,
    approach TEXT NOT NULL,
    solution_md TEXT NOT NULL,
    complexity TEXT NULL,
    pitfalls TEXT NULL,
    follow_ups JSONB NOT NULL DEFAULT '[]'::jsonb,
    language VARCHAR(20) NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'ai_pending_review',
    generated_by VARCHAR(80) NULL,
    reviewed_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at TIMESTAMPTZ NULL,
    vault_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT question_solutions_source_key UNIQUE (source_table, source_id),
    CONSTRAINT question_solutions_status_check
        CHECK (status IN ('ai_pending_review', 'expert_approved', 'rejected'))
)
"""

CREATE_STATUS_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_question_solutions_status_created "
    "ON question_solutions (status, created_at)"
)

ENABLE_RLS = "ALTER TABLE question_solutions ENABLE ROW LEVEL SECURITY"

DROP_TABLE = "DROP TABLE IF EXISTS question_solutions"


def upgrade() -> None:
    op.execute(sa.text(CREATE_QUESTION_SOLUTIONS))
    op.execute(sa.text(CREATE_STATUS_INDEX))
    op.execute(sa.text(ENABLE_RLS))


def downgrade() -> None:
    op.execute(sa.text(DROP_TABLE))
