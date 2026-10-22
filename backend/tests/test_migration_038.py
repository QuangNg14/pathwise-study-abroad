"""Static checks for migration 038 and the pillar seed content (DB-free)."""

import importlib.util
import re
from collections import Counter
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

from app.services.pillars import ENTRY_LEVELS, STAGES

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "038_seed_pillar_entries.py"
PILLAR_SLUGS = {
    "software-engineering",
    "data",
    "product-management",
    "graphic-design",
    "marketing",
    "consulting",
    "finance-ib",
}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_038", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("038", "037")
    assert len(list(VERSIONS.glob("038_*.py"))) == 1


def test_seed_covers_every_pillar_and_stage_with_valid_rows() -> None:
    seed = _load().load_seed()
    cells = Counter((e["pillar_slug"], e["stage"]) for e in seed)
    assert set(cells) == {(p, s) for p in PILLAR_SLUGS for s in STAGES}
    assert len({e["seed_key"] for e in seed}) == len(seed)
    for e in seed:
        assert 3 <= len(e["title"]) <= 200 and len(e["summary"]) <= 400
        assert e["body_md"].strip() and e["min_level"] in ENTRY_LEVELS
        assert len(e["seed_key"]) <= 80
        for link in e["links"]:
            assert link["kind"] in {"track", "company", "resource"} and link["ref"]


def test_seed_is_insert_only_and_in_review() -> None:
    sql = _squash(_load().INSERT_ENTRY)
    assert "'in_review'" in sql
    assert "ON CONFLICT (seed_key) WHERE seed_key IS NOT NULL DO NOTHING" in sql
    assert "DO NOTHING" in _squash(_load().INSERT_LINK)


def test_upgrade_skips_links_for_existing_rows_and_downgrade_keeps_verified() -> None:
    module = _load()
    bind = MagicMock()
    bind.execute.return_value.scalar.return_value = None
    op = MagicMock()
    op.get_bind.return_value = bind
    with patch.object(module, "op", op):
        module.upgrade()
    assert bind.execute.call_count == len(module.load_seed())

    executed: list[str] = []
    op.execute.side_effect = lambda stmt: executed.append(_squash(str(stmt)))
    with patch.object(module, "op", op):
        module.downgrade()
    assert executed == [
        "DELETE FROM pillar_entries WHERE seed_key IS NOT NULL AND status <> 'verified'"
    ]
