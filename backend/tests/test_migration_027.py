"""Static checks for migration 027 (DB-free; 026 may be absent on this branch)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"
MIGRATION = VERSIONS / "027_consents_moderation_close_public_read.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_027", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert module.revision == "027"
    assert module.down_revision == "026"


def test_tables_shape() -> None:
    module = _load()
    consents = _squash(module.CREATE_USER_CONSENTS)
    assert "user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE" in consents
    for col in ("purpose VARCHAR(40)", "policy_version VARCHAR(20)", "granted BOOLEAN"):
        assert col in consents
    for col in ("granted_at", "withdrawn_at", "ip_hash", "user_agent", "created_at"):
        assert col in consents
    reports = _squash(module.CREATE_CONTENT_REPORTS)
    assert "reporter_id UUID NULL REFERENCES users(id) ON DELETE SET NULL" in reports
    assert "CHECK (status IN ('open', 'resolved', 'dismissed'))" in reports
    blocks = _squash(module.CREATE_USER_BLOCKS)
    assert "PRIMARY KEY (blocker_id, blocked_id)" in blocks


def test_rls_enabled_on_new_tables() -> None:
    module = _load()
    for table in ("user_consents", "content_reports", "user_blocks"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in module.ENABLE_RLS


def test_drops_every_policy_on_public_read_tables() -> None:
    sql = _squash(_load().DROP_PUBLIC_READ_POLICIES)
    assert "FROM pg_policies" in sql
    assert "schemaname = 'public'" in sql
    assert "tablename IN ('resume_profiles', 'company_metadata')" in sql
    assert "DROP POLICY IF EXISTS %I ON %I.%I" in sql


def test_upgrade_runs_policy_drop_and_downgrade_does_not_restore_it() -> None:
    module = _load()
    executed: list[str] = []
    op = MagicMock()
    op.execute.side_effect = lambda stmt: executed.append(str(stmt))
    with patch.object(module, "op", op):
        module.upgrade()
    assert executed[-1] == str(module.DROP_PUBLIC_READ_POLICIES)

    executed.clear()
    with patch.object(module, "op", op):
        module.downgrade()
    assert not any("POLICY" in s.upper() for s in executed)
    assert executed == list(module.DROP_TABLES)


def test_revision_027_is_unique() -> None:
    assert len(list(VERSIONS.glob("027_*.py"))) == 1
