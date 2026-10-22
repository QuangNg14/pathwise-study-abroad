"""Stored exposure bucket per question-bank row, and indexes for the exposure-filtered lists

Revision: 045
Create Date: 2026-10-17

app.services.entitlements selected the exposed share by hashing every row id with md5 inside
each WHERE clause, so every list and count scanned and hashed the whole bank. Each bank now
stores the bucket in exposure_bucket (smallint 0..99), same formula and salt:

    ('x' || substr(md5('<table>:' || id::text || '<salt>'), 1, 7))::bit(28)::int % 100

so exactly the same rows stay exposed. A BEFORE INSERT OR UPDATE OF id trigger keeps it set for
every writer (API, crawlers, ingest scripts); existing rows are backfilled in small committed
batches after the trigger exists. The salt is entitlements.STORED_BUCKET_SALT; the API only reads
the column while EXPOSURE_SALT equals it.

Indexes: interview_question_details.narrative_id (the "narrative has an exposed structured
child" anti-joins), and per-company window indexes (company, created_at DESC, id) carrying
exposure_bucket so the per-company ranking can read the index alone. All are built
CONCURRENTLY; an invalid leftover from a failed build is dropped and rebuilt.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "045"
down_revision: str | None = "044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SALT = "hireready-v1"
TABLES = ("interview_questions", "interview_question_details", "oa_problems", "practice_problems")
BATCH = 500

FUNCTION = f"""
    CREATE OR REPLACE FUNCTION set_exposure_bucket() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $fn$
    BEGIN
        NEW.exposure_bucket := (('x' || substr(md5(TG_TABLE_NAME || ':' || NEW.id::text
            || '{SALT}'), 1, 7))::bit(28)::int % 100);
        RETURN NEW;
    END
    $fn$
"""

INDEXES = (
    ("ix_qd_narrative_id", "interview_question_details (narrative_id)"),
    (
        "ix_iq_company_window",
        "interview_questions (company, created_at DESC, id) INCLUDE (exposure_bucket) "
        "WHERE is_archived = false",
    ),
    (
        "ix_qd_company_window",
        "interview_question_details (company, created_at DESC, id) INCLUDE (exposure_bucket)",
    ),
)


def _bucket(table: str) -> str:
    return f"(('x' || substr(md5('{table}:' || id::text || '{SALT}'), 1, 7))::bit(28)::int % 100)"


def upgrade() -> None:
    op.execute(sa.text("SET LOCAL lock_timeout = '15s'"))
    op.execute(sa.text(FUNCTION))
    for table in TABLES:
        op.execute(
            sa.text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS exposure_bucket smallint")
        )
        op.execute(sa.text(f"DROP TRIGGER IF EXISTS trg_{table}_exposure_bucket ON {table}"))
        op.execute(
            sa.text(
                f"CREATE TRIGGER trg_{table}_exposure_bucket BEFORE INSERT OR UPDATE OF id "
                f"ON {table} FOR EACH ROW EXECUTE FUNCTION set_exposure_bucket()"
            )
        )
    with op.get_context().autocommit_block():
        bind = op.get_bind()
        for table in TABLES:
            fill = sa.text(
                f"UPDATE {table} SET exposure_bucket = {_bucket(table)} WHERE id IN "
                f"(SELECT id FROM {table} WHERE exposure_bucket IS NULL LIMIT {BATCH})"
            )
            while bind.execute(fill).rowcount:
                pass
        for name, target in INDEXES:
            invalid = bind.execute(
                sa.text(
                    "SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                    "WHERE c.relname = :name AND NOT i.indisvalid"
                ),
                {"name": name},
            ).first()
            if invalid:
                bind.execute(sa.text(f"DROP INDEX CONCURRENTLY IF EXISTS {name}"))
            bind.execute(sa.text(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {target}"))


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name, _ in INDEXES:
            op.execute(sa.text(f"DROP INDEX CONCURRENTLY IF EXISTS {name}"))
    for table in TABLES:
        op.execute(sa.text(f"DROP TRIGGER IF EXISTS trg_{table}_exposure_bucket ON {table}"))
        op.execute(sa.text(f"ALTER TABLE {table} DROP COLUMN IF EXISTS exposure_bucket"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS set_exposure_bucket()"))
