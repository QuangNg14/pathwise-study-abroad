"""Static checks for migration 029 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "029_abuse_bans_feedback.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_029", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("029", "028")
    assert len(list(VERSIONS.glob("029_*.py"))) == 1


def test_tables_shape() -> None:
    module = _load()
    bans = _squash(module.CREATE_ABUSE_BANS)
    assert "CONSTRAINT abuse_bans_subject_key UNIQUE (subject)" in bans
    for col in ("strikes INTEGER NOT NULL DEFAULT 0", "banned_until TIMESTAMPTZ NULL"):
        assert col in bans
    feedback = _squash(module.CREATE_FEEDBACK)
    assert "user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL" in feedback
    assert "CHECK (category IN ('bug', 'idea', 'content', 'other'))" in feedback
    assert "CHECK (status IN ('new', 'read', 'resolved'))" in feedback


def test_upgrade_enables_rls_and_downgrade_drops_tables() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(str(stmt))
    with patch.object(module, "op", op):
        module.upgrade()
    for table in ("abuse_bans", "feedback"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in executed

    executed.clear()
    with patch.object(module, "op", op):
        module.downgrade()
    assert executed == list(module.DROP_TABLES)
