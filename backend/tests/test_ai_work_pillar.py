"""The ai_work pillar gate: AI@Work tracks, modules, lessons and labs are not found while the
pillar is off for the caller, and existing tracks are unaffected.

DB-free: statements are compiled and inspected; endpoint fakes return the AI@Work rows only
when the statement does not filter them out, the way Postgres would.
"""

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.learning import DifficultyLevel, LearningTrack, PracticeProblem
from app.models.user import CareerTrack, UserTier
from app.models.user_role import UserRole
from app.services.learning_service import LearningService, problem_visibility

from .conftest import make_user


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def _hides(sql: str) -> bool:
    return "career_track NOT IN ('ai_work')" in sql or "track_id NOT IN (SELECT" in sql


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar(self):
        return 0

    def first(self):
        return self.value

    def scalars(self):
        rows = [] if self.value is None else [self.value]
        return SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None)


class CapturingDB:
    """Records statements; answers every query with ``row`` unless it hides AI@Work rows."""

    def __init__(self, row=None):
        self.row = row
        self.sql: list[str] = []

    async def execute(self, stmt, params=None):
        sql = _sql(stmt)
        self.sql.append(sql)
        return _Result(None if _hides(sql) else self.row)

    def add(self, obj) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def flush(self) -> None:
        return None


@pytest.fixture
def pillar(monkeypatch):
    # The other course pillars stay on so these tests isolate the ai_work gate.
    monkeypatch.setattr(get_settings(), "feature_applications", "on")
    monkeypatch.setattr(get_settings(), "feature_undergrad", "on")

    def _set(state: str) -> None:
        monkeypatch.setattr(get_settings(), "feature_ai_work", state)

    return _set


def _staff():
    user = make_user()
    user.roles = [UserRole(role="pathwise_team", scope="")]
    return user


async def _first_sql(call, db: CapturingDB) -> str:
    try:
        await call
    except HTTPException:
        pass
    return db.sql[0]


CALLS = {
    "list_tracks": lambda s, u: s.list_tracks(u),
    "get_track": lambda s, u: s.get_track("ai-work", u),
    "get_module": lambda s, u: s.get_module("ai-work-starter", u),
    "get_lesson": lambda s, u: s.get_lesson("aiw-d1-ai-gioi-gi-do-gi", u),
    "complete_lesson": lambda s, u: s.complete_lesson("aiw-d1-ai-gioi-gi-do-gi", u),
    "get_progress": lambda s, u: s.get_progress(u),
    "list_problems": lambda s, u: s.list_problems(u),
    "get_problem": lambda s, u: s.get_problem(uuid.uuid4(), u),
}


@pytest.mark.parametrize("call", list(CALLS))
@pytest.mark.parametrize(
    ("state", "who", "hidden"),
    [
        ("off", "user", True),
        ("off", "admin", True),
        ("staff", "user", True),
        ("staff", "staff", False),
        ("staff", "admin", False),
        ("on", "user", False),
    ],
)
async def test_every_read_path_applies_the_pillar_filter(pillar, call, state, who, hidden):
    pillar(state)
    user = {"user": make_user(), "admin": make_user(is_admin=True), "staff": _staff()}[who]
    db = CapturingDB()
    sql = await _first_sql(CALLS[call](LearningService(db), user), db)  # type: ignore[no-untyped-call]
    assert _hides(sql) is hidden


async def test_submission_path_applies_the_pillar_filter(pillar) -> None:
    pillar("off")
    db = CapturingDB()
    with pytest.raises(HTTPException) as exc:
        await LearningService(db).problem_for_submission(uuid.uuid4(), make_user(tier=UserTier.pro))
    assert exc.value.status_code == 404
    assert _hides(db.sql[0])


async def test_progress_totals_exclude_hidden_tracks(pillar) -> None:
    pillar("off")
    db = CapturingDB()
    await LearningService(db).get_progress(make_user())
    assert _hides(db.sql[0])  # total lessons
    assert _hides(db.sql[2])  # per-track breakdown


def test_course_labs_skip_the_exposure_share_only_while_visible(pillar) -> None:
    pillar("on")
    on = _sql(problem_visibility(make_user()))
    # Labs skip the exposure share but never the publication gate.
    assert (
        "OR practice_problems.review_status = 'approved' AND practice_problems.track_id IN "
        "(SELECT learning_tracks.id" in on
    )
    assert "learning_tracks.career_track = 'ai_work'" in on
    pillar("off")
    off = _sql(problem_visibility(make_user()))
    assert "practice_problems.track_id NOT IN (SELECT learning_tracks.id" in off
    assert "OR practice_problems.track_id IN" not in off
    # The question-bank exposure predicate is kept in both states.
    assert "practice_problems.exposure_bucket" in on and "practice_problems.exposure_bucket" in off


# ── Endpoints ────────────────────────────────────────────────────────────────


def _ai_track() -> LearningTrack:
    return LearningTrack(
        id=uuid.uuid4(),
        slug="ai-work",
        title="AI@Work",
        description="d",
        icon=None,
        order=70,
        career_track=CareerTrack.ai_work,
        is_active=True,
    )


def _lab() -> PracticeProblem:
    return PracticeProblem(
        id=uuid.uuid4(),
        track_id=uuid.uuid4(),
        title="Lab",
        description="d",
        difficulty=DifficultyLevel.easy,
        category="ai_lab",
        hints=[],
        is_free=True,
        rubric_id="ai_work_lab",
    )


@pytest.fixture
def serve(override_user):
    def _apply(db: CapturingDB, user=None):
        override_user(user or make_user())
        app.dependency_overrides[get_db] = lambda: db
        return db

    return _apply


@pytest.mark.parametrize(
    "path",
    [
        "/learning/tracks/ai-work",
        "/learning/modules/ai-work-starter",
        "/learning/lessons/aiw-d1-ai-gioi-gi-do-gi",
        f"/practice/problems/{uuid.uuid4()}",
    ],
)
async def test_ai_work_content_is_not_found_while_the_pillar_is_off(client, serve, pillar, path):
    pillar("off")
    serve(CapturingDB(_ai_track()))
    assert (await client.get(path)).status_code == 404


async def test_ai_work_lessons_cannot_be_completed_while_off(client, serve, pillar) -> None:
    pillar("off")
    serve(CapturingDB(_ai_track()))
    resp = await client.post("/learning/lessons/aiw-d1-ai-gioi-gi-do-gi/complete")
    assert resp.status_code == 404


@pytest.mark.parametrize(("state", "count"), [("off", 0), ("on", 1)])
async def test_track_list_shows_ai_work_only_when_on(client, serve, pillar, state, count):
    pillar(state)
    serve(CapturingDB(_ai_track()))
    resp = await client.get("/learning/tracks")
    assert resp.status_code == 200
    assert [t["slug"] for t in resp.json()] == ["ai-work"] * count


@pytest.mark.parametrize(("state", "count"), [("off", 0), ("on", 1)])
async def test_problem_list_shows_labs_only_when_on(client, serve, pillar, state, count):
    pillar(state)
    serve(CapturingDB(_lab()), make_user(tier=UserTier.pro))
    resp = await client.get("/practice/problems")
    assert resp.status_code == 200
    assert len(resp.json()) == count


async def test_staff_preview_sees_the_track(client, serve, pillar) -> None:
    pillar("staff")
    serve(CapturingDB(_ai_track()), _staff())
    resp = await client.get("/learning/tracks")
    assert [t["slug"] for t in resp.json()] == ["ai-work"]


async def test_existing_tracks_are_listed_while_the_pillar_is_off(client, serve, pillar) -> None:
    pillar("off")
    track = _ai_track()
    track.slug, track.career_track = "system-design", CareerTrack.swe_data

    class ExistingDB(CapturingDB):
        async def execute(self, stmt, params=None):
            self.sql.append(_sql(stmt))
            return _Result(self.row)

    serve(ExistingDB(track))
    resp = await client.get("/learning/tracks")
    assert [t["slug"] for t in resp.json()] == ["system-design"]
