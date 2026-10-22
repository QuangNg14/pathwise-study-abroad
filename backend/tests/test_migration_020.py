"""Static checks for migration 020 and for ORM-to-migration coverage.

DB-free, like the rest of tests/: the migration module is imported and its SQL
text inspected, and every ORM table is required to be created by some file in
alembic/versions so a model added without a migration fails the build.

Run with:  cd backend && uv run pytest tests/test_migration_020.py -q
"""

import importlib
import importlib.util
import pkgutil
import re
from pathlib import Path
from types import ModuleType

import app.models
from app.database import Base

BACKEND_DIR = Path(__file__).resolve().parent.parent
VERSIONS_DIR = BACKEND_DIR / "alembic" / "versions"
MIGRATION = VERSIONS_DIR / "020_unmigrated_tables_and_rls.py"

UNMIGRATED_TABLES = (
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


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_020", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migration_source() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(VERSIONS_DIR.glob("*.py")))


def _creates_table(source: str, table: str) -> bool:
    name = re.escape(table)
    patterns = (
        rf"create_table\(\s*['\"]{name}['\"]",
        rf"CREATE TABLE (?:IF NOT EXISTS )?{name}\b",
    )
    return any(re.search(p, source) for p in patterns)


def test_revision_chain():
    module = _load_migration()
    assert module.revision == "020"
    assert module.down_revision == "019"


def test_every_unmigrated_table_is_created_idempotently():
    source = MIGRATION.read_text(encoding="utf-8")
    module = _load_migration()
    assert set(module.TABLES) == set(UNMIGRATED_TABLES)
    for table in UNMIGRATED_TABLES:
        assert re.search(rf"CREATE TABLE IF NOT EXISTS {table}\b", source), table


def test_rls_covers_public_and_archive():
    module = _load_migration()
    rls = module.ENABLE_RLS
    assert "ENABLE ROW LEVEL SECURITY" in rls
    assert "FROM pg_tables" in rls
    assert "schemaname IN ('public', 'archive')" in rls


def test_every_orm_table_has_a_migration():
    for mod in pkgutil.iter_modules(app.models.__path__):
        importlib.import_module(f"app.models.{mod.name}")
    source = _migration_source()
    missing = sorted(t for t in Base.metadata.tables if not _creates_table(source, t))
    assert not missing, f"ORM tables with no creating migration: {missing}"
