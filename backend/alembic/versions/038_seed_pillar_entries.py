"""Seed Pathwise-authored pillar playbook entries

Revision: 038
Create Date: 2026-10-15

Inserts the original starter entries in alembic/seed/pillar_entries.json (one per pillar and
stage) as in_review, so the hub labels them unverified until a pillar expert verifies them.
Rows are keyed by seed_key and inserted with ON CONFLICT DO NOTHING, so re-running never
overwrites expert edits. Downgrade removes only seed rows that were never verified.
"""

import json
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa

from alembic import op

revision: str = "038"
down_revision: str | None = "037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEED_FILE = Path(__file__).resolve().parent.parent / "seed" / "pillar_entries.json"

INSERT_ENTRY = """
INSERT INTO pillar_entries (pillar_slug, stage, title, summary, body_md, min_level, status,
                            sort_order, seed_key)
SELECT :pillar_slug, :stage, :title, :summary, :body_md, :min_level, 'in_review', :sort_order,
       :seed_key
WHERE EXISTS (SELECT 1 FROM pillars WHERE slug = :pillar_slug)
ON CONFLICT (seed_key) WHERE seed_key IS NOT NULL DO NOTHING
RETURNING id
"""

INSERT_LINK = """
INSERT INTO pillar_links (entry_id, kind, ref, label)
VALUES (:entry_id, :kind, :ref, :label)
ON CONFLICT (entry_id, kind, ref) DO NOTHING
"""

DELETE_SEEDS = (
    "DELETE FROM pillar_entries WHERE seed_key IS NOT NULL AND status <> 'verified'"
)


def load_seed() -> list[dict]:
    return json.loads(SEED_FILE.read_text(encoding="utf-8"))


def upgrade() -> None:
    bind = op.get_bind()
    for order, entry in enumerate(load_seed()):
        params = {
            key: entry[key]
            for key in ("pillar_slug", "stage", "title", "summary", "body_md", "min_level", "seed_key")
        }
        entry_id = bind.execute(sa.text(INSERT_ENTRY), {**params, "sort_order": order}).scalar()
        if entry_id is None:
            continue
        for link in entry.get("links", []):
            bind.execute(sa.text(INSERT_LINK), {"entry_id": entry_id, **link})


def downgrade() -> None:
    op.execute(sa.text(DELETE_SEEDS))
