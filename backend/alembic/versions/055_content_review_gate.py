"""Content publication gate: review_status on user-facing content, staging schema for raw pulls

Revision: 055
Create Date: 2026-10-19

The product shows reviewed content only. Each user-facing content table carries review_status
(pending, approved, rejected) and every product read keeps approved rows
(app.services.publication). Rows already live are grandfathered as approved; new rows default
to pending, so anything a script ingests stays hidden until scripts/review_content.py approves
it. content_review_audit records each review decision.

Raw pulled data belongs in the staging schema: staging.<table> has the public table's columns
(without review_status) plus promotion bookkeeping. The app never reads it;
scripts/promote_staging.py copies staged rows into the public tables as pending.

Production already has the gate on six of these tables from an out-of-band change, so every
statement is idempotent. That change also created v_published_* views that no code reads; they
are dropped because SELECT * views go stale when a column is added and block column drops.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "055"
down_revision: str | None = "048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GATED_TABLES = (
    "interview_questions",
    "interview_question_details",
    "practice_problems",
    "oa_problems",
    "company_prep_pages",
    "resources",
    "pathwise_kb_entries",
    "learning_lessons",
)
REVIEW_STATUSES = ("pending", "approved", "rejected")
_STATUS_LIST = ", ".join(f"'{status}'" for status in REVIEW_STATUSES)

STAGING_SCHEMA = (
    "CREATE SCHEMA IF NOT EXISTS staging",
    "COMMENT ON SCHEMA staging IS "
    "'Raw pulled content awaiting review and promotion; never read by the app'",
)


def _staging(table: str) -> tuple[str, ...]:
    return (
        f"CREATE TABLE IF NOT EXISTS staging.{table} (LIKE public.{table} INCLUDING DEFAULTS)",
        f"ALTER TABLE staging.{table} ADD COLUMN IF NOT EXISTS staged_at TIMESTAMPTZ DEFAULT now()",
        f"ALTER TABLE staging.{table} "
        "ADD COLUMN IF NOT EXISTS promotion_status VARCHAR(20) DEFAULT 'staged'",
        f"ALTER TABLE staging.{table} ADD COLUMN IF NOT EXISTS promoted_public_id UUID",
        f"ALTER TABLE staging.{table} ADD COLUMN IF NOT EXISTS promoted_at TIMESTAMPTZ",
        f"ALTER TABLE staging.{table} ALTER COLUMN id SET DEFAULT gen_random_uuid()",
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conrelid = 'staging.{table}'::regclass AND contype = 'p'
            ) THEN
                ALTER TABLE staging.{table} ADD PRIMARY KEY (id);
            END IF;
        END
        $$
        """,
        f"ALTER TABLE staging.{table} ENABLE ROW LEVEL SECURITY",
    )


def _gate(table: str) -> tuple[str, ...]:
    return (
        f"DROP VIEW IF EXISTS v_published_{table}",
        # Rows already live are grandfathered as approved; only rows inserted later are pending.
        f"ALTER TABLE {table} "
        "ADD COLUMN IF NOT EXISTS review_status VARCHAR(20) NOT NULL DEFAULT 'approved'",
        f"ALTER TABLE {table} ALTER COLUMN review_status SET DEFAULT 'pending'",
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conrelid = 'public.{table}'::regclass
                  AND conname = 'ck_{table}_review_status'
            ) THEN
                ALTER TABLE {table} ADD CONSTRAINT ck_{table}_review_status
                    CHECK (review_status IN ({_STATUS_LIST}));
            END IF;
        END
        $$
        """,
        f"CREATE INDEX IF NOT EXISTS ix_{table}_review_status ON {table} (review_status)",
    )


AUDIT = (
    """
    CREATE TABLE IF NOT EXISTS content_review_audit (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        content_table VARCHAR(64) NOT NULL,
        content_id UUID NOT NULL,
        action VARCHAR(20) NOT NULL,
        previous_status VARCHAR(20),
        new_status VARCHAR(20) NOT NULL,
        reviewer VARCHAR(120) NOT NULL,
        note TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_content_review_audit_table_id "
    "ON content_review_audit (content_table, content_id)",
    "ALTER TABLE content_review_audit ENABLE ROW LEVEL SECURITY",
)

# Staging mirrors are created before public.<table> gains review_status, so they never carry it.
UPGRADE = (
    "SET LOCAL lock_timeout = '15s'",
    *STAGING_SCHEMA,
    *(stmt for table in GATED_TABLES for stmt in _staging(table)),
    *(stmt for table in GATED_TABLES for stmt in _gate(table)),
    *AUDIT,
)

# The staging schema stays: it may hold the only copy of pulled data (like 028's archive).
DOWNGRADE = (
    "DROP TABLE IF EXISTS content_review_audit",
    *(f"ALTER TABLE {table} DROP COLUMN IF EXISTS review_status" for table in GATED_TABLES),
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
