"""Static checks for migration 042 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "042_signup_events.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_042", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("042", "041")
    assert len(list(VERSIONS.glob("042_*.py"))) == 1


def test_upgrade_is_idempotent_and_keeps_rows_on_account_deletion() -> None:
    statements = [re.sub(r"\s+", " ", s).strip() for s in _load().UPGRADE]
    for sql in statements:
        if sql.startswith("CREATE"):
            assert "IF NOT EXISTS" in sql, sql
    assert "REFERENCES users(id) ON DELETE SET NULL" in statements[0]
    assert "ALTER TABLE signup_events ENABLE ROW LEVEL SECURITY" in statements


def test_downgrade_drops_only_signup_events() -> None:
    assert _load().DOWNGRADE == ("DROP TABLE IF EXISTS signup_events",)
