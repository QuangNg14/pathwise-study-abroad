"""Merge the two heads forked at 010.

Revision: 016
Create Date: 2026-09-13

Two independent branches forked at 010:
  - 011..015: interview sessions, invite_code_bonus enum, sepay transactions,
    onboarding fields, archive fields on interview_questions
  - 7b66d1d8eecd: jobs table

This empty merge converges them into a single head. Migrations 011-014 were
already applied to the database out-of-band (their tables/columns/enums exist)
and 015's archive columns were applied directly, so this revision only records
the merge.
"""

from collections.abc import Sequence

revision: str = "016"
down_revision: tuple[str, ...] | None = ("015", "7b66d1d8eecd")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
