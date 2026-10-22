"""Static checks for migration 043 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

from app.services.solution_reveals import REVEAL_SOURCES

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "043_practice_solution_reveals.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_043", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("043", "042")
    assert len(list(VERSIONS.glob("043_*.py"))) == 1


def test_check_allows_every_reveal_source() -> None:
    ddl = _squash(_load().ADD_CHECK)
    for source in REVEAL_SOURCES:
        assert f"'{source}'" in ddl


def test_upgrade_replaces_check_and_downgrade_restores_it() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(_squash(str(stmt)))
    with patch.object(module, "op", op):
        module.upgrade()
        assert executed[0].startswith("ALTER TABLE solution_reveals DROP CONSTRAINT IF EXISTS")
        assert "'practice_problems'" in executed[1]
        executed.clear()
        module.downgrade()
    assert executed[0] == "DELETE FROM solution_reveals WHERE source_table = 'practice_problems'"
    assert "'practice_problems'" not in executed[2]
    assert "'oa_problems'" in executed[2]
