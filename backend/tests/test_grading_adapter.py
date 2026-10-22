"""Rubric grading through POST /practice/problems/{id}/submit, and the untouched generic path.

DB-free: the session is a fake that answers queries in order; the provider client, the credit
charge and the consent lookup are stubbed.
"""

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.learning import DifficultyLevel, PracticeProblem, PracticeSubmission
from app.models.user import UserTier
from app.rate_limit import limiter
from app.services import grading
from app.services.ai_gate import CreditCharge
from app.services.grading import current_rubric
from app.services.grading.adapter import grade

from .conftest import make_user

LAB = current_rubric("ai_work_lab")
EMAIL = current_rubric("email_drill")


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar(self):
        return self.value

    def first(self):
        return self.value

    def scalars(self):
        rows = self.value if isinstance(self.value, list) else []
        return SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None)


class FakeDB:
    def __init__(self, *values):
        self.values = list(values)
        self.statements: list = []
        self.added: list = []
        self.commits = 0

    async def execute(self, stmt, params=None):
        self.statements.append(stmt)
        return _Result(self.values.pop(0) if self.values else None)

    def add(self, obj) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        self.commits += 1

    async def flush(self) -> None:
        return None


def _problem(rubric_id: str | None, is_free: bool = True) -> PracticeProblem:
    return PracticeProblem(
        id=uuid.uuid4(),
        track_id=uuid.uuid4(),
        title="Lab ngày 3: Kiểm chứng danh sách tài liệu",
        description="Check the eight references.",
        difficulty=DifficultyLevel.medium,
        category="ai_lab" if rubric_id else "behavioral",
        hints=[],
        solution_guide=None,
        is_free=is_free,
        rubric_id=rubric_id,
    )


def _reply(rubric, **scores) -> str:
    criteria = {
        c.key: {"score": scores.get(c.key, c.weight), "comment": "specific"}
        for c in rubric.criteria
    }
    return json.dumps(
        {
            "criteria": criteria,
            "total": 100,
            "strengths": ["names sources"],
            "improvements": ["log the DOI checks"],
            "model_answer": "Here is the ideal submission ...",
            "rewritten_text": "Dear Professor ...",
        }
    )


class FakeClient:
    def __init__(self, text: str | Exception):
        self.text = text
        self.calls: list[dict] = []
        self.messages = SimpleNamespace(create=self._create)

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.text, Exception):
            raise self.text
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=f"```json\n{self.text}\n```")],
            usage=SimpleNamespace(input_tokens=10, output_tokens=20),
        )


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    limiter.reset()
    monkeypatch.setattr(get_settings(), "feature_ai_work", "on")
    monkeypatch.setattr(
        "app.services.ai_gate.active_consent", AsyncMock(return_value=SimpleNamespace())
    )
    monkeypatch.setattr("app.services.grading.adapter.track_anthropic_usage", AsyncMock())
    yield
    limiter.reset()


@pytest.fixture
def charges(monkeypatch):
    seen: list[str] = []

    async def charge(db, user, feature, reference=None, provider="anthropic"):
        seen.append(feature)
        return CreditCharge(user.id, None, 1, f"{feature}:{reference}")  # type: ignore[arg-type]

    monkeypatch.setattr("app.services.learning_service.charge_ai_feature", charge)
    monkeypatch.setattr("app.api.practice.charge_ai_feature", charge)
    return seen


@pytest.fixture
def refunds(monkeypatch):
    refund = AsyncMock()
    monkeypatch.setattr("app.services.learning_service.refund_credits", refund)
    return refund


@pytest.fixture
def serve(override_user):
    def _apply(db: FakeDB, tier: UserTier = UserTier.free):
        user = make_user(tier=tier)
        override_user(user)
        app.dependency_overrides[get_db] = lambda: db
        return user

    return _apply


def _llm(monkeypatch, text) -> FakeClient:
    client = FakeClient(text)
    monkeypatch.setattr("app.services.grading.adapter.anthropic_client", lambda: client)
    return client


# ── Rubric path ──────────────────────────────────────────────────────────────


async def test_rubric_problem_is_graded_validated_and_stored(
    client, serve, charges, refunds, monkeypatch
) -> None:
    problem = _problem("ai_work_lab")
    llm = _llm(monkeypatch, _reply(LAB, verification=5, reflection=10))
    db = FakeDB(0, problem)
    user = serve(db)

    resp = await client.post(
        f"/practice/problems/{problem.id}/submit", json={"answer": "  my log  "}
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert charges == ["rubric_grade"]
    refunds.assert_not_awaited()
    assert body["total_score"] == 100 - 20 - 5  # recomputed; the model said 100
    assert body["passed"] is True and body["pass_threshold"] == 70
    assert body["score"] == 8
    assert body["rubric_id"] == "ai_work_lab" and body["rubric_version"] == LAB.version
    assert [c["key"] for c in body["criteria"]] == [c.key for c in LAB.criteria]
    assert body["criteria"][1] == {
        "key": "verification",
        "label_en": "Verification against sources",
        "label_vi": "Kiểm chứng kết quả với nguồn",
        "max_score": 25,
        "score": 5,
        "comment": "specific",
    }
    assert "model_answer" not in body and "rewritten_text" not in body

    stored = [o for o in db.added if isinstance(o, PracticeSubmission)]
    assert len(stored) == 1 and db.commits == 1
    sub = stored[0]
    assert sub.user_id == user.id and sub.problem_id == problem.id
    assert sub.answer == "my log"
    assert (sub.rubric_id, sub.rubric_version) == ("ai_work_lab", LAB.version)
    assert sub.total_score == 75 and sub.passed is True and sub.score == 8
    assert sub.criterion_scores["verification"] == {"score": 5, "max": 25}
    assert "model_answer" not in sub.ai_feedback and "Dear Professor" not in sub.ai_feedback
    assert json.loads(sub.ai_feedback)["total_score"] == 75

    sent = llm.calls[0]
    assert "my log" in sent["messages"][0]["content"]
    assert "ai_work_lab" in sent["messages"][0]["content"]


async def test_writing_category_never_returns_or_stores_rewrites(
    client, serve, charges, refunds, monkeypatch
) -> None:
    problem = _problem("email_drill")
    llm = _llm(monkeypatch, _reply(EMAIL, purpose=8))
    db = FakeDB(0, problem)
    serve(db)

    resp = await client.post(
        f"/practice/problems/{problem.id}/submit", json={"answer": "Kính gửi thầy..."}
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_writing"] is True and body["category"] == "writing"
    assert "model_answer" not in resp.text and "Dear Professor" not in resp.text
    sub = next(o for o in db.added if isinstance(o, PracticeSubmission))
    assert "model_answer" not in sub.ai_feedback and "Dear Professor" not in sub.ai_feedback
    assert "Never write, rewrite" in llm.calls[0]["system"]


async def test_invalid_model_output_refunds_and_stores_nothing(
    client, serve, charges, refunds, monkeypatch
) -> None:
    problem = _problem("ai_work_lab")
    bad = json.loads(_reply(LAB))
    del bad["criteria"]["privacy"]
    _llm(monkeypatch, json.dumps(bad))
    db = FakeDB(0, problem)
    serve(db)

    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})

    assert resp.status_code == 503
    assert "not charged" in resp.json()["detail"]
    refunds.assert_awaited_once()
    assert db.added == [] and db.commits == 0


async def test_provider_error_refunds(client, serve, charges, refunds, monkeypatch) -> None:
    problem = _problem("ai_work_lab")
    _llm(monkeypatch, RuntimeError("provider down"))
    db = FakeDB(0, problem)
    serve(db)
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})
    assert resp.status_code == 503
    refunds.assert_awaited_once()
    assert db.added == []


@pytest.mark.parametrize("answer", ["   ", "x" * 12001])
async def test_empty_or_oversized_answers_are_rejected_before_charging(
    client, serve, charges, monkeypatch, answer
) -> None:
    problem = _problem("ai_work_lab")
    llm = _llm(monkeypatch, _reply(LAB))
    serve(FakeDB(0, problem))
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": answer})
    assert resp.status_code == 422
    assert charges == [] and llm.calls == []


async def test_locked_lab_needs_course_access(client, serve, charges, monkeypatch) -> None:
    problem = _problem("ai_work_lab", is_free=False)
    track = SimpleNamespace(id=problem.track_id, slug="ai-work")
    llm = _llm(monkeypatch, _reply(LAB))
    serve(FakeDB(0, problem, track, []))
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})
    assert resp.status_code == 402
    assert resp.json()["detail"]["error"] == "course_access_required"
    assert charges == [] and llm.calls == []


async def test_locked_lab_opens_for_pro(client, serve, charges, refunds, monkeypatch) -> None:
    problem = _problem("ai_work_lab", is_free=False)
    track = SimpleNamespace(id=problem.track_id, slug="ai-work")
    _llm(monkeypatch, _reply(LAB))
    serve(FakeDB(problem, track), tier=UserTier.pro)
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})
    assert resp.status_code == 200
    assert charges == ["rubric_grade"]


async def test_unknown_rubric_fails_closed_without_charging(client, serve, charges, monkeypatch):
    problem = _problem("not_a_rubric")
    llm = _llm(monkeypatch, _reply(LAB))
    serve(FakeDB(0, problem))
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})
    assert resp.status_code == 503
    assert charges == [] and llm.calls == []


# ── Generic path (rubric_id NULL) ────────────────────────────────────────────


def _legacy_prompt(problem: PracticeProblem, track_slug: str, answer: str) -> str:
    return (
        f"You are an expert interview coach evaluating a candidate's answer to "
        f"a {problem.difficulty.value} {problem.category or ''} practice problem "
        f"in the {track_slug} track.\n\n"
        f"Problem: {problem.title}\n"
        f"Description: {problem.description}\n\n"
        f"Candidate's answer:\n{answer}\n\n"
        f"Please evaluate the answer. Structure your response as JSON with these fields:\n"
        f'  {{"score": <int 1-10>, "strengths": ["...", "..."], '
        f'"improvements": ["...", "..."], "model_answer": "<brief ideal answer>"}}\n\n'
        f"Be constructive, specific, and encouraging. Focus on the most important gaps."
    )


async def test_generic_grader_is_unchanged_for_problems_without_a_rubric(
    client, serve, charges, monkeypatch
) -> None:
    problem = _problem(None)
    prompts: list[str] = []

    async def stream(prompt, db=None, max_tokens=2048):
        prompts.append(prompt)
        yield 'data: {"text": "{}"}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr("app.services.ai_service._stream_claude", stream)
    monkeypatch.setattr(grading, "grade", AsyncMock(side_effect=AssertionError("no adapter")))
    db = FakeDB(0, problem, "swe-behavioral")
    user = serve(db)

    answer = "I would use the STAR format"
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": answer})

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "[DONE]" in resp.text
    assert charges == ["practice_feedback"]
    assert prompts == [_legacy_prompt(problem, "swe-behavioral", answer)]
    sub = next(o for o in db.added if isinstance(o, PracticeSubmission))
    assert sub.answer == answer and sub.user_id == user.id
    assert sub.rubric_id is None and sub.total_score is None and sub.passed is None


async def test_free_daily_limit_still_applies_to_generic_problems(client, serve, charges):
    problem = _problem(None)
    serve(FakeDB(3, None))
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})
    assert resp.status_code == 402
    assert resp.json()["detail"]["error"] == "daily_limit"
    assert charges == []


async def test_course_pass_holders_are_not_capped_on_course_labs(
    client, serve, charges, refunds, monkeypatch
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.models.journey import CourseEntitlement

    problem = _problem("ai_work_lab", is_free=False)
    track = SimpleNamespace(id=problem.track_id, slug="ai-work")
    _llm(monkeypatch, _reply(LAB))
    db = FakeDB()
    user = serve(db)
    ent = CourseEntitlement(
        user_id=user.id,
        sku="ai_work_pass",
        scope="track:ai-work",
        starts_at=datetime.now(UTC) - timedelta(days=1),
        expires_at=None,
        revoked_at=None,
    )
    # count over the cap, lab track + pass, the problem, its track + pass again
    db.values = [5, track, [ent], problem, track, [ent]]
    resp = await client.post(f"/practice/problems/{problem.id}/submit", json={"answer": "x"})
    assert resp.status_code == 200, resp.text
    assert charges == ["rubric_grade"]


# ── Problem detail ───────────────────────────────────────────────────────────


async def test_problem_detail_exposes_rubric_and_lock_state(client, serve, monkeypatch) -> None:
    monkeypatch.setattr("app.services.learning_service.solution_for", AsyncMock(return_value=None))
    problem = _problem("ai_work_lab", is_free=False)
    track = SimpleNamespace(id=problem.track_id, slug="ai-work")
    serve(FakeDB(problem, track, []))
    resp = await client.get(f"/practice/problems/{problem.id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["course_locked"] is True and body["track_slug"] == "ai-work"
    assert body["rubric"]["rubric_id"] == "ai_work_lab"
    assert sum(c["max_score"] for c in body["rubric"]["criteria"]) == 100


async def test_generic_problem_detail_has_no_rubric(client, serve, monkeypatch) -> None:
    monkeypatch.setattr("app.services.learning_service.solution_for", AsyncMock(return_value=None))
    problem = _problem(None)
    db = FakeDB(problem)
    serve(db)
    resp = await client.get(f"/practice/problems/{problem.id}")
    assert resp.status_code == 200
    assert resp.json()["rubric"] is None and resp.json()["course_locked"] is False
    assert len(db.statements) == 1


async def test_grade_helper_parses_fenced_json(monkeypatch) -> None:
    _llm(monkeypatch, _reply(LAB))
    result = await grade(FakeDB(), LAB, title="t", description="d", answer="a")
    assert result.total == 100
