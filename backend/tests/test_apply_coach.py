"""SOP coach: output validator, rule checks, faculty-fit signal, consent, free trial and credits."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException

from app.models.applications import AuthorshipEvent, DocumentVersion
from app.models.consent import ConsentPurpose
from app.models.credit_transaction import CreditTransaction
from app.services import ai_gate
from app.services.applications import coach, faculty
from app.services.applications.coach import (
    CRITERION_QUESTIONS,
    MAX_SUGGESTION_WORDS,
    rule_comments,
    validate_coach_output,
)
from app.services.applications.faculty import extract_professor_names, fit_status
from app.services.applications.text import count_words, split_sentences
from app.services.scholar.openalex import AuthorHit

from .test_apply_support import grant_consent, make_env, teardown_env

SOP = (
    "Since I was a child, I have loved computers. "
    "I joined Dr. Tacoros's lab in 2023 and built a graph model for traffic data. "
    "I hope to work with Professor Javencor Smith at Example University."
)


def _hit(name: str, *institutions: str) -> AuthorHit:
    return AuthorHit(
        openalex_id="A1",
        display_name=name,
        institutions=tuple(institutions),
        orcid=None,
        source_url="https://openalex.org/A1",
    )


# ── Text helpers ─────────────────────────────────────────────────────────────


def test_sentences_carry_offsets_and_skip_title_abbreviations() -> None:
    sentences = split_sentences(SOP)
    assert len(sentences) == 3
    for s in sentences:
        assert SOP[s.start : s.end] == s.text
    assert sentences[1].text.startswith("I joined Dr. Tacoros's lab")
    assert [s.text for s in split_sentences("One.\n\nTwo words")] == ["One.", "Two words"]
    assert count_words("  a b\nc ") == 3


# ── Validator ────────────────────────────────────────────────────────────────


def test_validator_turns_long_suggestions_into_questions_and_drops_extra_keys() -> None:
    sentences = split_sentences(SOP)
    long_text = " ".join(["word"] * (MAX_SUGGESTION_WORDS + 1))
    data = {
        "model_answer": "I have always been fascinated by...",
        "rewritten_essay": "Full text",
        "comments": [
            {"sentence": 1, "criterion": "Cliche", "kind": "comment", "text": long_text},
            {
                "sentence": 2,
                "criterion": "research",
                "text": long_text,
                "question": "What did you personally build?",
            },
            {"sentence": 99, "criterion": "fit", "text": "Name a paper.", "rewrite": "x"},
        ],
        "rubric": [{"criterion": "fit", "level": "excellent", "note": long_text, "score": 9}],
        "questions": ["Why this lab?", long_text + "?", "Not a question"],
    }
    out = validate_coach_output(data, sentences, SOP)
    assert set(out) == {"comments", "rubric", "questions"}
    first, second, third = out["comments"]
    assert first["kind"] == "question" and first["text"] == CRITERION_QUESTIONS["cliche"]
    assert first["code"] == "question.cliche"
    assert first["anchor"] == {
        "start": sentences[0].start,
        "end": sentences[0].end,
        "quote": sentences[0].text,
    }
    assert second["text"] == "What did you personally build?" and second["kind"] == "question"
    assert second["criterion"] == "research_experience"
    assert third["sentence_index"] is None and third["anchor"] is None
    assert set(third) == {
        "sentence_index",
        "anchor",
        "criterion",
        "kind",
        "text",
        "code",
        "vars",
        "source",
    }
    assert out["rubric"] == [
        {
            "criterion": "fit",
            "level": "developing",
            "note": CRITERION_QUESTIONS["fit"],
            "code": "question.fit",
        }
    ]
    assert out["questions"] == ["Why this lab?"]
    for comment in out["comments"]:
        assert count_words(comment["text"]) <= MAX_SUGGESTION_WORDS


@pytest.mark.parametrize(
    "text",
    [
        'Instead write: "My research on traffic graphs taught me to model uncertainty."',
        "Rewrite this to focus on your role.",
        'Try "Working in Dr. Tacoros\'s lab, I designed a model for traffic forecasting."',
    ],
)
def test_validator_never_returns_rewritten_text(text: str) -> None:
    out = validate_coach_output(
        {"comments": [{"sentence": 2, "criterion": "specificity", "text": text}]},
        split_sentences(SOP),
        SOP,
    )
    comment = out["comments"][0]
    assert comment["kind"] == "question"
    assert comment["text"] == CRITERION_QUESTIONS["specificity"]


def test_validator_keeps_quotes_of_the_students_own_words() -> None:
    text = 'You wrote "built a graph model for traffic data" but not your part.'
    out = validate_coach_output(
        {"comments": [{"sentence": 2, "criterion": "research", "text": text}]},
        split_sentences(SOP),
        SOP,
    )
    assert out["comments"][0]["text"] == text and out["comments"][0]["kind"] == "comment"


@pytest.mark.parametrize("data", [{}, {"comments": []}, "not json", {"comments": [{"text": ""}]}])
def test_validator_rejects_empty_output(data: Any) -> None:
    with pytest.raises(ValueError):
        validate_coach_output(data, split_sentences(SOP), SOP)


def test_rule_comments_flag_cliches_and_word_limit() -> None:
    sentences = split_sentences(
        "I was born in Hanoi. This prestigious university is my dream school. "
        "I am a hard-working team player."
    )
    codes = [c["code"] for c in rule_comments(sentences, 40, 20)]
    assert "cliche.autobiographical_opening" in codes
    assert "cliche.ranking_praise" in codes and "cliche.vague_passion" in codes
    assert "cliche.generic_traits" in codes
    assert codes[-1] == "over_limit"
    childhood = rule_comments(split_sentences(SOP), 10, None)
    assert [c["code"] for c in childhood] == ["cliche.childhood_opening"]


# ── Faculty-fit signal ───────────────────────────────────────────────────────


def test_professor_names_from_titles_and_the_users_list() -> None:
    names = extract_professor_names(SOP, ["Javencor Smith", "Minh Nadalno"])
    assert names == ["Tacoros", "Javencor Smith", "Minh Nadalno"]
    assert extract_professor_names("Prof. J. Labexcor, and Professor of Physics.", []) == [
        "J. Labexcor"
    ]


def test_fit_status_never_claims_a_move() -> None:
    assert fit_status([], "Example University") == "not_found"
    assert (
        fit_status([_hit("Javencor Smith", "The Example University")], "Example University")
        == "listed_at_target"
    )
    assert fit_status([_hit("Javencor Smith", "Other College")], "Example University") == (
        "check_official_page"
    )


@pytest.mark.parametrize("error", [NotImplementedError(), httpx.ConnectError("offline")])
async def test_faculty_lookup_degrades_when_unavailable(monkeypatch, error) -> None:
    from .test_apply_support import FakeDB

    async def _fail(_db, _name, *, limit=5):
        raise error

    monkeypatch.setattr(faculty, "find_authors_by_name", _fail)
    results = await faculty.check_faculty_fit(FakeDB(), ["Javencor Smith"], "Example University")
    assert results == [
        {
            "name": "Javencor Smith",
            "institution": "Example University",
            "status": "could_not_check",
            "candidates": [],
        }
    ]
    no_target = await faculty.check_faculty_fit(FakeDB(), ["Javencor Smith"], None)
    assert no_target[0]["status"] == "no_target_program"


# ── Endpoint: consent, free trial, credits ───────────────────────────────────

GOOD_REPLY = {
    "comments": [
        {"sentence": 2, "criterion": "research", "text": "What was your own contribution?"}
    ],
    "rubric": [{"criterion": "fit", "level": "developing", "note": "Name recent papers."}],
    "questions": ["Why this lab now?"],
    "model_answer": "should never be returned",
}


def _reply(payload: Any) -> SimpleNamespace:
    body = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=body)],
        usage=SimpleNamespace(input_tokens=1, output_tokens=1),
    )


class Ledger:
    def __init__(self) -> None:
        self.charges: list[str] = []
        self.refunds: list[str] = []
        self.allowed = 0

    async def charge(self, _db, user, feature, reference=None):
        cost = ai_gate.AI_FEATURE_COSTS[feature]
        if user.credits_remaining < cost:
            raise HTTPException(status_code=402, detail={"error": "insufficient_credits"})
        user.credits_remaining -= cost
        self.charges.append(feature)
        return ai_gate.CreditCharge(
            user_id=user.id, action=ai_gate._FEATURE_ACTION, cost=cost, reference_id=reference
        )

    async def refund(self, _db, charge):
        self.refunds.append(charge.reference_id or "")

    async def allow(self, _db, _user, provider="anthropic"):
        self.allowed += 1


@pytest.fixture
def env(monkeypatch):
    env = make_env(monkeypatch)
    env.ledger = Ledger()
    monkeypatch.setattr(ai_gate, "charge_ai_feature", env.ledger.charge)
    monkeypatch.setattr(ai_gate, "refund_credits", env.ledger.refund)
    monkeypatch.setattr(ai_gate, "ensure_ai_allowed", env.ledger.allow)
    monkeypatch.setattr(ai_gate, "track_anthropic_usage", AsyncMock())
    env.llm = SimpleNamespace(
        messages=SimpleNamespace(create=AsyncMock(return_value=_reply(GOOD_REPLY)))
    )
    monkeypatch.setattr(coach, "anthropic_client", lambda: env.llm)
    env.lookups = []

    async def _find(_db, name, *, limit=5):
        env.lookups.append(name)
        return [_hit(name, "Other College")]

    monkeypatch.setattr(faculty, "find_authors_by_name", _find)
    yield env
    teardown_env()


async def _document(client, env, body: str = SOP) -> dict:
    doc = (
        await client.post(
            "/apply/documents",
            json={"kind": "sop", "program_id": str(env.catalog.program.id), "word_limit": 20},
        )
    ).json()
    await client.post(f"/apply/documents/{doc['id']}/versions", json={"body": body})
    return doc


async def test_coach_requires_document_feedback_consent(client, env) -> None:
    doc = await _document(client, env)
    resp = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert resp.status_code == 403
    assert resp.json()["detail"] == "ai_document_feedback_consent_required"
    assert env.llm.messages.create.await_count == 0
    assert env.ledger.charges == [] and env.ledger.allowed == 0
    grant_consent(env.db, env.owner, ConsentPurpose.ai_processing)
    again = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert again.status_code == 403


async def test_first_pass_is_free_then_charged(client, env) -> None:
    grant_consent(env.db, env.owner, ConsentPurpose.ai_document_feedback)
    status = (await client.get("/apply/coach/status")).json()
    assert status == {"consented": True, "free_trial_available": True, "cost": 5}
    doc = await _document(client, env)

    first = await client.post(
        f"/apply/documents/{doc['id']}/coach", json={"professor_names": ["Minh Nadalno"]}
    )
    assert first.status_code == 200, first.text
    result = first.json()
    assert result["free_trial"] is True and result["credits_charged"] == 0
    assert env.ledger.allowed == 1 and env.ledger.charges == []
    assert "model_answer" not in json.dumps(result)
    assert [c["code"] for c in result["comments"] if c["source"] == "rule"] == [
        "cliche.childhood_opening",
        "over_limit",
    ]
    fit = {f["name"]: f for f in result["faculty_fit"]}
    assert set(fit) == {"Tacoros", "Javencor Smith", "Minh Nadalno"}
    assert all(f["status"] == "check_official_page" for f in fit.values())
    assert fit["Javencor Smith"]["institution"] == "Example University"
    assert "left" not in json.dumps(result["faculty_fit"]).lower()

    version = env.db.all(DocumentVersion)[0]
    assert version.coach_feedback["version_id"] == result["version_id"]
    assert version.coach_rubric_version == coach.RUBRIC_VERSION
    assert [e.actor for e in env.db.all(AuthorshipEvent)][-1] == "ai_feedback_viewed"
    assert [t.reference_id for t in env.db.all(CreditTransaction)] == [coach.TRIAL_REFERENCE]

    assert (await client.get("/apply/coach/status")).json()["free_trial_available"] is False
    second = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert second.status_code == 200
    assert second.json()["free_trial"] is False and second.json()["credits_charged"] == 5
    assert env.ledger.charges == ["sop_coach"]
    assert env.owner.credits_remaining == 5


async def test_trial_survives_document_deletion(client, env) -> None:
    grant_consent(env.db, env.owner, ConsentPurpose.ai_document_feedback)
    doc = await _document(client, env)
    assert (await client.post(f"/apply/documents/{doc['id']}/coach", json={})).status_code == 200
    assert (await client.delete(f"/apply/documents/{doc['id']}")).status_code == 204
    fresh = await _document(client, env)
    resp = await client.post(f"/apply/documents/{fresh['id']}/coach", json={})
    assert resp.json()["free_trial"] is False and env.ledger.charges == ["sop_coach"]


async def test_failed_paid_pass_refunds_and_failed_trial_keeps_the_trial(client, env) -> None:
    grant_consent(env.db, env.owner, ConsentPurpose.ai_document_feedback)
    doc = await _document(client, env)
    env.llm.messages.create.return_value = _reply("Sorry, I cannot help.")
    trial = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert trial.status_code == 503 and "not charged" in trial.json()["detail"]
    assert env.db.all(CreditTransaction) == []
    assert env.db.all(DocumentVersion)[0].coach_feedback is None

    env.db.add(
        CreditTransaction(
            user_id=env.owner.id,
            delta=0,
            action="suggest_content",
            reference_id=coach.TRIAL_REFERENCE,
        )
    )
    env.llm.messages.create.side_effect = RuntimeError("provider down")
    paid = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert paid.status_code == 503
    assert env.ledger.charges == ["sop_coach"] and len(env.ledger.refunds) == 1


async def test_out_of_credits_is_402_before_the_model(client, env) -> None:
    grant_consent(env.db, env.owner, ConsentPurpose.ai_document_feedback)
    env.db.add(
        CreditTransaction(
            user_id=env.owner.id,
            delta=0,
            action="suggest_content",
            reference_id=coach.TRIAL_REFERENCE,
        )
    )
    env.owner.credits_remaining = 2
    doc = await _document(client, env)
    resp = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert resp.status_code == 402
    assert env.llm.messages.create.await_count == 0 and env.lookups == []


async def test_other_users_trial_marker_does_not_count(client, env) -> None:
    grant_consent(env.db, env.owner, ConsentPurpose.ai_document_feedback)
    env.db.add(
        CreditTransaction(
            user_id=env.intruder.id,
            delta=0,
            action="suggest_content",
            reference_id=coach.TRIAL_REFERENCE,
        )
    )
    doc = await _document(client, env)
    resp = await client.post(f"/apply/documents/{doc['id']}/coach", json={})
    assert resp.json()["free_trial"] is True


async def test_cv_and_empty_versions_are_not_coached(client, env) -> None:
    grant_consent(env.db, env.owner, ConsentPurpose.ai_document_feedback)
    doc = await _document(client, env, body="   ")
    assert (await client.post(f"/apply/documents/{doc['id']}/coach", json={})).status_code == 422
    no_version = (await client.post("/apply/documents", json={"kind": "sop"})).json()
    resp = await client.post(f"/apply/documents/{no_version['id']}/coach", json={})
    assert resp.status_code == 404
