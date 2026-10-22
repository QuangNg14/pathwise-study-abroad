"""Tailored mock interview: plan parsing, charging and refunds, and the API surface. DB-free."""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.services import ai_gate, tailored_mock

from .conftest import make_user

JD = "Software Engineer, Payments. You will build APIs in Python and Go. " * 3


def _db(resume=None) -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = resume
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    return db


@pytest.fixture
def gate(monkeypatch):
    user = make_user()
    charge = ai_gate.CreditCharge(
        user_id=user.id, action=ai_gate._FEATURE_ACTION, cost=2, reference_id="x"
    )
    charge_mock = AsyncMock(return_value=charge)
    refund = AsyncMock()
    monkeypatch.setattr(ai_gate, "charge_ai_feature", charge_mock)
    monkeypatch.setattr(ai_gate, "refund_credits", refund)
    return user, charge_mock, refund


def test_parse_plan_normalizes_questions() -> None:
    data = {
        "role_title": "Software Engineer",
        "company": None,
        "focus_areas": ["APIs", "Go", "payments", "testing", "extra"],
        "questions": [
            {"kind": "Behavioral", "question": "Tell me about X.", "minutes": 30},
            {"kind": "weird", "question": "Why us?", "good_answer_covers": ["a"] * 9},
            {"kind": "technical", "question": "   "},
            {"kind": "technical", "question": "Design an API.", "minutes": "n/a"},
            {"kind": "motivation", "question": "One too many."},
        ],
    }
    plan = tailored_mock.parse_plan(data, count=3)
    assert [q.key for q in plan.questions] == ["q1", "q2", "q3"]
    assert [q.kind for q in plan.questions] == ["behavioral", "role_fit", "technical"]
    assert plan.questions[0].minutes == 10 and plan.questions[2].minutes == 4
    assert len(plan.questions[1].good_answer_covers) == 4
    assert plan.company is None and len(plan.focus_areas) == 4


def test_parse_plan_rejects_empty_output() -> None:
    with pytest.raises(ValueError):
        tailored_mock.parse_plan({"questions": []}, count=5)


async def test_unknown_resume_is_404_without_a_charge(gate) -> None:
    user, charge_mock, _ = gate
    with pytest.raises(HTTPException) as exc:
        await tailored_mock.generate_plan(_db(None), user, JD, uuid.uuid4(), 5)
    assert exc.value.status_code == 404
    charge_mock.assert_not_awaited()


async def test_plan_charges_and_returns_questions(gate, monkeypatch) -> None:
    user, charge_mock, refund = gate
    complete = AsyncMock(
        return_value={"role_title": "SWE", "questions": [{"kind": "technical", "question": "Q?"}]}
    )
    monkeypatch.setattr(tailored_mock, "_complete", complete)
    plan = await tailored_mock.generate_plan(_db(), user, JD, None, 5)
    assert plan.questions[0].question == "Q?"
    assert charge_mock.await_args.args[2] == "mock_interview_tailor"
    assert "(no resume provided)" in complete.await_args.args[1]
    refund.assert_not_awaited()


async def test_plan_failure_refunds_and_503s(gate, monkeypatch) -> None:
    user, _, refund = gate
    monkeypatch.setattr(tailored_mock, "_complete", AsyncMock(side_effect=RuntimeError("402")))
    with pytest.raises(HTTPException) as exc:
        await tailored_mock.generate_plan(_db(), user, JD, None, 5)
    assert exc.value.status_code == 503
    refund.assert_awaited_once()


async def test_grade_clamps_score(gate, monkeypatch) -> None:
    user, charge_mock, refund = gate
    monkeypatch.setattr(
        tailored_mock,
        "_complete",
        AsyncMock(
            return_value={"score": 14, "strengths": ["clear"], "gaps": [], "suggestion": "s"}
        ),
    )
    fb = await tailored_mock.grade_answer(
        _db(), user, job_description=JD, question="Q?", good_answer_covers=[], answer="A"
    )
    assert fb.score == 10 and fb.strengths == ["clear"]
    assert charge_mock.await_args.args[2] == "mock_interview_grade"
    refund.assert_not_awaited()


async def test_grade_without_score_refunds(gate, monkeypatch) -> None:
    user, _, refund = gate
    monkeypatch.setattr(tailored_mock, "_complete", AsyncMock(return_value={}))
    with pytest.raises(HTTPException) as exc:
        await tailored_mock.grade_answer(
            _db(), user, job_description=JD, question="Q?", good_answer_covers=[], answer="A"
        )
    assert exc.value.status_code == 503
    refund.assert_awaited_once()


async def test_tailored_requires_auth(client) -> None:
    resp = await client.post("/mock-interview/tailored", json={"job_description": JD})
    assert resp.status_code in (401, 403)


async def test_tailored_validates_body(client, override_user) -> None:
    override_user(make_user())
    resp = await client.post("/mock-interview/tailored", json={"job_description": "too short"})
    assert resp.status_code == 422
    resp = await client.post(
        "/mock-interview/tailored", json={"job_description": JD, "question_count": 20}
    )
    assert resp.status_code == 422
