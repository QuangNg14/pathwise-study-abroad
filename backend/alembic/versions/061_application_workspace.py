"""Application workspace: shortlist, documents, versions, authorship log, private mentor
reviews, recommenders, financial-aid offers

Revision: 061
Create Date: 2026-10-17

Application documents are private: only the owner and the mentor of an active
review_assignment may read them, and they never enter the community /review queue.
review_comments are comments only, never rewritten text. aid_offer_lines let the comparator
compute net cost (undergrad/Master's) or net stipend (PhD). RLS enabled with no policies.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "061"
down_revision: str | None = "060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = """
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
"""

UPGRADE = (
    f"""
    CREATE TABLE IF NOT EXISTS shortlist_items (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind VARCHAR(20) NOT NULL CHECK (kind IN ('program', 'institution', 'scholarship')),
        ref_id UUID NOT NULL,
        tier VARCHAR(10) NULL CHECK (tier IN ('reach', 'target', 'likely')),
        status VARCHAR(20) NOT NULL DEFAULT 'considering' CHECK (status IN (
            'considering', 'applying', 'submitted', 'interview', 'admitted', 'waitlisted',
            'rejected', 'declined', 'enrolled'
        )),
        notes TEXT NULL,
        {_TS},
        UNIQUE (user_id, kind, ref_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_shortlist_items_user_id ON shortlist_items (user_id)",
    f"""
    CREATE TABLE IF NOT EXISTS application_documents (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind VARCHAR(30) NOT NULL CHECK (kind IN (
            'common_app_main', 'supplement', 'why_us', 'sop', 'personal_statement',
            'research_statement', 'diversity_statement', 'writing_sample', 'cv_ref'
        )),
        title VARCHAR(200) NOT NULL DEFAULT '',
        program_id UUID NULL REFERENCES programs(id) ON DELETE SET NULL,
        resume_id UUID NULL REFERENCES resumes(id) ON DELETE SET NULL,
        prompt_text TEXT NULL,
        word_limit INTEGER NULL CHECK (word_limit > 0),
        current_version_id UUID NULL,
        {_TS}
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_application_documents_user_id ON application_documents (user_id)",
    """
    CREATE TABLE IF NOT EXISTS document_versions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        document_id UUID NOT NULL REFERENCES application_documents(id) ON DELETE CASCADE,
        body TEXT NOT NULL DEFAULT '',
        word_count INTEGER NOT NULL DEFAULT 0,
        created_by VARCHAR(10) NOT NULL DEFAULT 'user' CHECK (created_by IN ('user', 'mentor')),
        coach_feedback JSONB NULL,
        coach_rubric_version VARCHAR(20) NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_document_versions_document_id ON document_versions (document_id)",
    """
    ALTER TABLE application_documents
        ADD CONSTRAINT fk_application_documents_current_version
        FOREIGN KEY (current_version_id) REFERENCES document_versions(id) ON DELETE SET NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS authorship_events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        document_id UUID NOT NULL REFERENCES application_documents(id) ON DELETE CASCADE,
        version_id UUID NULL REFERENCES document_versions(id) ON DELETE SET NULL,
        actor VARCHAR(30) NOT NULL CHECK (actor IN (
            'user_typed', 'user_pasted', 'ai_feedback_viewed', 'ai_suggestion_accepted',
            'mentor_comment'
        )),
        chars INTEGER NOT NULL DEFAULT 0,
        at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_authorship_events_document_id ON authorship_events (document_id)",
    f"""
    CREATE TABLE IF NOT EXISTS review_assignments (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        document_id UUID NOT NULL REFERENCES application_documents(id) ON DELETE CASCADE,
        mentor_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        student_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        round INTEGER NOT NULL DEFAULT 1 CHECK (round >= 1),
        status VARCHAR(12) NOT NULL DEFAULT 'assigned'
            CHECK (status IN ('assigned', 'in_review', 'returned', 'revoked')),
        due_at TIMESTAMPTZ NULL,
        revoked_at TIMESTAMPTZ NULL,
        {_TS},
        CHECK (mentor_user_id <> student_user_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_review_assignments_document_id ON review_assignments (document_id)",
    "CREATE INDEX IF NOT EXISTS ix_review_assignments_mentor ON review_assignments (mentor_user_id)",
    "CREATE INDEX IF NOT EXISTS ix_review_assignments_student ON review_assignments (student_user_id)",
    """
    CREATE TABLE IF NOT EXISTS review_comments (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        assignment_id UUID NOT NULL REFERENCES review_assignments(id) ON DELETE CASCADE,
        version_id UUID NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
        anchor JSONB NOT NULL DEFAULT '{}'::jsonb,
        body TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_review_comments_assignment_id ON review_comments (assignment_id)",
    f"""
    CREATE TABLE IF NOT EXISTS recommenders (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        display_name VARCHAR(200) NOT NULL,
        relationship VARCHAR(100) NULL,
        contact_email VARCHAR(320) NULL,
        program_ids UUID[] NOT NULL DEFAULT '{{}}',
        status VARCHAR(20) NOT NULL DEFAULT 'planned' CHECK (status IN (
            'planned', 'asked', 'agreed', 'declined', 'submitted'
        )),
        brief_md TEXT NULL,
        requested_on DATE NULL,
        due_on DATE NULL,
        confirmed_submitted_on DATE NULL,
        {_TS}
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_recommenders_user_id ON recommenders (user_id)",
    f"""
    CREATE TABLE IF NOT EXISTS aid_offers (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        program_id UUID NULL REFERENCES programs(id) ON DELETE SET NULL,
        label VARCHAR(200) NOT NULL,
        level VARCHAR(10) NOT NULL CHECK (level IN ('bachelor', 'master', 'phd')),
        currency VARCHAR(3) NOT NULL DEFAULT 'USD',
        duration_years INTEGER NOT NULL DEFAULT 1 CHECK (duration_years BETWEEN 1 AND 8),
        assistantship VARCHAR(12) NOT NULL DEFAULT 'none'
            CHECK (assistantship IN ('ta', 'ra', 'fellowship', 'none')),
        years_guaranteed INTEGER NULL CHECK (years_guaranteed BETWEEN 0 AND 8),
        renewal_conditions TEXT NULL,
        assumptions TEXT NULL,
        {_TS}
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aid_offers_user_id ON aid_offers (user_id)",
    """
    CREATE TABLE IF NOT EXISTS aid_offer_lines (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        offer_id UUID NOT NULL REFERENCES aid_offers(id) ON DELETE CASCADE,
        year_index INTEGER NOT NULL DEFAULT 0 CHECK (year_index BETWEEN 0 AND 7),
        kind VARCHAR(20) NOT NULL CHECK (kind IN (
            'tuition', 'fees', 'housing', 'insurance', 'travel', 'living', 'grant',
            'scholarship', 'stipend', 'tuition_waiver', 'loan', 'work'
        )),
        amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
        is_cost BOOLEAN NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aid_offer_lines_offer_id ON aid_offer_lines (offer_id)",
    "ALTER TABLE shortlist_items ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE application_documents ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE authorship_events ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE review_assignments ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE review_comments ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE recommenders ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE aid_offers ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE aid_offer_lines ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = (
    "DROP TABLE IF EXISTS aid_offer_lines",
    "DROP TABLE IF EXISTS aid_offers",
    "DROP TABLE IF EXISTS recommenders",
    "DROP TABLE IF EXISTS review_comments",
    "DROP TABLE IF EXISTS review_assignments",
    "DROP TABLE IF EXISTS authorship_events",
    "ALTER TABLE IF EXISTS application_documents "
    "DROP CONSTRAINT IF EXISTS fk_application_documents_current_version",
    "DROP TABLE IF EXISTS document_versions",
    "DROP TABLE IF EXISTS application_documents",
    "DROP TABLE IF EXISTS shortlist_items",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
