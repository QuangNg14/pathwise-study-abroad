"""Allow practice problem solutions in solution_reveals

Revision: 043
Create Date: 2026-10-16

Practice problem solutions use the same reveal gate as interview questions and OA problems, so
source_table may now be 'practice_problems'.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "043"
down_revision: str | None = "042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DROP_CHECK = (
    "ALTER TABLE solution_reveals DROP CONSTRAINT IF EXISTS solution_reveals_source_table_check"
)
ADD_CHECK = """
ALTER TABLE solution_reveals ADD CONSTRAINT solution_reveals_source_table_check CHECK (
    source_table IN (
        'interview_questions', 'interview_question_details', 'oa_problems', 'practice_problems'
    )
)
"""
# Downgrade drops practice reveals first so the narrower constraint can be restored.
DELETE_PRACTICE_REVEALS = "DELETE FROM solution_reveals WHERE source_table = 'practice_problems'"
RESTORE_CHECK = """
ALTER TABLE solution_reveals ADD CONSTRAINT solution_reveals_source_table_check CHECK (
    source_table IN ('interview_questions', 'interview_question_details', 'oa_problems')
)
"""


def upgrade() -> None:
    op.execute(sa.text(DROP_CHECK))
    op.execute(sa.text(ADD_CHECK))


def downgrade() -> None:
    op.execute(sa.text(DELETE_PRACTICE_REVEALS))
    op.execute(sa.text(DROP_CHECK))
    op.execute(sa.text(RESTORE_CHECK))
