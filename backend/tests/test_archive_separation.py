"""
Separation guard for the private aced.io / tryexponent archive.

The archive (schema `archive`, migration 019) holds third-party expression that is
for private reference only: course and lesson prose, coaching, blog, jobs,
practice and the complete guide set. None of it may reach a product read path.

These tests are static and DB-free, matching the rest of tests/ (conftest.py
documents that a SQLite test DB is not viable and that tests must never touch the
production instance). They fail the build if the archive is ever wired into the
product, which is the whole point of the arrangement.

Run with:  cd backend && uv run pytest tests/test_archive_separation.py -q
"""

import re
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BACKEND_DIR / "app"
VERSIONS_DIR = BACKEND_DIR / "alembic" / "versions"
MIGRATION = VERSIONS_DIR / "019_archive_schema.py"

ARCHIVE_SCHEMA = "archive"
ARCHIVE_TABLES = ("exponent_courses", "exponent_course_lessons", "exponent_pages")

# Markers that would mean product code has reached into the archive.
FORBIDDEN = (*ARCHIVE_TABLES, f'schema="{ARCHIVE_SCHEMA}"', f"schema='{ARCHIVE_SCHEMA}'")


# ---------------------------------------------------------------------------
# The migration exists and is correctly chained
# ---------------------------------------------------------------------------


def test_migration_exists():
    assert MIGRATION.exists(), f"missing {MIGRATION}"


def test_migration_revision_chain():
    text = MIGRATION.read_text(encoding="utf-8")
    assert re.search(r'^revision: str = "019"$', text, re.MULTILINE)
    assert re.search(r'^down_revision: str \| None = "018"$', text, re.MULTILINE)


def test_migration_creates_schema_and_tables():
    text = MIGRATION.read_text(encoding="utf-8")
    assert "CREATE SCHEMA IF NOT EXISTS" in text
    for table in ARCHIVE_TABLES:
        assert f'"{table}"' in text, f"{table} not named in the migration"


def test_migration_downgrade_is_reversible():
    text = MIGRATION.read_text(encoding="utf-8")
    downgrade = text.split("def downgrade() -> None:", 1)
    assert len(downgrade) == 2, "no downgrade() in the migration"
    body = downgrade[1]
    for table in ARCHIVE_TABLES:
        assert f'op.drop_table("{table}"' in body, f"{table} not dropped in downgrade()"
    assert "DROP SCHEMA IF EXISTS" in body


def test_migration_tables_are_comment_marked():
    """Each table carries the private-archive comment, so `\\dt+` shows the intent."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "INTERNAL PRIVATE ARCHIVE" in text
    assert "COMMENT ON TABLE" in text


def test_migration_avoids_the_reserved_word_order():
    """The column is sort_order; a column literally named "order" would not compile."""
    text = MIGRATION.read_text(encoding="utf-8")
    assert "sort_order" in text
    assert 'sa.Column("order"' not in text


# ---------------------------------------------------------------------------
# No ORM model, so no product code can import one
# ---------------------------------------------------------------------------


def test_archive_tables_are_not_in_orm_metadata():
    """The archive has no SQLAlchemy model at all.

    This is the structural guarantee: with no mapped class, no product module can
    import the archive or query it through the ORM, and there is nothing for a
    router to hang off.
    """
    from app.database import Base

    mapped = set(Base.metadata.tables)
    for table in ARCHIVE_TABLES:
        assert table not in mapped, f"{table} is mapped in Base.metadata"
        assert f"{ARCHIVE_SCHEMA}.{table}" not in mapped, (
            f"{ARCHIVE_SCHEMA}.{table} is mapped in Base.metadata"
        )


# ---------------------------------------------------------------------------
# No product file references the archive
# ---------------------------------------------------------------------------


def _app_files() -> list[Path]:
    return [p for p in APP_DIR.rglob("*.py") if "__pycache__" not in p.parts]


def test_app_dir_is_not_empty():
    """Guard the guard: rglob must actually be finding product code."""
    assert len(_app_files()) > 20


@pytest.mark.parametrize("marker", FORBIDDEN)
def test_no_product_file_references_the_archive(marker: str):
    hits = [
        str(p.relative_to(BACKEND_DIR))
        for p in _app_files()
        if marker in p.read_text(encoding="utf-8", errors="replace")
    ]
    assert not hits, f"product code references {marker!r}: {hits}"
