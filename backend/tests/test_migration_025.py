"""Static checks for migration 025: Max tier enum value, user_roles and content_views (DB-free)."""

import importlib.util
import inspect
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

MIGRATION = (
    Path(__file__).resolve().parent.parent
    / "alembic"
    / "versions"
    / "025_roles_max_tier_content_views.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_025", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert module.revision == "025"
    assert module.down_revision == "024"


def test_max_enum_value_added_outside_transaction() -> None:
    module = _load()
    assert module.ADD_MAX_TIER == "ALTER TYPE user_tier ADD VALUE IF NOT EXISTS 'max'"
    op = MagicMock()
    executed: list[str] = []
    order: list[str] = []
    ctx = op.get_context.return_value.autocommit_block.return_value
    ctx.__enter__.side_effect = lambda *a: order.append("enter")
    ctx.__exit__.side_effect = lambda *a: order.append("exit")
    op.execute.side_effect = lambda stmt: (executed.append(str(stmt)), order.append(str(stmt)))
    with patch.object(module, "op", op):
        module.upgrade()
    assert order[:3] == ["enter", module.ADD_MAX_TIER, "exit"]
    assert executed[0] == module.ADD_MAX_TIER
    assert sum("CREATE TABLE" in s for s in executed) == 2
    assert executed[-2:] == list(module.ENABLE_RLS)


def test_user_roles_shape() -> None:
    sql = _squash(_load().CREATE_USER_ROLES)
    for fragment in (
        "CREATE TABLE IF NOT EXISTS user_roles",
        "id UUID PRIMARY KEY DEFAULT gen_random_uuid()",
        "user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE",
        "role VARCHAR(40) NOT NULL",
        "scope VARCHAR(80) NOT NULL DEFAULT ''",
        "granted_by UUID NULL REFERENCES users(id) ON DELETE SET NULL",
        "created_at TIMESTAMPTZ NOT NULL DEFAULT now()",
        "UNIQUE (user_id, role, scope)",
    ):
        assert fragment in sql, fragment


def test_content_views_shape() -> None:
    sql = _squash(_load().CREATE_CONTENT_VIEWS)
    assert "user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE" in sql
    assert "PRIMARY KEY (user_id, content_type, content_id, viewed_on)" in sql


def test_rls_enabled_on_new_tables() -> None:
    assert _load().ENABLE_RLS == (
        "ALTER TABLE user_roles ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE content_views ENABLE ROW LEVEL SECURITY",
    )


def test_downgrade_drops_tables_and_demotes_max() -> None:
    module = _load()
    op = MagicMock()
    with patch.object(module, "op", op):
        module.downgrade()
    executed = [str(c.args[0]) for c in op.execute.call_args_list]
    assert executed[:2] == list(module.DROP_TABLES)
    assert "UPDATE users SET tier = 'pro' WHERE tier = 'max'" in executed
    assert "ALTER TYPE" not in inspect.getsource(module.downgrade)


def test_orm_matches_migration() -> None:
    from app.models.content_view import ContentView
    from app.models.user_role import UserRole

    roles = UserRole.__table__
    assert {c.name for c in roles.columns} == {
        "id",
        "user_id",
        "role",
        "scope",
        "granted_by",
        "created_at",
    }
    unique = [c for c in roles.constraints if c.__class__.__name__ == "UniqueConstraint"]
    assert [[col.name for col in u.columns] for u in unique] == [["user_id", "role", "scope"]]
    assert [c.name for c in ContentView.__table__.primary_key.columns] == [
        "user_id",
        "content_type",
        "content_id",
        "viewed_on",
    ]
