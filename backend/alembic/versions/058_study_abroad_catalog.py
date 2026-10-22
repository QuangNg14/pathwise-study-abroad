"""Study-abroad catalog: institutions, programs, scholarships, calendar events

Revision: 058
Create Date: 2026-10-17

Curated, staff-maintained rows. A row is public only once verified_at is set; the link-check
job only sets needs_review and content_hash, never publishes. RLS enabled with no policies.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "058"
down_revision: str | None = "057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CURATED = """
        verified_at TIMESTAMPTZ NULL,
        source_url VARCHAR(1000) NULL,
        needs_review BOOLEAN NOT NULL DEFAULT false,
        content_hash VARCHAR(64) NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
"""

UPGRADE = (
    f"""
    CREATE TABLE IF NOT EXISTS institutions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        name VARCHAR(300) NOT NULL,
        country VARCHAR(2) NOT NULL,
        city VARCHAR(120) NULL,
        scorecard_unitid INTEGER NULL UNIQUE,
        openalex_id VARCHAR(40) NULL,
        ror_id VARCHAR(40) NULL,
        website VARCHAR(500) NULL,
        intl_aid_policy VARCHAR(30) NOT NULL DEFAULT 'unknown' CHECK (intl_aid_policy IN (
            'need_blind_full_need', 'need_aware_full_need', 'merit_only', 'limited', 'unknown'
        )),
        {_CURATED}
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_institutions_name_country
        ON institutions (lower(name), country)
    """,
    f"""
    CREATE TABLE IF NOT EXISTS programs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        institution_id UUID NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
        level VARCHAR(10) NOT NULL CHECK (level IN ('bachelor', 'master', 'phd')),
        name VARCHAR(300) NOT NULL,
        field VARCHAR(120) NULL,
        track VARCHAR(20) NULL CHECK (track IN ('professional', 'thesis', 'research')),
        funding_typical VARCHAR(10) NULL CHECK (funding_typical IN ('full', 'partial', 'self')),
        gre_policy VARCHAR(20) NULL,
        english_req JSONB NOT NULL DEFAULT '{{}}'::jsonb,
        rounds JSONB NOT NULL DEFAULT '[]'::jsonb,
        app_fee_usd INTEGER NULL CHECK (app_fee_usd >= 0),
        url VARCHAR(1000) NULL,
        {_CURATED}
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_programs_institution_id ON programs (institution_id)",
    "CREATE INDEX IF NOT EXISTS ix_programs_level_field ON programs (level, field)",
    f"""
    CREATE TABLE IF NOT EXISTS scholarships (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        slug VARCHAR(120) NOT NULL UNIQUE,
        name VARCHAR(300) NOT NULL,
        provider VARCHAR(200) NULL,
        countries VARCHAR(2)[] NOT NULL DEFAULT '{{}}',
        levels VARCHAR(10)[] NOT NULL DEFAULT '{{}}',
        fields TEXT[] NOT NULL DEFAULT '{{}}',
        coverage VARCHAR(10) NULL CHECK (coverage IN ('full', 'tuition', 'stipend', 'partial')),
        amount_text VARCHAR(300) NULL,
        eligibility_vn TEXT NULL,
        deadline_rule VARCHAR(300) NULL,
        next_deadline DATE NULL,
        url VARCHAR(1000) NULL,
        language VARCHAR(5) NULL,
        {_CURATED}
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_scholarships_next_deadline ON scholarships (next_deadline)",
    f"""
    CREATE TABLE IF NOT EXISTS calendar_events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        kind VARCHAR(20) NOT NULL
            CHECK (kind IN ('program_round', 'scholarship', 'test', 'policy', 'webinar')),
        ref_id UUID NULL,
        title VARCHAR(300) NOT NULL,
        starts_on DATE NOT NULL,
        tz VARCHAR(40) NOT NULL DEFAULT 'UTC',
        {_CURATED}
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_calendar_events_starts_on ON calendar_events (starts_on)",
    "ALTER TABLE institutions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE programs ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE scholarships ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE calendar_events ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = (
    "DROP TABLE IF EXISTS calendar_events",
    "DROP TABLE IF EXISTS scholarships",
    "DROP TABLE IF EXISTS programs",
    "DROP TABLE IF EXISTS institutions",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
