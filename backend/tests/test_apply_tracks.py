"""Graduate interview tracks in the mock-interview catalog, and the recommender brief."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.config import get_settings
from app.models.applications import Recommender
from app.models.learning import DifficultyLevel, LearningTrack, PracticeProblem
from app.models.user import CareerTrack
from app.services import ai_gate
from app.services.applications import brief
from app.services.interview_phases import PHASES_BY_TRACK, phases_for_track

from .conftest import make_user
from .test_apply_coach import Ledger
from .test_apply_support import make_env, mentor_user, teardown_env
from .test_mock_interview_flows import FakeDB as MockFakeDB

GRAD_SLUGS = ("phd-faculty", "masters-admissions", "scholarship-panel")


def test_grad_tracks_have_their_own_phases() -> None:
    for slug in GRAD_SLUGS:
        phases = phases_for_track(slug)
        assert phases is PHASES_BY_TRACK[slug]
        assert len({p.key for p in phases}) == len(phases) >= 3
        assert all(p.rubric and p.instructions for p in phases)
    assert phases_for_track("phd-faculty")[0].key == "research_pitch"
    assert phases_for_track("swe-coding-patterns")[0].key == "clarify"


@pytest.fixture
def catalog(monkeypatch):
    from app.auth.clerk import get_current_user_optional
    from app.database import get_db
    from app.main import app

    db = MockFakeDB()
    tracks = {}
    for i, (slug, career) in enumerate(
        [
            ("swe-coding-patterns", CareerTrack.swe_data),
            ("finance-ib", CareerTrack.finance),
            ("ai-work-basics", CareerTrack.ai_work),
            ("undergrad-essays", CareerTrack.undergrad_admissions),
            ("phd-faculty", CareerTrack.grad_admissions),
        ]
    ):
        tracks[slug] = LearningTrack(
            id=uuid.uuid4(),
            slug=slug,
            title=slug,
            description="d",
            is_active=True,
            order=i,
            career_track=career,
        )
    db.seed(*tracks.values())
    db.seed(
        *(
            PracticeProblem(
                track_id=t.id,
                title=f"{slug} prompt",
                description="d",
                difficulty=DifficultyLevel.medium,
                category="c",
                is_free=True,
            )
            for slug, t in tracks.items()
        )
    )
    state = SimpleNamespace(user=None)
    app.dependency_overrides[get_current_user_optional] = lambda: state.user
    app.dependency_overrides[get_db] = lambda: db
    yield state
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("pillar", "who", "grad_visible"),
    [
        ("off", "anonymous", False),
        ("off", "mentor", False),
        ("staff", "anonymous", False),
        ("staff", "user", False),
        ("staff", "mentor", True),
        ("on", "anonymous", True),
        ("on", "user", True),
    ],
)
async def test_catalog_hides_course_tracks_and_gates_grad_tracks(
    client, catalog, monkeypatch, pillar, who, grad_visible
) -> None:
    monkeypatch.setattr(get_settings(), "feature_applications", pillar)
    catalog.user = {"anonymous": None, "user": make_user(), "mentor": mentor_user()}[who]
    resp = await client.get("/mock-interview/tracks")
    assert resp.status_code == 200
    slugs = [c["slug"] for c in resp.json()]
    expected = ["swe-coding-patterns", "finance-ib"] + (["phd-faculty"] if grad_visible else [])
    assert slugs == expected
    problems = await client.get("/mock-interview/tracks/phd-faculty/problems")
    assert problems.status_code == (200 if grad_visible else 404)
    for hidden in ("ai-work-basics", "undergrad-essays"):
        assert (await client.get(f"/mock-interview/tracks/{hidden}/problems")).status_code == 404
    assert (await client.get("/mock-interview/tracks/finance-ib/problems")).status_code == 200


def test_grad_track_card_minutes_come_from_the_new_phases() -> None:
    assert sum(p.minutes for p in phases_for_track("phd-faculty")) == 19


# ── Recommender brief ────────────────────────────────────────────────────────


def test_brief_validator_drops_letter_voice_and_renders_facts_only() -> None:
    content = brief.validate_brief(
        {
            "summary": "I want to study graph learning for public transport.",
            "highlights": [
                {"title": "Traffic model", "evidence": "Built the model in your course project."},
                {"title": "Letter", "evidence": "I highly recommend this student."},
                {"title": "", "evidence": "missing title"},
            ],
            "emphasis": ["My persistence on the data cleaning", "Dear Admissions Committee,"],
            "letter": "To whom it may concern",
        }
    )
    assert [h["title"] for h in content["highlights"]] == ["Traffic model"]
    assert content["emphasis"] == ["My persistence on the data cleaning"]
    md = brief.render_brief(
        content,
        programs=[("PhD in CS, Example University", None)],
        due_on=None,
        language="en",
    )
    assert "You write and submit the letter yourself" in md
    assert "deadline not on record" in md
    assert "i highly recommend" not in md.lower() and "dear" not in md.lower()
    vi = brief.render_brief(content, programs=[], due_on=None, language="vi")
    assert "Thầy cô tự viết" in vi


@pytest.mark.parametrize("data", [{}, {"summary": "Dear Sir, I recommend her."}, []])
def test_brief_validator_rejects_empty_or_letter_only_output(data: Any) -> None:
    with pytest.raises(ValueError):
        brief.validate_brief(data)


@pytest.fixture
def env(monkeypatch):
    env = make_env(monkeypatch)
    env.ledger = Ledger()
    monkeypatch.setattr(ai_gate, "charge_ai_feature", env.ledger.charge)
    monkeypatch.setattr(ai_gate, "refund_credits", env.ledger.refund)
    monkeypatch.setattr(ai_gate, "track_anthropic_usage", AsyncMock())
    reply = {
        "summary": "I am applying to PhD programs in graph learning.",
        "highlights": [{"title": "Course project", "evidence": "Top project in your class."}],
        "emphasis": ["Independent research"],
    }
    env.llm = SimpleNamespace(
        messages=SimpleNamespace(
            create=AsyncMock(
                return_value=SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=json.dumps(reply))],
                    usage=SimpleNamespace(input_tokens=1, output_tokens=1),
                )
            )
        )
    )
    monkeypatch.setattr(brief, "anthropic_client", lambda: env.llm)
    yield env
    teardown_env()


async def test_brief_endpoint_charges_and_stores_a_brief_not_a_letter(client, env) -> None:
    rec = (
        await client.post(
            "/apply/recommenders",
            json={
                "display_name": "Dr. Lan",
                "contact_email": "lan@uni.edu",
                "program_ids": [str(env.catalog.program.id)],
                "due_on": "2099-11-20",
            },
        )
    ).json()
    resp = await client.post(
        f"/apply/recommenders/{rec['id']}/brief",
        json={
            "achievements": "Top project in the graph course; RA for one year.",
            "language": "en",
        },
    )
    assert resp.status_code == 200, resp.text
    md = resp.json()["brief_md"]
    assert "PhD in Computer Science, Example University: 2099-12-01" in md
    assert "Please submit by 2099-11-20." in md
    assert env.ledger.charges == ["recommender_brief"]
    prompt = env.llm.messages.create.await_args.kwargs["messages"][0]["content"]
    assert "lan@uni.edu" not in prompt and "Dr. Lan" not in prompt


async def test_brief_failure_refunds_and_keeps_the_old_brief(client, env) -> None:
    rec = Recommender(
        user_id=env.owner.id, display_name="A", program_ids=[], status="planned", brief_md="old"
    )
    env.db.seed(rec)
    env.llm.messages.create.side_effect = RuntimeError("down")
    resp = await client.post(f"/apply/recommenders/{rec.id}/brief", json={"achievements": "x" * 30})
    assert resp.status_code == 503
    assert len(env.ledger.refunds) == 1 and rec.brief_md == "old"
    short = await client.post(f"/apply/recommenders/{rec.id}/brief", json={"achievements": "x"})
    assert short.status_code == 422
