"""Research route: external API cache, advisor watchlist, outreach drafts, citation checks

Revision: 060
Create Date: 2026-10-17

external_api_cache is a shared Postgres TTL cache for public scholarly APIs (OpenAlex,
Semantic Scholar, ORCID, Crossref, NSF, NIH), replacing people-finder's per-process SQLite
cache so it works across replicas. The watchlist stores identifiers plus the user's notes
only; outreach drafts have no send path; citation checks keep parsed references, never the
document, and expire after 30 days. RLS enabled with no policies.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "060"
down_revision: str | None = "059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    """
    CREATE TABLE IF NOT EXISTS external_api_cache (
        key VARCHAR(64) PRIMARY KEY,
        source VARCHAR(30) NOT NULL,
        url TEXT NOT NULL,
        status INTEGER NOT NULL,
        body JSONB NULL,
        fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_external_api_cache_expires_at ON external_api_cache (expires_at)",
    """
    CREATE TABLE IF NOT EXISTS advisor_watchlist (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        openalex_author_id VARCHAR(40) NOT NULL,
        orcid VARCHAR(40) NULL,
        s2_author_id VARCHAR(40) NULL,
        display_name VARCHAR(300) NOT NULL,
        institution_name VARCHAR(300) NULL,
        fit_note TEXT NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'saved' CHECK (status IN (
            'saved', 'emailed', 'replied', 'meeting', 'declined', 'not_taking'
        )),
        last_contacted_on DATE NULL,
        follow_up_due DATE NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (user_id, openalex_author_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_advisor_watchlist_user_id ON advisor_watchlist (user_id)",
    """
    CREATE TABLE IF NOT EXISTS outreach_drafts (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        watchlist_id UUID NOT NULL REFERENCES advisor_watchlist(id) ON DELETE CASCADE,
        subject VARCHAR(300) NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        personal_paragraph TEXT NOT NULL DEFAULT '',
        cited_works JSONB NOT NULL DEFAULT '[]'::jsonb,
        checks JSONB NOT NULL DEFAULT '{}'::jsonb,
        state VARCHAR(20) NOT NULL DEFAULT 'draft'
            CHECK (state IN ('draft', 'ready', 'marked_sent')),
        is_follow_up BOOLEAN NOT NULL DEFAULT false,
        marked_sent_at TIMESTAMPTZ NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_outreach_drafts_user_id ON outreach_drafts (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_outreach_drafts_watchlist_id ON outreach_drafts (watchlist_id)",
    """
    CREATE TABLE IF NOT EXISTS citation_checks (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        refs JSONB NOT NULL DEFAULT '[]'::jsonb,
        results JSONB NOT NULL DEFAULT '[]'::jsonb,
        summary JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_citation_checks_user_id ON citation_checks (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_citation_checks_expires_at ON citation_checks (expires_at)",
    "ALTER TABLE external_api_cache ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE advisor_watchlist ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE outreach_drafts ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE citation_checks ENABLE ROW LEVEL SECURITY",
)

DOWNGRADE = (
    "DROP TABLE IF EXISTS citation_checks",
    "DROP TABLE IF EXISTS outreach_drafts",
    "DROP TABLE IF EXISTS advisor_watchlist",
    "DROP TABLE IF EXISTS external_api_cache",
)


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(sa.text(stmt))
