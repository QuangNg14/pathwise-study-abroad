"""Mock interview sessions follow the same track visibility as the mock catalog."""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.config import get_settings
from app.models.learning import DifficultyLevel, LearningTrack, PracticeProblem
from app.models.user import CareerTrack
from app.services.interview_phases import interviewer_for_track
from app.services.interview_service import InterviewService

from .conftest import make_user


def _result(value: object) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


@pytest.mark.parametrize(
    "career_track",
    [CareerTrack.ai_work, CareerTrack.undergrad_admissions, CareerTrack.grad_admissions],
)
async def test_session_start_refuses_hidden_tracks(monkeypatch, career_track) -> None:
    monkeypatch.setattr(get_settings(), "feature_applications", "off")
    track = LearningTrack(id=uuid.uuid4(), slug="t", title="T", career_track=career_track)
    problem = PracticeProblem(
        id=uuid.uuid4(),
        track_id=track.id,
        title="P",
        description="",
        difficulty=list(DifficultyLevel)[0],
    )
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[_result(problem), _result(track)])
    db.add = MagicMock()

    with pytest.raises(HTTPException) as exc:
        await InterviewService(db).create_session(make_user(), problem.id)
    assert exc.value.status_code == 404
    db.add.assert_not_called()


def test_admissions_tracks_get_an_admissions_interviewer() -> None:
    assert "PhD" in (interviewer_for_track("phd-faculty") or "")
    assert interviewer_for_track("masters-admissions")
    assert interviewer_for_track("scholarship-panel")
    assert interviewer_for_track("swe-coding") is None
