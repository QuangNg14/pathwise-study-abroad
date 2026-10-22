"""Static checks for migration 046 (DB-free)."""

import importlib.util
from pathlib import Path
from types import ModuleType

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "046_user_dodo_customer.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_046", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_revision_chain() -> None:
    module = _load()
    assert (module.revision, module.down_revision) == ("046", "045")
    assert len(list(VERSIONS.glob("046_*.py"))) == 1


def test_upgrade_is_additive_and_idempotent() -> None:
    module = _load()
    assert module.UPGRADE == (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS dodo_customer_id VARCHAR NULL",
        "CREATE INDEX IF NOT EXISTS ix_users_dodo_customer_id ON users (dodo_customer_id)",
    )
    assert all("IF EXISTS" in sql for sql in module.DOWNGRADE)
