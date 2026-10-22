"""Advisor Finder scoring and the Lab Fit Card, offline (httpx.MockTransport, no database)."""

from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.services.research import advisors, scoring
from app.services.scholar import openalex

from .fixtures.research.scholar_mock import Router, install, load, param

TODAY = date(2026, 10, 17)
TADALVEL = load("openalex_authors_batch.json")["results"][0]
UIUC = "https://openalex.org/I157725225"


def _author(aid: str, name: str, inst: str, country: str, years: dict[int, int], **extra) -> dict:
    return {
        "id": f"https://openalex.org/{aid}",
        "display_name": name,
        "orcid": extra.get("orcid"),
        "last_known_institutions": [
            {
                "id": extra.get("inst_id", "https://openalex.org/I1"),
                "display_name": inst,
                "country_code": country,
            }
        ],
        "summary_stats": {"h_index": extra.get("h_index", 20)},
        "works_count": extra.get("works_count", sum(years.values())),
        "cited_by_count": 100,
        "counts_by_year": [{"year": y, "works_count": n} for y, n in years.items()],
        "topics": [],
    }


MID_CAREER = {2012: 4, 2018: 6, 2024: 8, 2025: 9, 2026: 5}
AUTHORS = [
    TADALVEL,
    _author("A100000001", "Waosra Zabexsa", "University of Michigan", "US", MID_CAREER),
    _author(
        "A100000002", "Waosra Zabexsa", "University of Utah", "US", {2008: 3, 2024: 3, 2025: 2}
    ),
    _author("A100000003", "Junior Person", "University of Utah", "US", {2024: 6, 2025: 9, 2026: 4}),
    _author("A100000004", "Abroad Person", "Tsinghua University", "CN", MID_CAREER),
]
GROUPS = {
    "meta": {"count": 5},
    "group_by": [
        {
            "key": "https://openalex.org/A9000000025",
            "key_display_name": "Haphibex Tadalvel",
            "count": 64,
        },
        {
            "key": "https://openalex.org/A100000003",
            "key_display_name": "Junior Person",
            "count": 18,
        },
        {
            "key": "https://openalex.org/A100000001",
            "key_display_name": "Waosra Zabexsa",
            "count": 15,
        },
        {
            "key": "https://openalex.org/A100000002",
            "key_display_name": "Waosra Zabexsa",
            "count": 4,
        },
        {
            "key": "https://openalex.org/A100000004",
            "key_display_name": "Abroad Person",
            "count": 30,
        },
    ],
}
ORCID_UIUC = {
    "affiliation-group": [
        {
            "summaries": [
                {
                    "employment-summary": {
                        "organization": {"name": "University of Illinois Urbana-Champaign"},
                        "role-title": "Professor",
                        "start-date": {"year": {"value": "2019"}},
                        "end-date": None,
                    }
                }
            ]
        }
    ]
}


def search_router() -> Router:
    def authors(request: httpx.Request) -> httpx.Response:
        wanted = param(request, "filter").removeprefix("openalex_id:").split("|")
        rows = [a for a in AUTHORS if openalex.short_id(a["id"]) in wanted]
        return httpx.Response(200, json={"results": rows})

    def nsf(request: httpx.Request) -> httpx.Response:
        if param(request, "pdPIName") == "Haphibex Tadalvel":
            return httpx.Response(200, json=load("nsf_awards.json"))
        return httpx.Response(200, json={"response": {"award": []}})

    return (
        Router()
        .add("api.openalex.org", "/works", GROUPS)
        .add("api.openalex.org", "/authors", authors)
        .add("api.nsf.gov", "/services/v1/awards.json", nsf)
        .add("api.reporter.nih.gov", "/v2/projects/search", {"results": []})
        .add("pub.orcid.org", "/v3.0/0000-0009-0000-0154/employments", ORCID_UIUC)
    )


# ── Scoring ──────────────────────────────────────────────────────────────────


def test_weights_match_the_spec() -> None:
    assert scoring.WEIGHTS == {
        "topic_fit": 0.40,
        "recent_activity": 0.20,
        "active_grant": 0.15,
        "shortlist": 0.10,
        "career_stage": 0.10,
        "orcid_verified": 0.05,
    }
    assert sum(scoring.WEIGHTS.values()) == pytest.approx(1.0)


def test_score_is_the_weighted_sum() -> None:
    c = scoring.Components(
        topic_fit=0.5,
        recent_activity=1.0,
        active_grant=1.0,
        shortlist=0.0,
        career_stage=1.0,
        orcid_verified=0.0,
    )
    assert scoring.score(c) == pytest.approx(0.4 * 0.5 + 0.2 + 0.15 + 0.1)
    ones = scoring.Components(1, 1, 1, 1, 1, 1)
    assert scoring.score(ones) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("topic", "recent", "expected"), [(0, 10, 0.0), (5, 20, 0.25), (30, 20, 1.0), (3, 0, 1.0)]
)
def test_topic_fit_is_recent_topic_share(topic, recent, expected) -> None:
    assert scoring.topic_fit(topic, recent) == expected


def test_recent_activity_saturates() -> None:
    assert scoring.recent_activity(10) == 0.5
    assert scoring.recent_activity(80) == 1.0


@pytest.mark.parametrize(
    ("first", "earlier", "stage", "trainee"),
    [
        (2004, False, "established", False),
        (2015, False, "early", False),
        (2015, True, "established", False),
        (2023, False, "early", True),
        (None, False, "unknown", False),
    ],
)
def test_career_stage_proxy(first, earlier, stage, trainee) -> None:
    assert scoring.career_stage(first, earlier, 2026) == stage
    assert scoring.likely_trainee(first, earlier, 2026) is trainee


def test_career_preference_match() -> None:
    assert scoring.career_match("any", "established") == 1.0
    assert scoring.career_match("early", "early") == 1.0
    assert scoring.career_match("early", "established") == 0.0


def test_build_candidates_keeps_same_name_authors_apart() -> None:
    profiles = [p for p in (openalex.parse_author(a) for a in AUTHORS) if p]
    groups = [
        (openalex.short_id(g["key"]), g["key_display_name"], g["count"]) for g in GROUPS["group_by"]
    ]
    out = advisors.build_candidates(
        groups, profiles, countries=["US"], shortlist=["University of Utah"], this_year=2026
    )
    ids = [c.profile.openalex_id for c in out]
    assert ids == ["A9000000025", "A100000001", "A100000002"]
    utah = out[2]
    assert utah.on_shortlist and not out[1].on_shortlist
    assert utah.stage == "established" and out[1].stage == "early"


# ── Advisor search end to end ────────────────────────────────────────────────


async def test_search_ranks_with_sources_and_evidence(monkeypatch) -> None:
    router = install(monkeypatch, search_router())
    result = await advisors.search_advisors(
        None,  # type: ignore[arg-type]
        topic_ids=["T11273"],
        countries=["US"],
        shortlist=[],
        pref="any",
        today=TODAY,
    )
    assert result["weights"] == scoring.WEIGHTS and result["notes"] == []
    cands = result["candidates"]
    assert [c["display_name"] for c in cands] == [
        "Haphibex Tadalvel",
        "Waosra Zabexsa",
        "Waosra Zabexsa",
    ]
    assert len({c["openalex_id"] for c in cands}) == 3
    tong = cands[0]
    assert tong["components"]["active_grant"] == 1.0
    assert tong["components"]["orcid_verified"] == 1.0
    assert tong["score"] == pytest.approx(
        sum(scoring.WEIGHTS[k] * v for k, v in tong["components"].items()), abs=1e-4
    )
    assert cands[1]["components"]["active_grant"] == 0.0 and cands[1]["checks"]["grants"]
    for c in cands:
        assert all(f["source_url"].startswith("https://") for f in c["facts"])
        assert [e["key"] for e in c["evidence_checklist"]] == [
            "lab_page",
            "prospective_students",
            "student_coauthors",
        ]
    text = json.dumps(result).lower()
    assert "taking students" not in text and "accepting" not in text
    assert {"api.openalex.org", "api.nsf.gov", "api.reporter.nih.gov", "pub.orcid.org"} <= (
        router.hosts()
    )


async def test_search_reports_unavailable_sources(monkeypatch) -> None:
    install(monkeypatch, Router().add("api.openalex.org", "/works", 503))
    result = await advisors.search_advisors(
        None,  # type: ignore[arg-type]
        topic_ids=["T11273"],
        countries=[],
        shortlist=[],
        pref="any",
        today=TODAY,
    )
    assert result["candidates"] == [] and result["openalex_unavailable"]
    assert result["notes"] == [{"source": "openalex", "reason": "HTTP 503"}]


# ── Lab Fit Card ─────────────────────────────────────────────────────────────


def _work(wid: str, doi: str | None, coauthors: list[tuple[str, str]], year: int) -> dict:
    authorships = [
        {
            "author": {
                "id": "https://openalex.org/A9000000025",
                "display_name": "Haphibex Tadalvel",
            },
            "institutions": [{"id": UIUC, "display_name": "UIUC"}],
        }
    ]
    for aid, name in coauthors:
        authorships.append(
            {
                "author": {"id": f"https://openalex.org/{aid}", "display_name": name},
                "institutions": [{"id": UIUC, "display_name": "UIUC"}],
            }
        )
    return {
        "id": f"https://openalex.org/{wid}",
        "doi": f"https://doi.org/{doi}" if doi else None,
        "display_name": f"Work {wid}",
        "publication_year": year,
        "type": "article",
        "primary_location": {"source": {"id": "https://openalex.org/S1", "display_name": "KDD"}},
        "authorships": authorships,
        "abstract_inverted_index": {"Graphs": [0], "matter": [1]},
        "locations": [{"landing_page_url": f"https://arxiv.org/abs/2401.0000{wid[-1]}"}],
    }


def card_router() -> Router:
    works = {
        "results": [
            _work("W1", "10.1/w1", [("A300000001", "Student One")], 2026),
            _work(
                "W2",
                "10.1/w2",
                [("A300000001", "Student One"), ("A300000002", "Senior Peer")],
                2025,
            ),
            _work("W3", None, [("A300000002", "Senior Peer")], 2025),
        ]
    }
    coauthors = {
        "results": [
            _author("A300000001", "Student One", "UIUC", "US", {2023: 2, 2025: 3}, inst_id=UIUC),
            _author("A300000002", "Senior Peer", "UIUC", "US", MID_CAREER, inst_id=UIUC),
        ]
    }
    s2_paper = {
        "paperId": "p1",
        "title": "Work W1",
        "year": 2026,
        "externalIds": {"DOI": "10.1/w1"},
        "authors": [
            {"authorId": "1712345", "name": "Haphibex Tadalvel"},
            {"authorId": "9", "name": "Student One"},
        ],
    }
    s2_author = {
        "authorId": "1712345",
        "name": "Haphibex Tadalvel",
        "url": "https://www.semanticscholar.org/author/1712345",
        "externalIds": {"DBLP": ["Haphibex Tadalvel"]},
    }
    return (
        Router()
        .add("api.openalex.org", "/authors/A9000000025", TADALVEL)
        .add("api.openalex.org", "/authors", coauthors)
        .add("api.openalex.org", "/works", works)
        .add("api.nsf.gov", "/services/v1/awards.json", load("nsf_awards.json"))
        .add("api.reporter.nih.gov", "/v2/projects/search", {"results": []})
        .add("pub.orcid.org", "/v3.0/", ORCID_UIUC)
        .add("api.semanticscholar.org", "/graph/v1/paper/DOI:10.1/w1", s2_paper)
        .add("api.semanticscholar.org", "/graph/v1/author/1712345", s2_author)
    )


async def test_lab_card_assembles_cited_evidence(monkeypatch) -> None:
    install(monkeypatch, card_router())
    card = await advisors.lab_card(None, "A9000000025", TODAY)  # type: ignore[arg-type]
    assert card["institutions"][0]["name"] == "University of Illinois Urbana-Champaign"
    assert [w["title"] for w in card["works"]] == ["Work W1", "Work W2", "Work W3"]
    assert card["works"][0]["url"] == "https://doi.org/10.1/w1"
    assert [s["display_name"] for s in card["likely_students"]] == ["Student One"]
    assert len(card["grants"]) == 4 and card["grants_checked"]
    assert card["orcid_employments"][0]["current"]
    h_index = next(m for m in card["metrics"] if m["label"] == "h_index")
    assert h_index == {
        "label": "h_index",
        "value": "63",
        "source_url": "https://openalex.org/A9000000025",
    }
    links = card["links"]
    assert links["semantic_scholar"] == "https://www.semanticscholar.org/author/1712345"
    assert links["dblp"] == ["https://dblp.org/search?q=Haphibex+Tadalvel"]
    assert links["arxiv"][0].startswith("https://arxiv.org/abs/")
    assert links["orcid"] == "https://orcid.org/0000-0009-0000-0154"
    assert card["notes"] == []


async def test_lab_card_unknown_author_is_404(monkeypatch) -> None:
    install(monkeypatch, Router())
    with pytest.raises(Exception) as exc:
        await advisors.lab_card(None, "A1234567", TODAY)  # type: ignore[arg-type]
    assert getattr(exc.value, "status_code", None) == 404


async def test_semantic_scholar_link_needs_a_single_name_match(monkeypatch) -> None:
    router = card_router()
    router.routes.insert(
        0,
        (
            "api.semanticscholar.org",
            "/graph/v1/paper/DOI:10.1/w1",
            None,
            {
                "paperId": "p1",
                "title": "Work W1",
                "authors": [
                    {"authorId": "1", "name": "H. Tadalvel"},
                    {"authorId": "2", "name": "Haphibex Tadalvel"},
                ],
            },
        ),
    )
    install(monkeypatch, router)
    from app.services.scholar.http import ScholarFetcher

    profile = openalex.parse_author(TADALVEL)
    assert profile is not None
    async with ScholarFetcher(None) as f:
        works = await openalex.recent_works(f, "A9000000025")
        assert await advisors.semantic_scholar_link(f, profile, works[:1]) is None


# ── Lab summary (LLM mocked) ─────────────────────────────────────────────────


def _llm(text: str) -> MagicMock:
    block = MagicMock(type="text")
    block.text = text
    client = MagicMock()
    client.messages.create = AsyncMock(return_value=MagicMock(content=[block]))
    return client


async def test_lab_summary_charges_and_cites_used_works(monkeypatch) -> None:
    install(monkeypatch, card_router())
    charge = MagicMock(cost=2)
    monkeypatch.setattr(advisors.ai_gate, "ensure_ai_allowed", AsyncMock())
    charge_mock = AsyncMock(return_value=charge)
    monkeypatch.setattr(advisors.ai_gate, "charge_ai_feature", charge_mock)
    monkeypatch.setattr(advisors.ai_gate, "track_anthropic_usage", AsyncMock())
    refund = AsyncMock()
    monkeypatch.setattr(advisors.ai_gate, "refund_credits", refund)
    client = _llm(
        '{"summary": "Nhóm nghiên cứu về đồ thị \u2014 rõ ràng.", "questions": ["A?", "B?", "C?"],'
        ' "papers_used": [2, 9]}'
    )
    monkeypatch.setattr(advisors, "anthropic_client", lambda: client)
    user = MagicMock()
    out = await advisors.lab_summary(None, user, "A9000000025", "vi", TODAY)  # type: ignore[arg-type]
    charge_mock.assert_awaited_once_with(None, user, "lab_summary", "A9000000025")
    refund.assert_not_awaited()
    assert out["questions"] == ["A?", "B?", "C?"] and out["credits_charged"] == 2
    assert "\u2014" not in out["summary"]
    assert [w["title"] for w in out["cited_works"]] == ["Work W2"]
    prompt = client.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "Vietnamese" in prompt and "[1] Work W1" in prompt


async def test_lab_summary_refunds_on_bad_output(monkeypatch) -> None:
    install(monkeypatch, card_router())
    charge = MagicMock(cost=2)
    monkeypatch.setattr(advisors.ai_gate, "ensure_ai_allowed", AsyncMock())
    monkeypatch.setattr(advisors.ai_gate, "charge_ai_feature", AsyncMock(return_value=charge))
    monkeypatch.setattr(advisors.ai_gate, "track_anthropic_usage", AsyncMock())
    refund = AsyncMock()
    monkeypatch.setattr(advisors.ai_gate, "refund_credits", refund)
    monkeypatch.setattr(advisors, "anthropic_client", lambda: _llm('{"summary": "x"}'))
    with pytest.raises(Exception) as exc:
        await advisors.lab_summary(None, MagicMock(), "A9000000025", "en", TODAY)  # type: ignore[arg-type]
    assert getattr(exc.value, "status_code", None) == 503
    refund.assert_awaited_once_with(None, charge)
