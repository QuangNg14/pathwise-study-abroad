"""Create the private archive schema for the aced.io / tryexponent archive

Revision: 019
Create Date: 2026-10-05

Holds the aced.io sections the product does not consume: courses and their
lessons, coaching, blog, jobs, practice, and the complete guide set.

These tables are INTERNAL PRIVATE ARCHIVE and are not a product read path. In
particular they are not learning_lessons (the operator's own course product),
not company_prep_pages, not job_postings and not resources. Nothing under
app/ references them, and backend/tests/test_archive_separation.py fails the
build if that ever changes.

The schema is deliberate rather than decorative: a newly created schema is not
exposed through PostgREST, so the archive is unreachable from the public API
surface even by accident, and the only writer is the vault ingester over
psycopg2 as the owner role.

No SQLAlchemy model accompanies these tables. alembic/env.py sets
target_metadata = Base.metadata with no include_object filter, so a future
--autogenerate would treat them as extra and propose dropping them. The repo's
numbered migrations are hand-written, which is the expected workflow here.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "019"
down_revision: str | None = "018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "archive"

_TABLES = (
    "exponent_courses",
    "exponent_course_lessons",
    "exponent_pages",
)


def upgrade() -> None:
    op.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))

    op.create_table(
        "exponent_courses",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False, server_default="tryexponent"),
        sa.Column("course_slug", sa.String(200), nullable=False),
        # Plain String, not the product career_track enum, so the archive stays
        # decoupled from product enums. v6_content.py does the same.
        sa.Column("career_track", sa.String(40), nullable=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_thread_id", sa.String(50), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("course_slug", name="uq_exponent_courses_course_slug"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_exponent_courses_source_thread_id",
        "exponent_courses",
        ["source_thread_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "exponent_course_lessons",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "course_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.exponent_courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("lesson_slug", sa.String(200), nullable=False),
        # Named sort_order: "order" is a reserved word.
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_thread_id", sa.String(50), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "course_id", "lesson_slug", name="uq_exponent_course_lessons_course_lesson"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_exponent_course_lessons_course_id",
        "exponent_course_lessons",
        ["course_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_exponent_course_lessons_source_thread_id",
        "exponent_course_lessons",
        ["source_thread_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "exponent_pages",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False, server_default="tryexponent"),
        # coaching | blog | jobs | practice | guide
        sa.Column("section", sa.String(40), nullable=False),
        sa.Column("slug", sa.String(300), nullable=False),
        sa.Column("career_track", sa.String(40), nullable=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("meta", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_thread_id", sa.String(50), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("section", "slug", name="uq_exponent_pages_section_slug"),
        schema=SCHEMA,
    )
    op.create_index("ix_exponent_pages_section", "exponent_pages", ["section"], schema=SCHEMA)
    op.create_index(
        "ix_exponent_pages_source_thread_id",
        "exponent_pages",
        ["source_thread_id"],
        schema=SCHEMA,
    )

    for table in _TABLES:
        op.execute(
            sa.text(
                f"COMMENT ON TABLE {SCHEMA}.{table} IS "
                "'INTERNAL PRIVATE ARCHIVE - not a product read path'"
            )
        )


def downgrade() -> None:
    op.drop_table("exponent_pages", schema=SCHEMA)
    op.drop_table("exponent_course_lessons", schema=SCHEMA)
    op.drop_table("exponent_courses", schema=SCHEMA)
    op.execute(sa.text(f"DROP SCHEMA IF EXISTS {SCHEMA}"))
