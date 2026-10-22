"""Study-abroad journey: goal profiles, per-pillar waitlist, guardian links, course entitlements

Revision: 056
Create Date: 2026-10-17

journey_profiles holds one row per user (goal, stage, birth year first so minors can be gated;
goal is NULL on a minor's row, which keeps only birth_year and is_minor).
journey_waitlist is the anonymous adults-only waitlist per pillar. guardian_links records a
verified guardian-student link with both consents. entitlements grants a course track, cohort
or review pack without a Pro tier. All user rows cascade on account deletion; RLS is enabled
with no policies, so the Supabase Data API gets nothing while the backend (owner) is unaffected.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "056"
down_revision: str | None = "055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS journey_profiles (
        user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        goal VARCHAR(20) NULL
            CHECK (goal IN ('job', 'undergrad', 'master', 'phd', 'ai_skills')),
        stage VARCHAR(40) NULL,
        birth_year INTEGER NULL CHECK (birth_year BETWEEN 1900 AND 2100),
        is_minor BOOLEAN NOT NULL DEFAULT false,
        target_countries VARCHAR(2)[] NOT NULL DEFAULT '{}',
        intake_term VARCHAR(20) NULL,
        fields TEXT[] NOT NULL DEFAULT '{}',
        budget_band VARCHAR(20) NULL,
        completed_steps TEXT[] NOT NULL DEFAULT '{}',
        calendar_token_hash VARCHAR(64) NULL UNIQUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS journey_waitlist (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        email VARCHAR(320) NOT NULL,
        pillar VARCHAR(20) NOT NULL CHECK (pillar IN ('undergrad', 'master', 'phd', 'ai_work')),
        role VARCHAR(10) NOT NULL CHECK (role IN ('student', 'parent')),
        is_adult_confirmed BOOLEAN NOT NULL CHECK (is_adult_confirmed),
        consent_version VARCHAR(20) NOT NULL,
        locale VARCHAR(5) NULL,
        source VARCHAR(100) NULL,
        user_id UUID NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_journey_waitlist_email_pillar
        ON journey_waitlist (lower(email), pillar)
    """,
    """
    CREATE TABLE IF NOT EXISTS guardian_links (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        guardian_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        student_user_id UUID NULL REFERENCES users(id) ON DELETE CASCADE,
        invite_code_hash VARCHAR(64) NULL UNIQUE,
        invite_expires_at TIMESTAMPTZ NULL,
        permissions JSONB NOT NULL DEFAULT '{}'::jsonb,
        guardian_consent_id UUID NULL REFERENCES user_consents(id) ON DELETE SET NULL,
        student_consent_id UUID NULL REFERENCES user_consents(id) ON DELETE SET NULL,
        verified_method VARCHAR(20) NULL,
        verified_at TIMESTAMPTZ NULL,
        status VARCHAR(12) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'active', 'withdrawn', 'expired')),
        withdrawn_at TIMESTAMPTZ NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK (student_user_id IS NULL OR student_user_id <> guardian_user_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_guardian_links_guardian ON guardian_links (guardian_user_id)",
    "CREATE INDEX IF NOT EXISTS ix_guardian_links_student ON guardian_links (student_user_id)",
    """
    CREATE TABLE IF NOT EXISTS entitlements (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        sku VARCHAR(60) NOT NULL,
        scope VARCHAR(100) NOT NULL,
        included_credits INTEGER NOT NULL DEFAULT 0 CHECK (included_credits >= 0),
        starts_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at TIMESTAMPTZ NULL,
        payment_ref VARCHAR(120) NULL,
        granted_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
        revoked_at TIMESTAMPTZ NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_entitlements_user_id ON entitlements (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_entitlements_user_scope ON entitlements (user_id, scope)",
    "ALTER TABLE journey_profiles ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE journey_waitlist ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE guardian_links ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE entitlements ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE user_consents DROP CONSTRAINT IF EXISTS user_consents_purpose_check",
    """
    ALTER TABLE user_consents ADD CONSTRAINT user_consents_purpose_check CHECK (purpose IN (
        'ai_processing', 'marketing_email', 'cross_border_transfer', 'terms', 'talent_pool',
        'journey_profile', 'ai_document_feedback', 'guardian_link', 'research_tools'
    ))
    """,
)

DOWNGRADE = (
    "DELETE FROM user_consents WHERE purpose IN "
    "('journey_profile', 'ai_document_feedback', 'guardian_link', 'research_tools')",
    "ALTER TABLE user_consents DROP CONSTRAINT IF EXISTS user_consents_purpose_check",
    """
    ALTER TABLE user_consents ADD CONSTRAINT user_consents_purpose_check CHECK (
        purpose IN ('ai_processing', 'marketing_email', 'cross_border_transfer', 'terms',
            'talent_pool')
    )
    """,
    "DROP TABLE IF EXISTS entitlements",
    "DROP TABLE IF EXISTS guardian_links",
    "DROP TABLE IF EXISTS journey_waitlist",
    "DROP TABLE IF EXISTS journey_profiles",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
