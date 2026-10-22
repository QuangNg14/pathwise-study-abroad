"""Add solution_reveals for per-user question solution reveals

Revision: 033
Create Date: 2026-10-14

One row per (user, question) the user has revealed the solution for. Reveals are permanent.
method records how it was paid for: the free daily quota, points, or a paid subscription;
the free quota counts today's 'free' rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "033"
down_revision: str | None = "032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CREATE_SOLUTION_REVEALS = """
CREATE TABLE IF NOT EXISTS solution_reveals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source_table VARCHAR(40) NOT NULL,
    source_id VARCHAR(120) NOT NULL,
    method VARCHAR(16) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT solution_reveals_item_key UNIQUE (user_id, source_table, source_id),
    CONSTRAINT solution_reveals_source_table_check CHECK (
        source_table IN ('interview_questions', 'interview_question_details')
    ),
    CONSTRAINT solution_reveals_method_check CHECK (
        method IN ('free', 'points', 'subscription')
    )
)
"""

CREATE_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_solution_reveals_user_method_created "
    "ON solution_reveals (user_id, method, created_at)"
)
ENABLE_RLS = "ALTER TABLE solution_reveals ENABLE ROW LEVEL SECURITY"
DROP_TABLE = "DROP TABLE IF EXISTS solution_reveals"


def upgrade() -> None:
    op.execute(sa.text(CREATE_SOLUTION_REVEALS))
    op.execute(sa.text(CREATE_INDEX))
    op.execute(sa.text(ENABLE_RLS))


def downgrade() -> None:
    op.execute(sa.text(DROP_TABLE))
