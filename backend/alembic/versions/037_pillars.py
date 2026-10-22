"""Career pillars: pillars, stage playbook entries and their links

Revision: 037
Create Date: 2026-10-15

pillars holds the seven career pillars (slug is the pillar_expert role scope). pillar_entries are
playbook entries per pillar and stage (break_in, get_interviews, ace_interviews, grow). Entries
move draft -> in_review -> verified (or rejected); in_review and verified entries are public,
verified ones carry the expert badge. min_level is an entitlements AccessLevel name gating the
body. seed_key identifies Pathwise-authored seed rows so reseeding is idempotent.
pillar_links attach an entry to a track, company or resource. RLS is enabled with no policies.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "037"
down_revision: str | None = "036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STAGES = "'break_in', 'get_interviews', 'ace_interviews', 'grow'"
STATUSES = "'draft', 'in_review', 'verified', 'rejected'"
LEVELS = "'free', 'contributor', 'insider', 'expert', 'legend', 'pro', 'max'"

CREATE_PILLARS = """
CREATE TABLE IF NOT EXISTS pillars (
    slug VARCHAR(40) PRIMARY KEY,
    name VARCHAR(80) NOT NULL,
    sort_order SMALLINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

CREATE_PILLAR_ENTRIES = f"""
CREATE TABLE IF NOT EXISTS pillar_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pillar_slug VARCHAR(40) NOT NULL REFERENCES pillars(slug) ON DELETE CASCADE,
    stage VARCHAR(20) NOT NULL,
    title VARCHAR(200) NOT NULL,
    summary VARCHAR(400) NOT NULL DEFAULT '',
    body_md TEXT NOT NULL DEFAULT '',
    min_level VARCHAR(20) NOT NULL DEFAULT 'free',
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    sort_order SMALLINT NOT NULL DEFAULT 0,
    author_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    verifier_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    verified_at TIMESTAMPTZ NULL,
    review_note TEXT NULL,
    seed_key VARCHAR(80) NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pillar_entries_stage_check CHECK (stage IN ({STAGES})),
    CONSTRAINT pillar_entries_status_check CHECK (status IN ({STATUSES})),
    CONSTRAINT pillar_entries_min_level_check CHECK (min_level IN ({LEVELS}))
)
"""

CREATE_PILLAR_LINKS = """
CREATE TABLE IF NOT EXISTS pillar_links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entry_id UUID NOT NULL REFERENCES pillar_entries(id) ON DELETE CASCADE,
    kind VARCHAR(20) NOT NULL,
    ref VARCHAR(300) NOT NULL,
    label VARCHAR(200) NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pillar_links_kind_check CHECK (kind IN ('track', 'company', 'resource')),
    CONSTRAINT pillar_links_entry_ref_key UNIQUE (entry_id, kind, ref)
)
"""

CREATE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_pillar_entries_pillar_stage "
    "ON pillar_entries (pillar_slug, stage, sort_order)",
    "CREATE INDEX IF NOT EXISTS ix_pillar_entries_status ON pillar_entries (status, updated_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_pillar_entries_seed_key ON pillar_entries (seed_key) "
    "WHERE seed_key IS NOT NULL",
)

PILLARS = (
    ("software-engineering", "Software Engineering", 1),
    ("data", "Data", 2),
    ("product-management", "Product Management", 3),
    ("graphic-design", "Graphic Design", 4),
    ("marketing", "Marketing", 5),
    ("consulting", "Consulting", 6),
    ("finance-ib", "Finance & IB", 7),
)

NEW_TABLES = ("pillars", "pillar_entries", "pillar_links")


def upgrade() -> None:
    for ddl in (CREATE_PILLARS, CREATE_PILLAR_ENTRIES, CREATE_PILLAR_LINKS):
        op.execute(sa.text(ddl))
    for stmt in CREATE_INDEXES:
        op.execute(sa.text(stmt))
    for table in NEW_TABLES:
        op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
    for slug, name, order in PILLARS:
        op.execute(
            sa.text(
                "INSERT INTO pillars (slug, name, sort_order) VALUES (:slug, :name, :order) "
                "ON CONFLICT (slug) DO NOTHING"
            ).bindparams(slug=slug, name=name, order=order)
        )


def downgrade() -> None:
    for table in reversed(NEW_TABLES):
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
