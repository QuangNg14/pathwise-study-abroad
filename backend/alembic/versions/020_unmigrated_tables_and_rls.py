"""Codify the ad hoc ORM tables and enable row level security everywhere

Revision: 020
Create Date: 2026-10-05

Ten ORM tables were created by scripts rather than by Alembic, so a fresh
database built with `alembic upgrade head` lacked them:

- newsletter_subscribers, newsletter_issues (scripts/apply_v9_newsletter_schema.py)
- resume_profiles (scripts/ingest_resume_profiles.py)
- job_applications, outreach_messages, project_ideas (scripts/apply_v5_schema.py,
  plus the apply_v7_schema.py columns on project_ideas)
- oa_problems, resources, job_postings, company_prep_pages (scripts/apply_v6_schema.py,
  plus the apply_v8_job_crawl_schema.py columns on job_postings)

users.is_admin and users.has_contributed (scripts/apply_admin_schema.py and
scripts/apply_contributions_schema.py) are model columns with the same gap.

The DDL mirrors the live production schema and is idempotent, so this revision
is a no-op for those objects in production and builds them on an empty database.

Row level security is then enabled on every table in the public and archive
schemas. The backend connects as postgres, which has BYPASSRLS, so it is
unaffected; Supabase anon and authenticated roles only reach rows through an
explicit policy, which closes the Data API exposure for tables without one.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "020"
down_revision: str | None = "019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES: tuple[str, ...] = (
    "newsletter_subscribers",
    "newsletter_issues",
    "resume_profiles",
    "job_applications",
    "outreach_messages",
    "project_ideas",
    "oa_problems",
    "resources",
    "job_postings",
    "company_prep_pages",
)

USER_COLUMNS: tuple[str, ...] = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS has_contributed BOOLEAN NOT NULL DEFAULT false",
)

NEWSLETTER: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS newsletter_subscribers (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        email VARCHAR(320) NOT NULL,
        user_id UUID REFERENCES users(id) ON DELETE SET NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'pending',
        career_track VARCHAR(30),
        source VARCHAR(60),
        confirm_token VARCHAR(64),
        confirm_sent_at TIMESTAMPTZ,
        confirm_expires_at TIMESTAMPTZ,
        unsubscribe_token VARCHAR(64) NOT NULL,
        confirmed_at TIMESTAMPTZ,
        unsubscribed_at TIMESTAMPTZ,
        last_sent_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT ck_newsletter_subscribers_status
            CHECK (status IN ('pending', 'confirmed', 'unsubscribed'))
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_newsletter_subscribers_email "
    "ON newsletter_subscribers (email)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_newsletter_subscribers_unsub_token "
    "ON newsletter_subscribers (unsubscribe_token)",
    "CREATE INDEX IF NOT EXISTS ix_newsletter_subscribers_mailable "
    "ON newsletter_subscribers (status) WHERE status = 'confirmed'",
    "CREATE INDEX IF NOT EXISTS ix_newsletter_subscribers_user ON newsletter_subscribers (user_id)",
    """
    CREATE TABLE IF NOT EXISTS newsletter_issues (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        issue_key VARCHAR(20) NOT NULL UNIQUE,
        subject TEXT NOT NULL,
        html_body TEXT NOT NULL DEFAULT '',
        text_body TEXT NOT NULL DEFAULT '',
        job_count INTEGER NOT NULL DEFAULT 0,
        recipient_count INTEGER NOT NULL DEFAULT 0,
        sent_count INTEGER NOT NULL DEFAULT 0,
        failed_count INTEGER NOT NULL DEFAULT 0,
        status VARCHAR(20) NOT NULL DEFAULT 'draft',
        error TEXT,
        sent_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT ck_newsletter_issues_status
            CHECK (status IN ('draft', 'sending', 'sent', 'failed'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_newsletter_issues_status "
    "ON newsletter_issues (status, created_at DESC)",
)

RESUME_PROFILES: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS resume_profiles (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        output_file VARCHAR(300) NOT NULL UNIQUE,
        source_resume_id VARCHAR(120),
        candidate_name VARCHAR(160) NOT NULL,
        role VARCHAR(80) NOT NULL,
        role_display VARCHAR(120) NOT NULL,
        level VARCHAR(40) NOT NULL,
        career_track VARCHAR(40) NOT NULL DEFAULT 'swe_data',
        university VARCHAR(200),
        verified BOOLEAN NOT NULL DEFAULT false,
        like_count INTEGER NOT NULL DEFAULT 0,
        view_count INTEGER NOT NULL DEFAULT 0,
        companies JSONB NOT NULL DEFAULT '[]'::jsonb,
        interview_companies JSONB NOT NULL DEFAULT '[]'::jsonb,
        skills JSONB NOT NULL DEFAULT '[]'::jsonb,
        resume_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        is_active BOOLEAN NOT NULL DEFAULT true,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_resume_profiles_role ON resume_profiles (role)",
    "CREATE INDEX IF NOT EXISTS ix_resume_profiles_level ON resume_profiles (level)",
    "CREATE INDEX IF NOT EXISTS ix_resume_profiles_track ON resume_profiles (career_track)",
    "CREATE INDEX IF NOT EXISTS ix_resume_profiles_university ON resume_profiles (university)",
    "CREATE INDEX IF NOT EXISTS ix_resume_profiles_verified ON resume_profiles (verified)",
)

JOB_SEARCH: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS job_applications (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        company VARCHAR(200) NOT NULL,
        role VARCHAR(200) NOT NULL,
        location VARCHAR(200),
        jd_url TEXT,
        jd_text TEXT,
        status VARCHAR(40) NOT NULL DEFAULT 'wishlist',
        priority VARCHAR(20) NOT NULL DEFAULT 'normal',
        applied_at TIMESTAMPTZ,
        next_action TEXT,
        next_action_at TIMESTAMPTZ,
        contact_name VARCHAR(200),
        contact_email VARCHAR(200),
        contact_linkedin TEXT,
        notes TEXT,
        resume_snapshot_id UUID,
        salary_offered NUMERIC,
        rejected_at TIMESTAMPTZ,
        offer_received_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_job_applications_user_id ON job_applications (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_job_applications_status ON job_applications (status)",
    "CREATE INDEX IF NOT EXISTS ix_job_applications_company ON job_applications (company)",
    # Production renamed this table to _legacy_outreach_messages, and that table still
    # owns the outreach_messages_pkey and ix_outreach_messages_* names, so an
    # unguarded create would collide there. Only build it on a database with neither.
    """
    DO $$
    BEGIN
        IF to_regclass('public.outreach_messages') IS NULL
           AND to_regclass('public._legacy_outreach_messages') IS NULL THEN
            CREATE TABLE IF NOT EXISTS outreach_messages (
                id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                application_id UUID REFERENCES job_applications(id) ON DELETE SET NULL,
                message_type VARCHAR(40) NOT NULL,
                target_name VARCHAR(200),
                target_role VARCHAR(200),
                target_company VARCHAR(200),
                target_contact TEXT,
                subject VARCHAR(300),
                body TEXT NOT NULL,
                sent_at TIMESTAMPTZ,
                got_reply BOOLEAN NOT NULL DEFAULT false,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            CREATE INDEX IF NOT EXISTS ix_outreach_messages_user_id
                ON outreach_messages (user_id);
            CREATE INDEX IF NOT EXISTS ix_outreach_messages_application_id
                ON outreach_messages (application_id);
        END IF;
    END
    $$
    """,
    """
    CREATE TABLE IF NOT EXISTS project_ideas (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        slug VARCHAR(120) NOT NULL UNIQUE,
        title VARCHAR(300) NOT NULL,
        tagline VARCHAR(500) NOT NULL DEFAULT '',
        category VARCHAR(80),
        difficulty VARCHAR(20) NOT NULL DEFAULT 'medium',
        estimated_weeks INTEGER,
        tech_stack JSONB NOT NULL DEFAULT '[]'::jsonb,
        skills_demonstrated JSONB NOT NULL DEFAULT '[]'::jsonb,
        target_roles JSONB NOT NULL DEFAULT '[]'::jsonb,
        why_impressive TEXT,
        what_youll_build TEXT,
        implementation_outline TEXT,
        resume_bullets JSONB NOT NULL DEFAULT '[]'::jsonb,
        source_url TEXT,
        source_vault_path TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        github_url TEXT,
        demo_url TEXT,
        video_url TEXT,
        article_url TEXT,
        reference_examples JSONB NOT NULL DEFAULT '[]'::jsonb
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_project_ideas_category ON project_ideas (category)",
    "CREATE INDEX IF NOT EXISTS ix_project_ideas_difficulty ON project_ideas (difficulty)",
)

CONTENT: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS oa_problems (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        slug VARCHAR(140) NOT NULL UNIQUE,
        company VARCHAR(120) NOT NULL,
        title VARCHAR(300) NOT NULL,
        career_track VARCHAR(40) NOT NULL DEFAULT 'swe_data',
        role_level VARCHAR(40),
        platform VARCHAR(80),
        year_range VARCHAR(40),
        time_limit_minutes INTEGER,
        num_problems INTEGER,
        difficulty VARCHAR(20),
        format VARCHAR(60),
        body TEXT NOT NULL DEFAULT '',
        topics JSONB NOT NULL DEFAULT '[]'::jsonb,
        tips TEXT,
        source_vault_path TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_oa_problems_company ON oa_problems (company)",
    "CREATE INDEX IF NOT EXISTS ix_oa_problems_career_track ON oa_problems (career_track)",
    "CREATE INDEX IF NOT EXISTS ix_oa_problems_difficulty ON oa_problems (difficulty)",
    """
    CREATE TABLE IF NOT EXISTS resources (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        slug VARCHAR(160) NOT NULL UNIQUE,
        resource_type VARCHAR(60) NOT NULL,
        title VARCHAR(300) NOT NULL,
        organization VARCHAR(200),
        description TEXT NOT NULL DEFAULT '',
        career_tracks JSONB NOT NULL DEFAULT '[]'::jsonb,
        eligibility TEXT,
        deadline_month INTEGER,
        season VARCHAR(40),
        target_audience VARCHAR(120),
        url TEXT,
        location VARCHAR(120),
        is_remote BOOLEAN DEFAULT false,
        h1b_count_2024 INTEGER,
        h1b_approval_rate NUMERIC(5, 4),
        is_cap_exempt BOOLEAN DEFAULT false,
        sponsors_h1b BOOLEAN DEFAULT false,
        tags JSONB NOT NULL DEFAULT '[]'::jsonb,
        source_vault_path TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        structured JSONB
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_resources_type ON resources (resource_type)",
    "CREATE INDEX IF NOT EXISTS ix_resources_sponsors_h1b ON resources (sponsors_h1b)",
    "CREATE INDEX IF NOT EXISTS ix_resources_organization ON resources (organization)",
    """
    CREATE TABLE IF NOT EXISTS job_postings (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        external_id VARCHAR(200) UNIQUE,
        company VARCHAR(200) NOT NULL,
        role VARCHAR(300) NOT NULL,
        location VARCHAR(200),
        is_remote BOOLEAN NOT NULL DEFAULT false,
        sponsors_h1b BOOLEAN NOT NULL DEFAULT false,
        is_cap_exempt BOOLEAN NOT NULL DEFAULT false,
        career_track VARCHAR(40) NOT NULL DEFAULT 'swe_data',
        level VARCHAR(40),
        season VARCHAR(40),
        salary_min INTEGER,
        salary_max INTEGER,
        apply_url TEXT NOT NULL,
        posted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        deadline_at TIMESTAMPTZ,
        description_snippet TEXT,
        tags JSONB NOT NULL DEFAULT '[]'::jsonb,
        source VARCHAR(80),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        last_seen_at TIMESTAMPTZ,
        is_active BOOLEAN NOT NULL DEFAULT true,
        apply_url_hash VARCHAR(40)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_job_postings_company ON job_postings (company)",
    "CREATE INDEX IF NOT EXISTS ix_job_postings_track ON job_postings (career_track)",
    "CREATE INDEX IF NOT EXISTS ix_job_postings_sponsors ON job_postings (sponsors_h1b)",
    "CREATE INDEX IF NOT EXISTS ix_job_postings_posted_at ON job_postings (posted_at)",
    "CREATE INDEX IF NOT EXISTS ix_job_postings_last_seen ON job_postings (last_seen_at)",
    "CREATE INDEX IF NOT EXISTS ix_job_postings_active_posted "
    "ON job_postings (is_active, posted_at DESC)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_job_postings_apply_url_hash "
    "ON job_postings (apply_url_hash) WHERE apply_url_hash IS NOT NULL",
    """
    CREATE TABLE IF NOT EXISTS company_prep_pages (
        id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
        company VARCHAR(200) NOT NULL UNIQUE,
        career_track VARCHAR(40) NOT NULL DEFAULT 'swe_data',
        interview_rounds JSONB NOT NULL DEFAULT '[]'::jsonb,
        what_they_value TEXT,
        common_questions JSONB NOT NULL DEFAULT '[]'::jsonb,
        recent_offers JSONB NOT NULL DEFAULT '[]'::jsonb,
        salary_band JSONB,
        prep_tips TEXT,
        body TEXT NOT NULL DEFAULT '',
        source_vault_path TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_company_prep_pages_company ON company_prep_pages (company)",
)

# alembic_version is included: production already has RLS on it, and the
# migration role bypasses RLS, so Alembic itself is unaffected.
ENABLE_RLS = """
    DO $$
    DECLARE
        t record;
    BEGIN
        FOR t IN
            SELECT schemaname, tablename
            FROM pg_tables
            WHERE schemaname IN ('public', 'archive')
        LOOP
            EXECUTE format(
                'ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY', t.schemaname, t.tablename
            );
        END LOOP;
    END
    $$
"""


def upgrade() -> None:
    op.execute(sa.text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
    for statement in (*USER_COLUMNS, *NEWSLETTER, *RESUME_PROFILES, *JOB_SEARCH, *CONTENT):
        op.execute(sa.text(statement))
    op.execute(sa.text(ENABLE_RLS))


def downgrade() -> None:
    # Intentionally a no-op: these tables hold production data and predate this revision.
    pass
