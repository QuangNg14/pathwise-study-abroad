"""Scholarly API clients: parsing of recorded payloads, the Postgres TTL cache path, graceful
degradation and the people-finder identity rules. No network: httpx.MockTransport only."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy.dialects import postgresql

from app.config import get_settings
from app.services.scholar import crossref, grants, openalex, orcid, semantic_scholar
from app.services.scholar.facts import Fact
from app.services.scholar.http import (
    ScholarFetcher,
    SourceUnavailableError,
    cache_key,
    normalized_url,
    user_agent,
)
from app.services.scholar.resolve import Record, merge_score, names_match, same_person

from .fixtures.research.scholar_mock import Router, cache_db, install, load, param

TODAY = date(2026, 10, 17)


# ── OpenAlex ─────────────────────────────────────────────────────────────────


async def test_openalex_topics_search(monkeypatch) -> None:
    router = install(
        monkeypatch,
        Router().add("api.openalex.org", "/topics", load("openalex_topics_search.json")),
    )
    async with ScholarFetcher(None) as f:
        topics = await openalex.search_topics(f, "graph neural networks")
    assert topics[0].openalex_id == "T11273"
    assert topics[0].display_name == "Advanced Graph Neural Networks"
    assert topics[0].subfield == "Artificial Intelligence"
    assert topics[0].source_url == "https://openalex.org/T11273"
    assert param(router.calls[0], "search") == "graph neural networks"


async def test_openalex_group_by_author_for_topics(monkeypatch) -> None:
    router = install(
        monkeypatch,
        Router().add("api.openalex.org", "/works", load("openalex_works_group_by.json")),
    )
    async with ScholarFetcher(None) as f:
        rows = await openalex.top_authors_for_topics(f, ["T11273"], ["US"], 2024)
    assert rows[0] == ("A9000000017", "Pabexka S. Yu", 143)
    assert [r[2] for r in rows] == sorted((r[2] for r in rows), reverse=True)
    req = router.calls[0]
    assert param(req, "group_by") == "authorships.author.id"
    assert param(req, "filter") == (
        "topics.id:T11273,publication_year:>2023,authorships.institutions.country_code:US"
    )


async def test_openalex_authors_batch(monkeypatch) -> None:
    router = install(
        monkeypatch,
        Router().add("api.openalex.org", "/authors", load("openalex_authors_batch.json")),
    )
    async with ScholarFetcher(None) as f:
        profiles = await openalex.get_authors(f, ["A9000000025", "A9000000030"])
    tong = next(p for p in profiles if p.openalex_id == "A9000000025")
    assert tong.display_name == "Haphibex Tadalvel"
    assert tong.orcid == "0000-0009-0000-0154"
    assert tong.h_index == 63
    assert tong.institutions[0].name == "University of Illinois Urbana-Champaign"
    assert tong.institutions[0].country_code == "US"
    assert tong.first_year == 2004 and not tong.has_unlisted_earlier_works
    assert tong.works_since(2025) == 43 + 44
    assert param(router.calls[0], "filter") == "openalex_id:A9000000025|A9000000030"


async def test_openalex_recent_works_parse(monkeypatch) -> None:
    install(
        monkeypatch,
        Router().add("api.openalex.org", "/works", load("openalex_author_works.json")),
    )
    async with ScholarFetcher(None) as f:
        works = await openalex.recent_works(f, "A9000000025", limit=3)
    first = works[0]
    assert first.doi == "10.1145/3837123"
    assert first.url == "https://doi.org/10.1145/3837123"
    assert first.source_url.startswith("https://openalex.org/W")
    assert first.venue == "Proceedings of the ACM on Management of Data"
    assert first.abstract.startswith("Ranked retrieval over massive")
    assert first.authors[0].institution_ids


async def test_same_name_authors_stay_separate_hits(monkeypatch) -> None:
    install(
        monkeypatch,
        Router().add(
            "api.openalex.org", "/authors", load("openalex_authors_search_wei_zhang.json")
        ),
    )
    hits = await openalex.find_authors_by_name(None, "Waosra Zabexsa", limit=5)  # type: ignore[arg-type]
    ids = [h.openalex_id for h in hits]
    assert len(ids) == len(set(ids)) >= 3
    assert len({h.orcid for h in hits}) == len(hits)
    assert all(names_match(h.display_name, "Waosra Zabexsa") for h in hits)
    assert "Yatorlo\u2010Wei Zabexsa" not in {h.display_name for h in hits}
    assert all(h.source_url == f"https://openalex.org/{h.openalex_id}" for h in hits)


async def test_find_authors_by_name_degrades_to_empty(monkeypatch) -> None:
    install(monkeypatch, Router().add("api.openalex.org", "/authors", 429))
    assert await openalex.find_authors_by_name(None, "Waosra Zabexsa") == []  # type: ignore[arg-type]


async def test_openalex_api_key_is_sent_but_not_cached(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "openalex_api_key", "oa-secret")
    router = install(
        monkeypatch,
        Router().add("api.openalex.org", "/topics", load("openalex_topics_search.json")),
    )
    db = cache_db()
    async with ScholarFetcher(db) as f:
        await openalex.search_topics(f, "graphs")
    assert param(router.calls[0], "api_key") == "oa-secret"
    stored = db.execute.call_args_list[-1].args[0].compile(dialect=postgresql.dialect())
    assert "oa-secret" not in str(stored.params)


# ── Semantic Scholar, ORCID, Crossref ────────────────────────────────────────


async def test_semantic_scholar_match_and_key_header(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "semantic_scholar_api_key", "s2-secret")
    router = install(
        monkeypatch,
        Router().add(
            "api.semanticscholar.org",
            "/graph/v1/paper/search/match",
            load("s2_paper_search_match.json"),
        ),
    )
    async with ScholarFetcher(None) as f:
        paper = await semantic_scholar.paper_search_match(f, "Attention is all you need")
    assert paper is not None
    assert paper.title == "Attention is All you Need" and paper.year == 2017
    assert paper.arxiv_id == "1706.03762" and not paper.is_preprint
    assert len(paper.authors) == 8
    assert router.calls[0].headers["x-api-key"] == "s2-secret"


async def test_semantic_scholar_author_papers_newest_first(monkeypatch) -> None:
    install(
        monkeypatch,
        Router().add("api.semanticscholar.org", "/graph/v1/author/", load("s2_author_papers.json")),
    )
    async with ScholarFetcher(None) as f:
        papers = await semantic_scholar.author_papers(f, "90000031", since_year=2025, limit=3)
    assert 0 < len(papers) <= 3
    dates = [str(p.publication_date or p.year) for p in papers]
    assert dates == sorted(dates, reverse=True)
    assert all(p.year is None or p.year >= 2025 for p in papers)


async def test_orcid_employments(monkeypatch) -> None:
    router = install(
        monkeypatch, Router().add("pub.orcid.org", "/v3.0/", load("orcid_employments.json"))
    )
    async with ScholarFetcher(None) as f:
        jobs = await orcid.employments(f, "0000-0002-1825-0097")
    assert jobs[0].organization == "Wesleyan University"
    assert jobs[0].role_title == "Professor" and jobs[0].current
    assert jobs[0].source_url == "https://orcid.org/0000-0002-1825-0097"
    assert router.calls[0].url.path == "/v3.0/0000-0002-1825-0097/employments"


async def test_crossref_work_and_retraction(monkeypatch) -> None:
    def by_doi(request: httpx.Request) -> httpx.Response:
        name = (
            "crossref_work_retracted.json"
            if "11096" in request.url.path
            else "crossref_work_nature14539.json"
        )
        return httpx.Response(200, json=load(name))

    router = install(monkeypatch, Router().add("api.crossref.org", "/works/", by_doi))
    async with ScholarFetcher(None) as f:
        ok = await crossref.work_by_doi(f, "10.1038/nature14539")
        bad = await crossref.work_by_doi(f, "10.1016/s0140-6736(97)11096-0")
    assert ok is not None and not ok.retracted
    assert ok.years == (2015,) and ok.venue == "Nature"
    assert [a.family for a in ok.authors] == ["Lavencor", "Baosven", "Hamello"]
    assert bad is not None and bad.retracted
    assert bad.retraction_doi == "10.1016/s0140-6736(10)60175-4"
    assert param(router.calls[0], "mailto") == get_settings().crossref_mailto


async def test_crossref_bibliographic(monkeypatch) -> None:
    router = install(
        monkeypatch, Router().add("api.crossref.org", "/works", load("crossref_bibliographic.json"))
    )
    async with ScholarFetcher(None) as f:
        works = await crossref.query_bibliographic(f, "Lavencor 2015 Deep learning Nature")
    assert works[0].doi == "10.1038/nature14539"
    assert param(router.calls[0], "query.bibliographic") == "Lavencor 2015 Deep learning Nature"


@pytest.mark.parametrize(
    ("text", "doi"),
    [
        ("doi:10.1038/NATURE14539.", "10.1038/nature14539"),
        ("(https://doi.org/10.1016/S0140-6736(97)11096-0)", "10.1016/s0140-6736(97)11096-0"),
        ("no identifier here", None),
    ],
)
def test_normalize_doi(text, doi) -> None:
    assert crossref.normalize_doi(text) == doi


# ── Grants ───────────────────────────────────────────────────────────────────


async def test_nsf_awards_matched_by_name_and_institution(monkeypatch) -> None:
    router = install(
        monkeypatch,
        Router().add("api.nsf.gov", "/services/v1/awards.json", load("nsf_awards.json")),
    )
    async with ScholarFetcher(None) as f:
        found = await grants.nsf_awards(f, "Haphibex", "Tadalvel")
    assert param(router.calls[0], "pdPIName") == "Haphibex Tadalvel"
    active = grants.grants_for(
        found, "Haphibex Tadalvel", ["University of Illinois Urbana-Champaign"], TODAY
    )
    assert {g.award_id for g in active} == {"2433308", "2416070", "2324770", "2134079"}
    assert all(g.source_url.startswith("https://www.nsf.gov/awardsearch/") for g in active)
    assert grants.grants_for(found, "Haphibex Tadalvel", ["Stanford University"], TODAY) == []


async def test_nsf_contact_details_never_reach_the_cache(monkeypatch) -> None:
    payload = load("nsf_awards.json")
    payload["response"]["award"][0]["piEmail"] = "pi@example.edu"
    payload["response"]["award"][0]["poPhone"] = "5550100"
    install(monkeypatch, Router().add("api.nsf.gov", "/services/v1/awards.json", payload))
    db = cache_db()
    async with ScholarFetcher(db) as f:
        found = await grants.nsf_awards(f, "Haphibex", "Tadalvel")
    assert found
    stored = db.execute.call_args_list[-1].args[0].compile(dialect=postgresql.dialect())
    assert "pi@example.edu" not in str(stored.params) and "5550100" not in str(stored.params)


async def test_nih_projects_same_name_elsewhere_not_counted(monkeypatch) -> None:
    router = install(
        monkeypatch,
        Router().add("api.reporter.nih.gov", "/v2/projects/search", load("nih_projects.json")),
    )
    async with ScholarFetcher(None) as f:
        found = await grants.nih_projects(f, "Dafenlun", "Kadalri")
    body = router.calls[0].read()
    assert b'"pi_names"' in body and router.calls[0].method == "POST"
    active = grants.grants_for(found, "Dafenlun Kadalri", ["Stanford University"], TODAY)
    assert [g.source_url for g in active] == ["https://reporter.nih.gov/project-details/11000001"]


# ── HTTP layer: cache and degradation ────────────────────────────────────────


async def test_rate_limited_source_is_recorded_not_raised(monkeypatch) -> None:
    install(monkeypatch, Router().add("api.openalex.org", "/topics", 429))
    async with ScholarFetcher(None) as f:
        topics = await f.attempt(openalex.search_topics(f, "graphs"), [])
        assert f.notes() == [{"source": "openalex", "reason": "rate limited"}]
    assert topics == []


async def test_timeout_is_retried_then_unavailable(monkeypatch) -> None:
    calls = []

    def slow(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("slow", request=request)

    install(monkeypatch, Router().add("pub.orcid.org", "/", slow))
    async with ScholarFetcher(None) as f:
        with pytest.raises(SourceUnavailableError):
            await orcid.employments(f, "0000-0002-1825-0097")
        assert f.unavailable == {"orcid": "timeout"}
    assert len(calls) == 2


async def test_fresh_cache_skips_the_network(monkeypatch) -> None:
    router = install(monkeypatch, Router())
    cached = (200, load("openalex_topics_search.json"), datetime.now(UTC) + timedelta(days=1))
    async with ScholarFetcher(cache_db(cached)) as f:
        topics = await openalex.search_topics(f, "graphs")
    assert topics and not router.calls


async def test_stale_cache_is_served_when_rate_limited(monkeypatch) -> None:
    install(monkeypatch, Router().add("api.openalex.org", "/topics", 429))
    stale = (200, load("openalex_topics_search.json"), datetime.now(UTC) - timedelta(days=1))
    async with ScholarFetcher(cache_db(stale)) as f:
        topics = await openalex.search_topics(f, "graphs")
        assert not f.unavailable
    assert topics[0].openalex_id == "T11273"


async def test_cache_write_is_an_upsert_and_404_is_cached(monkeypatch) -> None:
    install(monkeypatch, Router())
    db = cache_db()
    async with ScholarFetcher(db) as f:
        assert await crossref.work_by_doi(f, "10.1234/missing") is None
    stmt = db.execute.call_args_list[-1].args[0]
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT (key) DO UPDATE" in sql
    assert stmt.compile(dialect=postgresql.dialect()).params["status"] == 404
    db.commit.assert_awaited()


def test_cache_key_normalizes_and_drops_credentials() -> None:
    a = normalized_url("https://API.openalex.org/works", {"b": 2, "a": 1, "api_key": "x"})
    b = normalized_url("https://api.openalex.org/works?a=1", {"b": 2, "mailto": "me@x.org"})
    assert a == b == "https://api.openalex.org/works?a=1&b=2"
    assert cache_key("openalex", a) != cache_key("crossref", a)
    assert len(cache_key("openalex", a)) == 64
    assert normalized_url("https://x.org/s", body={"q": 1}).endswith('#{"q":1}')


def test_user_agent_is_descriptive() -> None:
    assert user_agent().startswith("PathwisePrep/") and "mailto:" in user_agent()


# ── Identity rules and the citation invariant ────────────────────────────────


def test_same_name_is_never_enough() -> None:
    a = Record("openalex", "Waosra Zabexsa", orgs=("Tsinghua University",))
    b = Record("nsf", "Waosra Zabexsa", orgs=("University of Washington",))
    assert merge_score(a, b) == 0.2 and not same_person(a, b)


def test_name_plus_institution_links_across_sources_only() -> None:
    a = Record("openalex", "Dafenlun Kadalri", orgs=("Stanford University",))
    b = Record("nih", "Dafenlun Kadalri", orgs=("STANFORD UNIVERSITY",))
    assert same_person(a, b)
    assert not same_person(a, Record("openalex", "Dafenlun Kadalri", orgs=("Stanford University",)))


def test_conflicting_orcids_veto_and_shared_work_links() -> None:
    a = Record("openalex", "Ann Labexcor", orgs=("MIT",), orcid="0000-0009-0000-0015")
    b = Record("semantic_scholar", "Ann Labexcor", orgs=("MIT",), orcid="0000-0009-0000-0074")
    assert merge_score(a, b) == 0.0
    c = Record("openalex", "Ann Labexcor", dois=frozenset({"10.1/x"}))
    d = Record("semantic_scholar", "A. Labexcor", dois=frozenset({"10.1/x"}))
    assert same_person(c, d)


def test_fact_requires_a_source_url() -> None:
    with pytest.raises(ValueError):
        Fact("h_index", "12", "openalex.org/A1")
    with pytest.raises(ValueError):
        Fact("h_index", " ", "https://openalex.org/A1")
    assert Fact("h_index", "12", "https://openalex.org/A1").as_dict()["source_url"]
