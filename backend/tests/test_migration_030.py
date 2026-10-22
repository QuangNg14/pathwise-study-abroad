"""Static checks for migration 030 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "030_points_and_discussions.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_030", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("030", "029")
    assert len(list(VERSIONS.glob("030_*.py"))) == 1


def test_ledger_is_idempotent_by_reference() -> None:
    ledger = _squash(_load().CREATE_POINTS_TRANSACTIONS)
    assert (
        "CONSTRAINT points_transactions_award_key UNIQUE (user_id, reason, ref_type, ref_id)"
        in (ledger)
    )
    unlocks = _squash(_load().CREATE_CONTENT_UNLOCKS)
    assert "CONSTRAINT content_unlocks_item_key UNIQUE (user_id, item_type, item_id)" in unlocks
    reviews = _squash(_load().CREATE_REVIEW_VOTES)
    assert "CONSTRAINT review_votes_item_key UNIQUE (reviewer_id, item_type, item_id)" in reviews


def test_upgrade_enables_rls_and_downgrade_reverses() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(_squash(str(stmt)))
    with patch.object(module, "op", op):
        module.upgrade()
    for table in module.NEW_TABLES:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in executed
    assert any("'discussion_post'" in s for s in executed)
    assert "review_votes" in module.NEW_TABLES
    assert any("ADD COLUMN IF NOT EXISTS weight" in s for s in executed)

    executed.clear()
    with patch.object(module, "op", op):
        module.downgrade()
    drops = [s for s in executed if s.startswith("DROP TABLE")]
    assert drops == [_squash(s) for s in module.DROP_TABLES]
    assert any("DROP COLUMN IF EXISTS points_balance" in s for s in executed)
    assert any("DROP COLUMN IF EXISTS weight" in s for s in executed)
