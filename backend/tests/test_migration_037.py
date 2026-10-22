"""Static checks for migration 037 (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

from app.models.pillar import PillarEntryStatus, PillarStage
from app.services.pillars import ENTRY_LEVELS

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "037_pillars.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_037", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("037", "036")
    assert len(list(VERSIONS.glob("037_*.py"))) == 1


def test_checks_match_the_enums() -> None:
    ddl = _squash(_load().CREATE_PILLAR_ENTRIES)
    for value in [s.value for s in PillarStage] + [s.value for s in PillarEntryStatus]:
        assert f"'{value}'" in ddl
    for level in ENTRY_LEVELS:
        assert f"'{level}'" in ddl
    assert "'anonymous'" not in ddl


def test_seeds_the_seven_pillars() -> None:
    slugs = [slug for slug, _, _ in _load().PILLARS]
    assert slugs == [
        "software-engineering",
        "data",
        "product-management",
        "graphic-design",
        "marketing",
        "consulting",
        "finance-ib",
    ]


def test_upgrade_is_idempotent_with_rls_and_downgrade_drops() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(_squash(str(stmt)))
    with patch.object(module, "op", op):
        module.upgrade()
    creates = [s for s in executed if s.startswith("CREATE")]
    assert creates and all("IF NOT EXISTS" in s for s in creates)
    for table in module.NEW_TABLES:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in executed
    inserts = [s for s in executed if s.startswith("INSERT INTO pillars")]
    assert len(inserts) == 7 and all("ON CONFLICT (slug) DO NOTHING" in s for s in inserts)

    executed.clear()
    with patch.object(module, "op", op):
        module.downgrade()
    assert executed == [
        "DROP TABLE IF EXISTS pillar_links",
        "DROP TABLE IF EXISTS pillar_entries",
        "DROP TABLE IF EXISTS pillars",
    ]
