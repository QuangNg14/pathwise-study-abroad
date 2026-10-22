"""Static checks for migration 055 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType

from app.services.publication import GATED_TABLES, REVIEW_STATUSES

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "055_content_review_gate.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_055", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _statements(name: str) -> list[str]:
    return [re.sub(r"\s+", " ", s).strip() for s in getattr(_load(), name)]


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("055", "048")
    assert len(list(VERSIONS.glob("055_*.py"))) == 1


def test_gates_the_tables_the_app_filters() -> None:
    module = _load()
    assert module.GATED_TABLES == GATED_TABLES
    assert module.REVIEW_STATUSES == REVIEW_STATUSES


def test_every_statement_is_idempotent() -> None:
    for sql in _statements("UPGRADE"):
        if sql.startswith("CREATE"):
            assert "IF NOT EXISTS" in sql, sql
        if sql.startswith("DROP"):
            assert "IF EXISTS" in sql, sql
        if "ADD COLUMN" in sql:
            assert "ADD COLUMN IF NOT EXISTS" in sql, sql
        if "ADD CONSTRAINT" in sql or "ADD PRIMARY KEY" in sql:
            assert sql.startswith("DO $$") and "IF NOT EXISTS (" in sql, sql


def test_live_rows_are_grandfathered_and_new_rows_default_to_pending() -> None:
    statements = _statements("UPGRADE")
    for table in GATED_TABLES:
        add = statements.index(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS review_status "
            "VARCHAR(20) NOT NULL DEFAULT 'approved'"
        )
        assert (
            statements[add + 1]
            == f"ALTER TABLE {table} ALTER COLUMN review_status SET DEFAULT 'pending'"
        )
        assert "CHECK (review_status IN ('pending', 'approved', 'rejected'))" in statements[add + 2]


def test_staging_mirrors_are_private_and_never_carry_review_status() -> None:
    statements = _statements("UPGRADE")
    for table in GATED_TABLES:
        mirror = statements.index(
            f"CREATE TABLE IF NOT EXISTS staging.{table} (LIKE public.{table} INCLUDING DEFAULTS)"
        )
        assert mirror < statements.index(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS review_status "
            "VARCHAR(20) NOT NULL DEFAULT 'approved'"
        )
        assert f"ALTER TABLE staging.{table} ENABLE ROW LEVEL SECURITY" in statements
        assert f"DROP VIEW IF EXISTS v_published_{table}" in statements
    assert "ALTER TABLE content_review_audit ENABLE ROW LEVEL SECURITY" in statements


def test_downgrade_removes_the_gate_and_keeps_staged_data() -> None:
    statements = _statements("DOWNGRADE")
    assert statements == [
        "DROP TABLE IF EXISTS content_review_audit",
        *(f"ALTER TABLE {table} DROP COLUMN IF EXISTS review_status" for table in GATED_TABLES),
    ]
