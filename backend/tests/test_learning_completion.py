"""Lesson completion must be committed: get_db never commits on its own. DB-free."""

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.services.learning_service import LearningService

from .conftest import make_user


def _db(progress) -> MagicMock:
    lesson = SimpleNamespace(id=uuid.uuid4())
    lesson_result = MagicMock()
    lesson_result.scalar_one_or_none.return_value = lesson
    progress_result = MagicMock()
    progress_result.scalar_one_or_none.return_value = progress
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[lesson_result, progress_result])
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    return db


async def test_complete_lesson_commits_new_progress() -> None:
    db = _db(progress=None)
    await LearningService(db).complete_lesson("two-pointers", make_user())
    db.add.assert_called_once()
    assert db.add.call_args.args[0].completed is True
    db.commit.assert_awaited_once()


async def test_complete_lesson_commits_existing_progress() -> None:
    progress = SimpleNamespace(completed=False, completed_at=None)
    db = _db(progress=progress)
    await LearningService(db).complete_lesson("two-pointers", make_user())
    assert progress.completed is True and progress.completed_at is not None
    db.add.assert_not_called()
    db.commit.assert_awaited_once()
