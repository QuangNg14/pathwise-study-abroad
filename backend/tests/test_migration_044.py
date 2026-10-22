"""Static checks for migration 044 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "044_user_acquisition.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_044", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("044", "043")
    assert len(list(VERSIONS.glob("044_*.py"))) == 1


def test_upgrade_is_idempotent_and_cascades_on_account_deletion() -> None:
    statements = [re.sub(r"\s+", " ", s).strip() for s in _load().UPGRADE]
    for sql in statements:
        if sql.startswith("CREATE"):
            assert "IF NOT EXISTS" in sql, sql
    assert "user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE" in statements[0]
    assert "sources TEXT[] NOT NULL DEFAULT '{}'" in statements[0]
    assert "ALTER TABLE user_acquisition ENABLE ROW LEVEL SECURITY" in statements


def test_downgrade_drops_only_user_acquisition() -> None:
    assert _load().DOWNGRADE == ("DROP TABLE IF EXISTS user_acquisition",)
