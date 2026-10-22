"""Mock interview flows end to end over HTTP: tracks, session lifecycle, grading, credits, authz.

DB-free: an in-memory session store evaluates the simple ORM filters the service issues, the
LLM client is mocked, and the credit ledger is faked (the atomic SQL charge is covered in
test_ai_gating.py).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import (
    BinaryExpression,
    BindParameter,
    BooleanClauseList,
    False_,
    TextClause,
    True_,
    UnaryExpression,
)
from sqlalchemy.sql.functions import count as sql_count

from app.auth.clerk import get_current_user
from app.database import get_db
from app.main import app
from app.models.interview_session import InterviewPhaseAnswer, InterviewSession, InterviewStatus
from app.models.learning import DifficultyLevel, LearningTrack, PracticeProblem
from app.rate_limit import limiter
from app.services import ai_gate, interview_service
from app.services.interview_phases import phases_for_track
from tests.conftest import make_user

# ── In-memory store ──────────────────────────────────────────────────────────


def _value(expr: Any) -> Any:
    if isinstance(expr, BindParameter):
        return expr.effective_value
    return getattr(expr, "value", expr)


def _matches(obj: Any, clause: Any) -> bool:
    if clause is None or isinstance(clause, TextClause):
        return True
    if isinstance(clause, BooleanClauseList):
        results = [_matches(obj, c) for c in clause.clauses]
        return all(results) if clause.operator is operators.and_ else any(results)
    if isinstance(clause, BinaryExpression):
        actual = getattr(obj, clause.left.key)
        expected = _value(clause.right)
        op = clause.operator
        if op is operators.eq:
            return bool(actual == expected)
        if op is operators.in_op:
            return actual in expected
        if op is operators.is_:
            return actual is {True_: True, False_: False}.get(type(expected), expected)
    raise NotImplementedError(f"unsupported clause {clause!r}")


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalar_one_or_none(self) -> Any:
        return self._rows[0] if self._rows else None

    def scalar_one(self) -> Any:
        assert len(self._rows) == 1, self._rows
        return self._rows[0]

    def scalar(self) -> Any:
        return self.scalar_one_or_none()

    def scalars(self) -> _Result:
        return self

    def all(self) -> list[Any]:
        return list(self._rows)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._rows)


class FakeDB:
    """Just enough of AsyncSession for the mock interview service."""

    def __init__(self) -> None:
        self.rows: dict[type, list[Any]] = {}
        self.commits = 0

    def seed(self, *objs: Any) -> None:
        for obj in objs:
            self.add(obj)

    def add(self, obj: Any) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        now = datetime.now(UTC) + timedelta(microseconds=len(self.rows.get(type(obj), [])))
        for attr in ("started_at", "created_at"):
            if hasattr(type(obj), attr) and getattr(obj, attr, None) is None:
                setattr(obj, attr, now)
        if isinstance(obj, InterviewSession) and obj.status is None:
            obj.status = InterviewStatus.in_progress
        self.rows.setdefault(type(obj), []).append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def refresh(self, _obj: Any) -> None:
        return None

    async def execute(self, stmt: Any, *_args: Any, **_kwargs: Any) -> _Result:
        desc = stmt.column_descriptions[0]
        entity = desc["entity"]
        if isinstance(desc["expr"], sql_count):
            table = stmt.get_final_froms()[0]
            model = next(m for m in self.rows if m.__table__.name == table.name)
            return _Result([sum(1 for o in self.rows[model] if _matches(o, stmt.whereclause))])
        if desc["expr"] is not entity:
            return _Result([])  # column projections (lesson context) are best-effort
        rows = [o for o in self.rows.get(entity, []) if _matches(o, stmt.whereclause)]
        for clause in reversed(stmt._order_by_clauses):
            if isinstance(clause, UnaryExpression) and clause.modifier is operators.desc_op:
                rows.sort(key=lambda o, k=clause.element.key: getattr(o, k), reverse=True)
            elif hasattr(clause, "key"):
                rows.sort(key=lambda o, k=clause.key: getattr(o, k))
        limit = stmt._limit
        return _Result(rows[:limit] if limit is not None else rows)


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _llm_reply(payload: dict[str, Any] | str) -> SimpleNamespace:
    body = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=body)],
        usage=SimpleNamespace(input_tokens=10, output_tokens=10),
    )


GOOD = {
    "score": 8,
    "strengths": ["Clear restatement"],
    "gaps": ["Missed scale"],
    "suggestion": "State n.",
    "referenced_lesson_slugs": ["two-pointers"],
}


class Ledger:
    """Fake credit gate: same 402 contract as ai_gate.spend_credits."""

    def __init__(self) -> None:
        self.charges: list[str] = []
        self.refunds: list[str] = []

    async def charge(self, _db: Any, user: Any, feature: str, reference: str | None = None):
        cost = ai_gate.AI_FEATURE_COSTS[feature]
        if user.credits_remaining < cost:
            raise HTTPException(status_code=402, detail={"error": "insufficient_credits"})
        user.credits_remaining -= cost
        self.charges.append(feature)
        return ai_gate.CreditCharge(
            user_id=user.id, action=ai_gate._FEATURE_ACTION, cost=cost, reference_id=reference
        )

    async def refund(self, _db: Any, charge: ai_gate.CreditCharge) -> None:
        self.refunds.append(charge.reference_id or "")
        for user in (_owner, _intruder):
            if user.id == charge.user_id:
                user.credits_remaining += charge.cost


_owner = make_user(email="owner@test.local")
_intruder = make_user(email="intruder@test.local")


@pytest.fixture
def env(monkeypatch) -> Iterator[SimpleNamespace]:
    limiter.reset()
    _owner.credits_remaining = 10
    _intruder.credits_remaining = 10
    db = FakeDB()
    tracks = {
        slug: LearningTrack(
            id=uuid.uuid4(), slug=slug, title=slug, description="d", is_active=True, order=i
        )
        for i, slug in enumerate(["swe-coding-patterns", "swe-system-design", "swe-behavioral"])
    }
    db.seed(*tracks.values())
    problems = {
        slug: PracticeProblem(
            id=uuid.uuid4(),
            track_id=track.id,
            title=f"{slug} problem",
            description="Solve it.",
            difficulty=DifficultyLevel.easy,
            category="c",
            is_free=True,
        )
        for slug, track in tracks.items()
    }
    db.seed(*problems.values())

    ledger = Ledger()
    monkeypatch.setattr(interview_service, "charge_ai_feature", ledger.charge)
    monkeypatch.setattr(interview_service, "refund_credits", ledger.refund)
    monkeypatch.setattr(interview_service, "track_anthropic_usage", AsyncMock())
    llm = SimpleNamespace(messages=SimpleNamespace(create=AsyncMock(return_value=_llm_reply(GOOD))))
    monkeypatch.setattr(interview_service, "anthropic_client", lambda: llm)

    state = SimpleNamespace(user=_owner)
    app.dependency_overrides[get_current_user] = lambda: state.user
    app.dependency_overrides[get_db] = lambda: db
    yield SimpleNamespace(
        db=db, tracks=tracks, problems=problems, ledger=ledger, llm=llm, state=state
    )
    app.dependency_overrides.clear()
    limiter.reset()


async def _start(client, env, slug: str = "swe-coding-patterns") -> dict:
    resp = await client.post(
        "/mock-interview/sessions", json={"problem_id": str(env.problems[slug].id)}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _submit(client, session_id: str, phase: str, answer: str = "My answer here"):
    return await client.post(
        f"/mock-interview/sessions/{session_id}/phases/{phase}/submit", json={"answer": answer}
    )


# ── Tests ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("slug", ["swe-coding-patterns", "swe-system-design", "swe-behavioral"])
async def test_create_session_starts_at_the_tracks_first_phase(client, env, slug) -> None:
    session = await _start(client, env, slug)
    keys = [p.key for p in phases_for_track(slug)]
    assert session["status"] == "in_progress"
    assert session["track_slug"] == slug
    assert [p["key"] for p in session["phases"]] == keys
    assert session["current_phase_key"] == keys[0]
    assert session["answers"] == [] and session["final_report"] is None
    assert env.ledger.charges == []


async def test_create_session_unknown_problem_is_404(client, env) -> None:
    resp = await client.post("/mock-interview/sessions", json={"problem_id": str(uuid.uuid4())})
    assert resp.status_code == 404


async def test_create_session_without_a_problem_is_422(client, env) -> None:
    assert (await client.post("/mock-interview/sessions", json={})).status_code == 422


async def test_failed_grading_refunds_and_stores_nothing(client, env) -> None:
    session = await _start(client, env)
    env.llm.messages.create.side_effect = RuntimeError("provider down")
    resp = await _submit(client, session["id"], "clarify")
    assert resp.status_code == 503
    assert "not charged" in resp.json()["detail"]
    assert env.ledger.charges == ["mock_interview_grade"] and len(env.ledger.refunds) == 1
    assert _owner.credits_remaining == 10
    assert env.db.rows.get(InterviewPhaseAnswer, []) == []


async def test_unparseable_grading_output_refunds_and_stores_nothing(client, env) -> None:
    session = await _start(client, env)
    env.llm.messages.create.return_value = _llm_reply("Sorry, I cannot grade that.")
    resp = await _submit(client, session["id"], "clarify")
    assert resp.status_code == 503
    assert _owner.credits_remaining == 10
    assert env.db.rows.get(InterviewPhaseAnswer, []) == []


async def test_out_of_range_scores_are_clamped(client, env) -> None:
    session = await _start(client, env)
    env.llm.messages.create.return_value = _llm_reply({**GOOD, "score": 14})
    assert (await _submit(client, session["id"], "clarify")).json()["score"] == 10
    env.llm.messages.create.return_value = _llm_reply({**GOOD, "score": -3})
    assert (await _submit(client, session["id"], "approach")).json()["score"] == 1


async def test_track_cards_count_every_problem_not_just_the_sample(client, env) -> None:
    track = env.tracks["swe-coding-patterns"]
    env.db.seed(
        *(
            PracticeProblem(
                track_id=track.id,
                title=f"extra {i}",
                description="d",
                difficulty=DifficultyLevel.easy,
                category="c",
                is_free=True,
            )
            for i in range(11)
        )
    )
    resp = await client.get("/mock-interview/tracks")
    assert resp.status_code == 200
    cards = {c["slug"]: c for c in resp.json()}
    assert cards["swe-coding-patterns"]["problem_count"] == 12
    assert len(cards["swe-coding-patterns"]["sample_problem_titles"]) == 6
    assert cards["swe-system-design"]["problem_count"] == 1


async def test_submit_charges_stores_and_advances_only_on_a_passing_score(client, env) -> None:
    session = await _start(client, env)
    sid = session["id"]
    keys = [p.key for p in phases_for_track("swe-coding-patterns")]

    env.llm.messages.create.return_value = _llm_reply({**GOOD, "score": 4})
    low = await _submit(client, sid, keys[0], "first try")
    assert low.status_code == 200 and low.json()["score"] == 4
    assert (await client.get(f"/mock-interview/sessions/{sid}")).json()[
        "current_phase_key"
    ] == keys[0]

    env.llm.messages.create.return_value = _llm_reply(GOOD)
    retry = await _submit(client, sid, keys[0], "better answer")
    assert retry.json()["id"] == low.json()["id"]
    reopened = (await client.get(f"/mock-interview/sessions/{sid}")).json()
    assert reopened["current_phase_key"] == keys[1]
    assert [(a["phase_key"], a["user_answer"], a["score"]) for a in reopened["answers"]] == [
        (keys[0], "better answer", 8)
    ]
    assert env.ledger.charges == ["mock_interview_grade"] * 2 and env.ledger.refunds == []
    assert _owner.credits_remaining == 8


async def test_submit_unknown_phase_is_400_and_free(client, env) -> None:
    session = await _start(client, env)
    assert (await _submit(client, session["id"], "nope")).status_code == 400
    assert env.ledger.charges == [] and env.llm.messages.create.await_count == 0


async def test_out_of_credits_is_402_without_calling_the_llm(client, env) -> None:
    session = await _start(client, env)
    _owner.credits_remaining = 0
    resp = await _submit(client, session["id"], "clarify")
    assert resp.status_code == 402
    assert env.llm.messages.create.await_count == 0
    assert env.db.rows.get(InterviewPhaseAnswer, []) == []
    ask = await client.post(f"/mock-interview/sessions/{session['id']}/ask", json={"message": "n?"})
    assert ask.status_code == 402


async def test_ask_charges_and_refunds_with_a_fallback_on_failure(client, env) -> None:
    session = await _start(client, env)
    url = f"/mock-interview/sessions/{session['id']}/ask"
    env.llm.messages.create.return_value = _llm_reply("Assume n fits in memory.")
    ok = await client.post(url, json={"message": "How large is n?", "phase_key": "clarify"})
    assert ok.status_code == 200 and ok.json()["reply"] == "Assume n fits in memory."
    env.llm.messages.create.side_effect = RuntimeError("provider down")
    failed = await client.post(url, json={"message": "Again?"})
    assert failed.status_code == 200 and "trouble responding" in failed.json()["reply"]
    assert env.ledger.charges == ["mock_interview_ask"] * 2 and len(env.ledger.refunds) == 1
    assert _owner.credits_remaining == 9


async def test_complete_builds_the_report_and_reopens_from_history(client, env) -> None:
    first = await _start(client, env)
    second = await _start(client, env, "swe-behavioral")
    sid = first["id"]
    env.llm.messages.create.return_value = _llm_reply({**GOOD, "score": 9})
    await _submit(client, sid, "clarify")
    env.llm.messages.create.return_value = _llm_reply({**GOOD, "score": 6, "gaps": ["Edge"]})
    await _submit(client, sid, "approach")

    done = await client.post(f"/mock-interview/sessions/{sid}/complete")
    assert done.status_code == 200
    body = done.json()
    report = body["final_report"]
    assert body["status"] == "completed" and body["completed_at"]
    assert report["per_phase_scores"] == {"clarify": 9, "approach": 6}
    assert report["overall_score"] == 7 and report["completed_phases"] == 2
    assert report["total_phases"] == len(phases_for_track("swe-coding-patterns"))
    assert report["recommended_lessons"] == ["two-pointers"]
    assert "Edge" in report["next_steps"]

    history = (await client.get("/mock-interview/sessions")).json()
    assert [s["id"] for s in history] == [second["id"], sid]
    assert history[1]["status"] == "completed" and len(history[1]["answers"]) == 2
    reopened = (await client.get(f"/mock-interview/sessions/{sid}")).json()
    assert reopened["final_report"] == report


async def test_finished_sessions_reject_new_answers_and_questions_without_charging(
    client, env
) -> None:
    session = await _start(client, env)
    sid = session["id"]
    await _submit(client, sid, "clarify")
    report = (await client.post(f"/mock-interview/sessions/{sid}/complete")).json()["final_report"]
    charged = list(env.ledger.charges)

    assert (await _submit(client, sid, "approach")).status_code == 409
    ask = await client.post(f"/mock-interview/sessions/{sid}/ask", json={"message": "Hint?"})
    assert ask.status_code == 409
    assert env.ledger.charges == charged
    assert (await client.get(f"/mock-interview/sessions/{sid}")).json()["final_report"] == report


async def test_other_users_cannot_read_or_act_on_a_session(client, env) -> None:
    session = await _start(client, env)
    sid = session["id"]
    env.state.user = _intruder
    assert (await client.get(f"/mock-interview/sessions/{sid}")).status_code == 403
    assert (await _submit(client, sid, "clarify")).status_code == 403
    ask = await client.post(f"/mock-interview/sessions/{sid}/ask", json={"message": "hi"})
    assert ask.status_code == 403
    assert (await client.post(f"/mock-interview/sessions/{sid}/complete")).status_code == 403
    assert (await client.get("/mock-interview/sessions")).json() == []
    assert env.ledger.charges == [] and env.llm.messages.create.await_count == 0
    missing = uuid.uuid4()
    assert (await client.get(f"/mock-interview/sessions/{missing}")).status_code == 404


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("phases/clarify/submit", {"answer": ""}),
        ("phases/clarify/submit", {"answer": "x" * 20001}),
        ("ask", {"message": ""}),
        ("ask", {"message": "x" * 2001}),
    ],
)
async def test_empty_or_oversized_input_is_rejected_before_charging(
    client, env, path, body
) -> None:
    session = await _start(client, env)
    resp = await client.post(f"/mock-interview/sessions/{session['id']}/{path}", json=body)
    assert resp.status_code == 422
    assert env.ledger.charges == [] and env.llm.messages.create.await_count == 0
