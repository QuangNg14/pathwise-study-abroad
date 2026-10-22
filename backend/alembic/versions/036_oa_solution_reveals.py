"""Allow OA problem solutions in solution_reveals

Revision: 036
Create Date: 2026-10-14

OA worked solutions use the same reveal gate as interview questions, so source_table may now
be 'oa_problems'.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "036"
down_revision: str | None = "035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DROP_CHECK = (
    "ALTER TABLE solution_reveals DROP CONSTRAINT IF EXISTS solution_reveals_source_table_check"
)
ADD_CHECK = """
ALTER TABLE solution_reveals ADD CONSTRAINT solution_reveals_source_table_check CHECK (
    source_table IN ('interview_questions', 'interview_question_details', 'oa_problems')
)
"""
# Downgrade drops OA reveals first so the narrower constraint can be restored.
DELETE_OA_REVEALS = "DELETE FROM solution_reveals WHERE source_table = 'oa_problems'"
RESTORE_CHECK = """
ALTER TABLE solution_reveals ADD CONSTRAINT solution_reveals_source_table_check CHECK (
    source_table IN ('interview_questions', 'interview_question_details')
)
"""


def upgrade() -> None:
    op.execute(sa.text(DROP_CHECK))
    op.execute(sa.text(ADD_CHECK))


def downgrade() -> None:
    op.execute(sa.text(DELETE_OA_REVEALS))
    op.execute(sa.text(DROP_CHECK))
    op.execute(sa.text(RESTORE_CHECK))
