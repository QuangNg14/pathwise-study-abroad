"""Add archive.qa_pages for the four-source Q&A fact/expression split

Revision: 023
Create Date: 2026-10-07

The Q&A ingester (Pathwise-Vault/_scripts/qa_common.py) splits each source into
facts and expression:

  - question text -> public.practice_problems   (product read path)
  - answer prose  -> archive.qa_pages           (private, psycopg2-only)

archive.qa_pages holds both sides side by side for private reference, keyed by
``(source, source_thread_id)``. Like the exponent archive tables from migration
019, it is intentionally outside the ORM and never reached by a product router:
PostgREST does not expose a newly created schema, and the FastAPI app has no
model for it. The COMMENT makes the intent visible in a schema dump.

The ``archive`` schema itself was created by migration 019; the
``CREATE SCHEMA IF NOT EXISTS`` here is belt-and-braces so this revision also
stands on a database that predates 019.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "023"
down_revision: str | None = "022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DDL_QA_PAGES = """
CREATE TABLE IF NOT EXISTS archive.qa_pages (
    id                uuid PRIMARY KEY,
    source            varchar(40) NOT NULL,
    section           varchar(80),
    slug              varchar(300),
    title             varchar(300),
    question          text,
    answer            text,
    license           varchar(80),
    attribution       text,
    source_url        text,
    source_thread_id  varchar(50),
    created_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_qa_source_thread UNIQUE (source, source_thread_id)
)
"""


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS archive"))
    op.execute(sa.text(DDL_QA_PAGES))
    op.execute(
        sa.text(
            "COMMENT ON TABLE archive.qa_pages IS "
            "'INTERNAL PRIVATE ARCHIVE - not a product read path'"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS archive.qa_pages"))
