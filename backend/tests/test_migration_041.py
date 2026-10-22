"""Static checks for migration 041 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "041_codify_contributions_company_metadata.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_041", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("041", "040")
    assert len(list(VERSIONS.glob("041_*.py"))) == 1


def test_upgrade_is_idempotent() -> None:
    for stmt in _load().UPGRADE:
        sql = _squash(stmt)
        if sql.startswith("CREATE"):
            assert "IF NOT EXISTS" in sql, sql


def test_upgrade_creates_both_tables_and_downgrade_only_drops_empty_ones() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(_squash(str(stmt)))
    with patch.object(module, "op", op):
        module.upgrade()
        assert any("CREATE TABLE IF NOT EXISTS resume_contributions" in s for s in executed)
        assert any("CREATE TABLE IF NOT EXISTS company_metadata" in s for s in executed)
        executed.clear()
        module.downgrade()
    assert len(executed) == 1
    assert "IF NOT EXISTS (SELECT 1 FROM company_metadata)" in executed[0]
    assert "IF NOT EXISTS (SELECT 1 FROM resume_contributions)" in executed[0]
