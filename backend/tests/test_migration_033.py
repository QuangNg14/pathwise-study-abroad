"""Static checks for migration 033 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "033_solution_reveals.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_033", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("033", "032")
    assert len(list(VERSIONS.glob("033_*.py"))) == 1


def test_table_is_idempotent_and_keyed_per_user_item() -> None:
    ddl = _squash(_load().CREATE_SOLUTION_REVEALS)
    assert ddl.startswith("CREATE TABLE IF NOT EXISTS solution_reveals")
    assert "CONSTRAINT solution_reveals_item_key UNIQUE (user_id, source_table, source_id)" in ddl
    assert "REFERENCES users(id) ON DELETE CASCADE" in ddl
    assert "method IN ('free', 'points', 'subscription')" in ddl


def test_upgrade_enables_rls_and_downgrade_drops() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(_squash(str(stmt)))
    with patch.object(module, "op", op):
        module.upgrade()
        assert "ALTER TABLE solution_reveals ENABLE ROW LEVEL SECURITY" in executed
        assert any("IF NOT EXISTS ix_solution_reveals" in s for s in executed)
        executed.clear()
        module.downgrade()
    assert executed == ["DROP TABLE IF EXISTS solution_reveals"]
