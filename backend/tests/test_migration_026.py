"""Static checks for migration 026: question_solutions (DB-free)."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

MIGRATION = (
    Path(__file__).resolve().parent.parent / "alembic" / "versions" / "026_question_solutions.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_026", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_revision_chain() -> None:
    module = _load()
    assert module.revision == "026"
    assert module.down_revision == "025"


def test_question_solutions_shape() -> None:
    sql = _squash(_load().CREATE_QUESTION_SOLUTIONS)
    for fragment in (
        "CREATE TABLE IF NOT EXISTS question_solutions",
        "id UUID PRIMARY KEY DEFAULT gen_random_uuid()",
        "source_table VARCHAR(40) NOT NULL",
        "source_id UUID NOT NULL",
        "approach TEXT NOT NULL",
        "solution_md TEXT NOT NULL",
        "follow_ups JSONB NOT NULL DEFAULT '[]'::jsonb",
        "status VARCHAR(20) NOT NULL DEFAULT 'ai_pending_review'",
        "reviewed_by UUID NULL REFERENCES users(id) ON DELETE SET NULL",
        "vault_refs JSONB NOT NULL DEFAULT '[]'::jsonb",
        "UNIQUE (source_table, source_id)",
        "CHECK (status IN ('ai_pending_review', 'expert_approved', 'rejected'))",
    ):
        assert fragment in sql, fragment


def test_upgrade_enables_rls_and_downgrade_drops() -> None:
    module = _load()
    op = MagicMock()
    with patch.object(module, "op", op):
        module.upgrade()
    executed = [str(c.args[0]) for c in op.execute.call_args_list]
    assert executed[-1] == "ALTER TABLE question_solutions ENABLE ROW LEVEL SECURITY"
    op.reset_mock()
    with patch.object(module, "op", op):
        module.downgrade()
    assert [str(c.args[0]) for c in op.execute.call_args_list] == [module.DROP_TABLE]


def test_orm_matches_migration() -> None:
    from app.models.question_solution import QuestionSolution, SolutionStatus

    table = QuestionSolution.__table__
    assert {c.name for c in table.columns} == {
        "id",
        "source_table",
        "source_id",
        "approach",
        "solution_md",
        "complexity",
        "pitfalls",
        "follow_ups",
        "language",
        "status",
        "generated_by",
        "reviewed_by",
        "reviewed_at",
        "vault_refs",
        "created_at",
        "updated_at",
    }
    unique = [c for c in table.constraints if c.__class__.__name__ == "UniqueConstraint"]
    assert [[col.name for col in u.columns] for u in unique] == [["source_table", "source_id"]]
    sql = _load().CREATE_QUESTION_SOLUTIONS
    for status in SolutionStatus:
        assert f"'{status.value}'" in sql
