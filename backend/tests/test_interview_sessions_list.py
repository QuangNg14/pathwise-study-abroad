"""InterviewService.list_user_sessions batches its lookups (DB-free)."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

from app.models.interview_session import InterviewPhaseAnswer, InterviewSession, InterviewStatus
from app.models.learning import DifficultyLevel, PracticeProblem
from app.services.interview_service import InterviewService
from tests.conftest import make_user


def _rows(*items: object) -> MagicMock:
    result = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = list(items)
    scalars.__iter__.side_effect = lambda: iter(items)
    result.scalars.return_value = scalars
    return result


def _problem() -> PracticeProblem:
    return PracticeProblem(
        id=uuid.uuid4(),
        title="Two sum",
        description="Find two numbers.",
        difficulty=list(DifficultyLevel)[0],
        category="Arrays",
        is_free=True,
    )


def _session(user_id: uuid.UUID, problem_id: uuid.UUID) -> InterviewSession:
    return InterviewSession(
        id=uuid.uuid4(),
        user_id=user_id,
        problem_id=problem_id,
        track_slug="swe-coding",
        status=InterviewStatus.in_progress,
        started_at=datetime.now(UTC),
    )


def _answer(session_id: uuid.UUID) -> InterviewPhaseAnswer:
    return InterviewPhaseAnswer(
        id=uuid.uuid4(),
        session_id=session_id,
        phase_key="clarify",
        user_answer="Ask about input size.",
        created_at=datetime.now(UTC),
    )


async def test_list_uses_three_queries_regardless_of_session_count() -> None:
    user = make_user()
    p1, p2 = _problem(), _problem()
    s1, s2, s3 = _session(user.id, p1.id), _session(user.id, p2.id), _session(user.id, p1.id)
    a1, a2 = _answer(s1.id), _answer(s1.id)
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[_rows(s1, s2, s3), _rows(p1, p2), _rows(a1, a2)])

    sessions = await InterviewService(db).list_user_sessions(user)

    assert db.execute.await_count == 3
    assert [s.id for s in sessions] == [s1.id, s2.id, s3.id]
    assert [s.problem.id for s in sessions] == [p1.id, p2.id, p1.id]
    assert [len(s.answers) for s in sessions] == [2, 0, 0]
    assert sessions[0].phases


async def test_list_without_sessions_runs_one_query() -> None:
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[_rows()])
    assert await InterviewService(db).list_user_sessions(make_user()) == []
    assert db.execute.await_count == 1
