"""Citation Checker: parsing, identify/validate rules, status precedence and the labeled set.

All provider calls go to recorded or labeled fixtures through httpx.MockTransport (no network).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import unquote

import httpx
import pytest

from app.services.research import citations
from app.services.research.citations import ParsedRef, parse_reference, pick_status
from app.services.scholar import crossref
from app.services.scholar.http import ScholarFetcher

from .fixtures.research.scholar_mock import Router, cache_db, install, load, param

LABELED = load("citation_labeled_set.json")
DEMO = load("citation_demo_regressions.json")


def _crossref_records() -> dict[str, dict[str, Any]]:
    records = {k.lower(): v for k, v in LABELED["crossref_records"].items()}
    for name in ("crossref_work_nature14539.json", "crossref_work_retracted.json"):
        message = load(name)["message"]
        records[message["DOI"].lower()] = message
    return records


def labeled_router(crossref_status: int | None = None) -> Router:
    records = _crossref_records()
    works = LABELED["openalex_works"]

    def crossref_doi(request: httpx.Request) -> httpx.Response:
        if crossref_status:
            return httpx.Response(crossref_status)
        doi = unquote(request.url.path.removeprefix("/works/")).lower()
        if doi in records:
            return httpx.Response(200, json={"status": "ok", "message": records[doi]})
        return httpx.Response(404, text="Resource not found.")

    def crossref_query(request: httpx.Request) -> httpx.Response:
        if crossref_status:
            return httpx.Response(crossref_status)
        query = param(request, "query.bibliographic").lower()
        route = next(r for r in LABELED["crossref_queries"] if r["contains"] in query)
        items = [records[d] for d in route["dois"]]
        return httpx.Response(200, json={"status": "ok", "message": {"items": items}})

    def openalex_doi(request: httpx.Request) -> httpx.Response:
        doi = unquote(request.url.path.removeprefix("/works/doi:")).lower()
        key = LABELED["openalex_dois"].get(doi)
        return httpx.Response(200, json=works[key]) if key else httpx.Response(404)

    def openalex_search(request: httpx.Request) -> httpx.Response:
        query = param(request, "search").lower()
        hits = [works[r["work"]] for r in LABELED["openalex_search"] if r["contains"] in query]
        return httpx.Response(200, json={"results": hits})

    def s2_match(request: httpx.Request) -> httpx.Response:
        query = param(request, "query").lower()
        for r in LABELED["s2_match"]:
            if r["contains"] in query:
                body = load(r["fixture"]) if "fixture" in r else {"data": [r["paper"]]}
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={"error": "Title match not found"})

    return (
        Router()
        .add("api.crossref.org", "/works/", crossref_doi)
        .add("api.crossref.org", "/works", crossref_query)
        .add("api.openalex.org", "/works/doi:", openalex_doi)
        .add("api.openalex.org", "/works", openalex_search)
        .add("api.semanticscholar.org", "/graph/v1/paper/search/match", s2_match)
    )


async def _check(text: str, fields: frozenset[str] = citations.ALL_FIELDS) -> dict[str, Any]:
    ref = parse_reference(1, text)
    async with ScholarFetcher(None) as f:
        return await citations.check_reference(f, ref, fields)


# ── Labeled regression set ───────────────────────────────────────────────────


def test_labeled_set_covers_every_status() -> None:
    expected = {c["expected"] for c in LABELED["cases"]}
    assert len(LABELED["cases"]) >= 20
    assert expected >= {*citations.STATUS_ORDER, "unresolved"}


@pytest.mark.parametrize("case", LABELED["cases"], ids=lambda c: c["label"])
async def test_labeled_reference(monkeypatch, case) -> None:
    install(monkeypatch, labeled_router())
    result = await _check(case["ref"])
    assert result["status"] == case["expected"], result
    wrong = {m["field"] for m in result["mismatches"]}
    assert set(case.get("fields", [])) <= wrong, result["mismatches"]
    if case["expected"] == "verified":
        assert not wrong
    if result["match"] is not None:
        assert result["match"]["source_url"].startswith("https://")
        assert result["apa"] and result["bibtex"].startswith("@")


async def test_labeled_set_gates(monkeypatch) -> None:
    """Spec 4.4 gate metrics on this set: not_found precision, retracted and mismatch recall."""
    install(monkeypatch, labeled_router())
    got = []
    for case in LABELED["cases"]:
        got.append((case["expected"], (await _check(case["ref"]))["status"]))
    predicted_nf = [e for e, g in got if g == "not_found"]
    assert predicted_nf and all(e == "not_found" for e in predicted_nf)
    assert all(g == "retracted" for e, g in got if e == "retracted")
    mismatches = [g for e, g in got if e == "metadata_mismatch"]
    assert sum(g == "metadata_mismatch" for g in mismatches) / len(mismatches) >= 0.9


async def test_mismatch_lists_each_wrong_field_with_the_corrected_value(monkeypatch) -> None:
    install(monkeypatch, labeled_router())
    result = await _check(
        "Lavencor, Y., Baosven, Y., & Hamello, G. (2016). Deep learning. Science, 521, 436-444."
    )
    assert result["status"] == "metadata_mismatch"
    fixes = {m["field"]: m["correct"] for m in result["mismatches"]}
    assert fixes == {"year": 2015, "venue": "Nature"}
    assert "(2015)" in result["apa"] and "https://doi.org/10.1038/nature14539" in result["apa"]
    assert "year = {2015}" in result["bibtex"] and "journal = {Nature}" in result["bibtex"]


async def test_retraction_links_the_notice(monkeypatch) -> None:
    install(monkeypatch, labeled_router())
    case = next(c for c in LABELED["cases"] if c["label"] == "retracted, Vancouver with DOI")
    result = await _check(case["ref"])
    assert result["status"] == "retracted"
    assert result["retraction"]["notice_doi"] == "10.1016/s0140-6736(10)60175-4"


async def test_not_found_needs_crossref_and_openalex_answers(monkeypatch) -> None:
    router = install(monkeypatch, labeled_router(crossref_status=503))
    fabricated = next(c for c in LABELED["cases"] if c["label"] == "fabricated, APA")
    async with ScholarFetcher(None) as f:
        result = await citations.check_reference(f, parse_reference(1, fabricated["ref"]))
        assert f.unavailable == {"crossref": "HTTP 503"}
    assert result["status"] == "unresolved" and result["reason"] == "source_unavailable"
    assert "api.crossref.org" in router.hosts()


# ── Status precedence ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ({"retracted", "not_found", "metadata_mismatch", "preprint_only"}, "retracted"),
        ({"retracted", "metadata_mismatch"}, "retracted"),
        ({"not_found", "metadata_mismatch", "preprint_only"}, "not_found"),
        ({"metadata_mismatch", "preprint_only"}, "metadata_mismatch"),
        ({"preprint_only"}, "preprint_only"),
        (set(), "verified"),
    ],
)
def test_status_precedence(flags, expected) -> None:
    assert pick_status(flags) == expected


# ── Parsing ──────────────────────────────────────────────────────────────────


def test_split_references_joins_wrapped_lines_and_strips_numbering() -> None:
    text = (
        "[1] He, K., Zabexsa, X., Ragarlun, S., & Sabrino, J. (2016). "
        "Deep residual learning for image\n"
        "    recognition. In Proceedings of the IEEE Conference on Computer Vision\n"
        "2. Lavencor, Y., Baosven, Y., & Hamello, G. (2015). Deep learning. Nature, 521, 436-444.\n"
        "\n"
        "Wagarzo AJ, Mavenlo SH. Ileal hyperplasia in children. Lancet. 1998;351:637-41.\n"
        "Oakafen H, Wamarno T. Stimulus-triggered fate conversion. Nature. 2014;505:641-7.\n"
    )
    refs = citations.split_references(text)
    assert len(refs) == 4
    assert refs[0].startswith("He, K.") and "recognition. In Proceedings" in refs[0]
    assert refs[1].startswith("Lavencor")


@pytest.mark.parametrize(
    ("raw", "title", "authors", "year", "venue"),
    [
        (
            'A. Vanora, N. Satorlo, and N. Paduncor, "Attention is all you need," in Advances in '
            "Neural Information Processing Systems, 2017, pp. 5998-6008.",
            "Attention is all you need",
            ["Vanora", "Satorlo", "Paduncor"],
            2017,
            "Advances in Neural Information Processing Systems",
        ),
        (
            "Lavencor, Y., Baosven, Y., & Hamello, G. (2015). Deep learning. Nature, 521(7553), "
            "436-444.",
            "Deep learning",
            ["Lavencor", "Baosven", "Hamello"],
            2015,
            "Nature",
        ),
        (
            "Oakafen H, Wamarno T, Sarimar Y. Stimulus-triggered fate conversion of somatic cells "
            "into pluripotency. Nature. 2014;505(7485):641-647.",
            "Stimulus-triggered fate conversion of somatic cells into pluripotency",
            ["Oakafen", "Wamarno", "Sarimar"],
            2014,
            "Nature",
        ),
        (
            'Vanora, Aatorphi, et al. "Attention Is All You Need." Advances in Neural Information '
            "Processing Systems, 2017.",
            "Attention Is All You Need",
            ["Vanora"],
            2017,
            "Advances in Neural Information Processing Systems",
        ),
    ],
)
def test_parse_reference_styles(raw, title, authors, year, venue) -> None:
    ref = parse_reference(1, raw)
    assert (ref.title, ref.authors, ref.year, ref.venue) == (title, authors, year, venue)
    assert not ref.needs_structure


def test_parse_identifiers() -> None:
    ref = parse_reference(1, "See (https://doi.org/10.1016/S0140-6736(97)11096-0).")
    assert ref.doi == "10.1016/s0140-6736(97)11096-0"
    assert parse_reference(1, "Dadunos et al. arXiv:1810.04805v2").arxiv_id == "1810.04805"
    arxiv_doi = parse_reference(1, "Kalunlun 2020 https://doi.org/10.48550/arXiv.2001.08361")
    assert arxiv_doi.arxiv_id == "2001.08361"


def test_identify_is_tolerant_but_validation_is_strict() -> None:
    ref = ParsedRef(
        index=1,
        raw="x",
        title="Mastering the game of Go with deep neural network and tree search",
        authors=["Sarifen", "Habrisa"],
        et_al=True,
        year=2016,
    )
    cand = citations.Candidate(
        source="crossref",
        title="Mastering the game of Go with deep neural networks and tree search",
        authors=(("Sarifen", "Damarri"), ("Habrisa", "Aarifen"), ("Magarcor", "Cafenven")),
        years=(2016,),
        venue="Nature",
        venue_aliases=(),
        doi="10.1038/nature16961",
        type="journal-article",
        is_preprint=False,
        retracted=False,
        retraction_doi=None,
        url="https://doi.org/10.1038/nature16961",
        source_url="https://api.crossref.org/works/10.1038/nature16961",
    )
    assert citations.identify(ref, cand)
    assert [m["field"] for m in citations.validate(ref, cand)] == ["title"]
    far = ParsedRef(index=2, raw="x", title="Deep learning", authors=["Sarifen"])
    assert not citations.identify(far, cand)


# ── Run, LLM structuring gate and limits ─────────────────────────────────────


def test_more_than_25_references_is_rejected() -> None:
    text = "\n".join(f"Author{i}, A. (2020). A real looking title number {i}." for i in range(26))
    with pytest.raises(Exception) as exc:
        citations.references_from_text(text)
    assert getattr(exc.value, "status_code", None) == 422


async def test_structuring_needs_ai_consent(monkeypatch) -> None:
    async def refuse(db, user):
        from fastapi import HTTPException

        raise HTTPException(403, "ai_consent_required")

    client = MagicMock()
    monkeypatch.setattr("app.services.research.citations.ai_gate.ensure_ai_allowed", refuse)
    monkeypatch.setattr("app.services.research.citations.anthropic_client", client)
    ref = parse_reference(1, "Nadalno 2019 slides from class lecture week three on transformers")
    assert await citations.structure_with_llm(MagicMock(), MagicMock(), [ref]) == 0
    client.assert_not_called()
    assert ref.title is None


async def test_structuring_only_copies_titles_present_in_the_reference(monkeypatch) -> None:
    monkeypatch.setattr("app.services.research.citations.ai_gate.ensure_ai_allowed", AsyncMock())
    monkeypatch.setattr(
        "app.services.research.citations.ai_gate.track_anthropic_usage", AsyncMock()
    )
    text_block = MagicMock(type="text")
    text_block.text = (
        '{"refs": [{"n": 1, "title": "Graph signal processing overview", "authors": ["Ortega"],'
        ' "year": 2018, "venue": "Proc IEEE"}, {"n": 2, "title": "An invented title",'
        ' "authors": [], "year": 2020, "venue": null}]}'
    )
    create = AsyncMock(return_value=MagicMock(content=[text_block]))
    client = MagicMock()
    client.messages.create = create
    monkeypatch.setattr("app.services.research.citations.anthropic_client", lambda: client)
    first = parse_reference(1, "Ortega A et al Graph signal processing overview Proc IEEE 2018")
    second = parse_reference(2, "Some lecture notes about graphs, 2020 edition")
    filled = await citations.structure_with_llm(MagicMock(), MagicMock(), [first, second])
    assert filled == 1
    assert first.title == "Graph signal processing overview" and first.parsed_by == "llm"
    assert second.title is None


async def test_run_check_summarizes_counts(monkeypatch) -> None:
    install(monkeypatch, labeled_router())
    monkeypatch.setattr(
        "app.services.research.citations.structure_with_llm", AsyncMock(return_value=0)
    )
    refs = citations.references_from_text(
        "\n".join(c["ref"] for c in LABELED["cases"] if c["expected"] != "unresolved")
    )
    results, summary = await citations.run_check(cache_db(), MagicMock(), refs)
    assert summary["total"] == len(results) == len(refs)
    assert sum(summary["counts"].values()) == len(results)
    assert summary["counts"]["retracted"] == 3 and summary["counts"]["not_found"] == 4


# ── Demo regressions (recorded live Crossref and OpenAlex payloads) ──────────

BERT_TITLE = "BERT: Pre-training of deep bidirectional transformers for language understanding"
BERT_AUTHORS = "Dadunos, J., Catorfen, M.-W., Labexcor, K., & Tavenbri, K. (2019)."
NAACL = DEMO["crossref_bert"]["container-title"][0]


def _candidate(**overrides: Any) -> citations.Candidate:
    fields: dict[str, Any] = {
        "source": "crossref",
        "title": "A title",
        "authors": (("Dakalun", "Javencor"),),
        "years": (2019,),
        "venue": None,
        "venue_aliases": (),
        "doi": None,
        "type": "journal-article",
        "is_preprint": False,
        "retracted": False,
        "retraction_doi": None,
        "url": "https://doi.org/10.1/x",
        "source_url": "https://api.crossref.org/works/10.1/x",
    }
    return citations.Candidate(**{**fields, **overrides})


def demo_router(s2_match: Any = 429) -> Router:
    """Crossref answers like the live API: an unknown select field fails the query with 400."""
    valid = set(DEMO["crossref_valid_selects"])
    records = {
        r["DOI"].lower(): r for r in (DEMO["crossref_bert"], DEMO["crossref_attention_repost"])
    }
    attention = DEMO["openalex_attention"]

    def crossref_doi(request: httpx.Request) -> httpx.Response:
        doi = unquote(request.url.path.removeprefix("/works/")).lower()
        if doi in records:
            return httpx.Response(200, json={"status": "ok", "message": records[doi]})
        return httpx.Response(404, text="Resource not found.")

    def crossref_query(request: httpx.Request) -> httpx.Response:
        if not set(param(request, "select").split(",")) <= valid:
            return httpx.Response(400, json=DEMO["crossref_select_error"])
        query = param(request, "query.bibliographic")
        items = DEMO["crossref_query_vaswani" if "Attention" in query else "crossref_query_tran"]
        return httpx.Response(200, json={"status": "ok", "message": {"items": items}})

    def openalex_doi(request: httpx.Request) -> httpx.Response:
        doi = unquote(request.url.path.removeprefix("/works/doi:")).lower()
        if doi == "10.48550/arxiv.1706.03762":
            return httpx.Response(200, json=attention)
        return httpx.Response(404)

    def openalex_search(request: httpx.Request) -> httpx.Response:
        if "attention" in param(request, "search").lower():
            return httpx.Response(200, json={"results": [attention]})
        return httpx.Response(200, json={"results": DEMO["openalex_search_tran"]})

    return (
        Router()
        .add("api.crossref.org", "/works/", crossref_doi)
        .add("api.crossref.org", "/works", crossref_query)
        .add("api.openalex.org", "/works/doi:", openalex_doi)
        .add("api.openalex.org", "/works", openalex_search)
        .add("api.semanticscholar.org", "/graph/v1/paper/search/match", s2_match)
    )


def test_crossref_select_only_names_fields_the_works_route_accepts() -> None:
    assert set(crossref.SELECT.split(",")) <= set(DEMO["crossref_valid_selects"])


async def test_fabricated_reference_is_not_found_once_crossref_answers(monkeypatch) -> None:
    router = install(monkeypatch, demo_router())
    ref = DEMO["refs"]["tran"]
    select = crossref.SELECT
    monkeypatch.setattr(crossref, "SELECT", select + ",subtype")
    async with ScholarFetcher(None) as f:
        before = await citations.check_reference(f, parse_reference(1, ref))
        assert f.unavailable["crossref"] == "HTTP 400"
    assert before["status"] == "unresolved" and before["reason"] == "source_unavailable"

    monkeypatch.setattr(crossref, "SELECT", select)
    async with ScholarFetcher(None) as f:
        result = await citations.check_reference(f, parse_reference(1, ref))
        assert f.unavailable == {"semantic_scholar": "rate limited"}
    assert result["status"] == "not_found" and result["match"] is None
    assert {"api.crossref.org", "api.openalex.org"} <= router.hosts()


@pytest.mark.parametrize(
    ("s2_match", "status"),
    [(429, "preprint_only"), (load("s2_paper_search_match.json"), "verified")],
    ids=["no published version", "NeurIPS version found"],
)
async def test_arxiv_id_resolves_to_the_arxiv_record_not_a_later_reposting(
    monkeypatch, s2_match, status
) -> None:
    router = install(monkeypatch, demo_router(s2_match))
    result = await _check(DEMO["refs"]["vaswani"])
    assert result["status"] == status, result
    assert result["mismatches"] == [] and result["retraction"] is None
    match = result["match"]
    assert match["year"] == 2017 and match["doi"] == "10.48550/arxiv.1706.03762"
    assert match["url"] == "https://arxiv.org/abs/1706.03762" and match["source"] == "openalex"
    assert "(2017)" in result["apa"]
    # The merged re-posting is only read for a retraction notice, never adopted.
    assert any("10.65215/2q58a426" in unquote(r.url.path) for r in router.calls)
    if status == "verified":
        assert result["notes"] == ["published_version_available"]
        published = result["published_version"]
        assert published["year"] == 2017
        assert published["venue"] == "Neural Information Processing Systems"
        assert "Neural Information Processing Systems." in result["apa"]
    else:
        assert result["published_version"] is None
        assert "https://doi.org/10.48550/arxiv.1706.03762" in result["apa"]


@pytest.mark.parametrize(
    ("cited", "status"),
    [
        (f"{BERT_TITLE}. NAACL-HLT.", "verified"),
        ("BERT: ... NAACL-HLT.", "verified"),
        (f"{BERT_TITLE}. In Proceedings of NAACL-HLT 2019, pp. 4171-4186.", "verified"),
        (f"{BERT_TITLE}. In Proceedings of NAACL.", "verified"),
        (f"{BERT_TITLE}. EMNLP.", "metadata_mismatch"),
        (f"{BERT_TITLE}. ACL.", "metadata_mismatch"),
    ],
)
async def test_venue_acronym_of_the_full_proceedings_name(monkeypatch, cited, status) -> None:
    install(monkeypatch, demo_router())
    result = await _check(f"{BERT_AUTHORS} {cited} https://doi.org/10.18653/v1/N19-1423")
    assert result["status"] == status, result
    if status == "metadata_mismatch":
        assert [m["field"] for m in result["mismatches"]] == ["venue"]
        assert result["mismatches"][0]["correct"] == NAACL


@pytest.mark.parametrize(
    ("cited", "venue", "same"),
    [
        ("NAACL-HLT", NAACL, True),
        (
            "EMNLP",
            "Proceedings of the 2019 Conference on Empirical Methods in Natural Language "
            "Processing and the 9th International Joint Conference on Natural Language Processing",
            True,
        ),
        (
            "ACL",
            "Proceedings of the 57th Annual Meeting of the Association for Computational "
            "Linguistics",
            True,
        ),
        ("NeurIPS", "Advances in Neural Information Processing Systems 30", True),
        ("NIPS", "Advances in Neural Information Processing Systems", True),
        ("ICML", "Proceedings of the 37th International Conference on Machine Learning", True),
        ("ICLR", "International Conference on Learning Representations", True),
        (
            "CVPR",
            "Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition",
            True,
        ),
        ("AAAI", "Proceedings of the AAAI Conference on Artificial Intelligence", True),
        (
            "IJCAI",
            "Proceedings of the Twenty-Eighth International Joint Conference on Artificial "
            "Intelligence",
            True,
        ),
        (
            "KDD",
            "Proceedings of the 25th ACM SIGKDD International Conference on Knowledge "
            "Discovery & Data Mining",
            True,
        ),
        ("WWW", "Proceedings of The Web Conference 2020", True),
        (
            "SIGIR",
            "Proceedings of the 43rd International ACM SIGIR Conference on Research and "
            "Development in Information Retrieval",
            True,
        ),
        (
            "CHI",
            "Proceedings of the 2019 CHI Conference on Human Factors in Computing Systems",
            True,
        ),
        ("International Conference on Learning Representations", "ICLR", True),
        ("ACL", NAACL, False),
        ("EMNLP", NAACL, False),
        ("ICML", "Advances in Neural Information Processing Systems", False),
        ("NeurIPS", "Proceedings of the 37th International Conference on Machine Learning", False),
        ("Nature", "2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)", False),
        ("ICML", "2019 International Conference on Machine Learning and Applications", False),
        (
            "CVPR",
            "2017 IEEE Conference on Computer Vision and Pattern Recognition Workshops (CVPRW)",
            False,
        ),
        ("KDD", "Data Mining and Knowledge Discovery", False),
        ("NeurIPS", "International Conference on Neural Information Processing", False),
        ("WWW", "World Wide Web", False),
        ("ICMLA", "2019 International Conference on Machine Learning and Applications", True),
        (
            "TPAMI",
            "IEEE Transactions on Pattern Analysis and Machine Intelligence",
            True,
        ),
        ("PNAS", "Proceedings of the National Academy of Sciences", True),
    ],
)
def test_venue_matches_standard_acronyms(cited, venue, same) -> None:
    ref = ParsedRef(index=1, raw=f"Dakalun, J. (2019). A title. {cited}.", venue=cited)
    assert citations.venue_matches(ref, _candidate(venue=venue)) is same


def test_venue_ids_decide_only_when_no_venue_is_written() -> None:
    nature = _candidate(
        title="A title", venue="Nature", issns=("0028-0836", "1476-4687"), venue_id="S137773608"
    )
    by_issn = parse_reference(1, "Dakalun, J. (2019). A title. eISSN 1476-4687.")
    by_source = parse_reference(1, "Dakalun, J. (2019). A title. https://openalex.org/S137773608")
    other_issn = parse_reference(1, "Dakalun, J. (2019). A title. ISSN 0036-8075.")
    named_other = parse_reference(1, "Dakalun, J. (2019). A title. Science. ISSN 1476-4687.")
    assert by_issn.venue is None and by_source.venue is None
    assert citations.validate(by_issn, nature) == []
    assert citations.validate(by_source, nature) == []
    assert citations.validate(other_issn, nature) == [
        {"field": "venue", "given": "0036-8075", "correct": "Nature"}
    ]
    assert citations.validate(named_other, nature) == [
        {"field": "venue", "given": "Science", "correct": "Nature"}
    ]
    # Page ranges look like ISSNs; only a labelled ISSN counts.
    pages = parse_reference(1, "Dakalun, J. (2019). A title. 1476-4687.")
    assert citations.validate(pages, nature) == []


def test_apa_ellipsis_keeps_the_last_author() -> None:
    ref = parse_reference(1, DEMO["refs"]["vaswani"])
    assert ref.authors == ["Vanora", "Satorlo", "Pabrivel"] and ref.tail_authors == 1
    assert (ref.arxiv_id, ref.year, ref.title) == ("1706.03762", 2017, "Attention is all you need")
    names = ["Vanora", "Satorlo", "Paduncor", "Uadalsa", "Jadunlo", "Gatenquil", "Kazoven"]
    full = _candidate(
        title="Attention Is All You Need",
        years=(2017,),
        authors=tuple((n, "") for n in [*names, "Pabrivel"]),
    )
    assert citations.validate(ref, full) == []
    wrong_last = replace(full, authors=tuple((n, "") for n in [*names, "Sutskever"]))
    assert [m["field"] for m in citations.validate(ref, wrong_last)] == ["authors"]
    trailing = parse_reference(1, "Vanora, A., Satorlo, N., . . . (2017). Attention is all.")
    assert trailing.et_al and trailing.tail_authors == 0


def test_apa_ellipsis_cannot_reuse_one_record_author_twice() -> None:
    ref = parse_reference(1, "Dakalun, J., . . . Dakalun, J. (2019). A study of things. Nature.")
    assert ref.authors == ["Dakalun", "Dakalun"] and ref.tail_authors == 1
    single = _candidate(
        title="A study of things", venue="Nature", authors=(("Dakalun", "Javencor"),)
    )
    assert [m["field"] for m in citations.validate(ref, single)] == ["authors"]
    pair = replace(single, authors=(("Dakalun", "Javencor"), ("Dakalun", "John")))
    assert citations.validate(ref, pair) == []


OAKAFEN = LABELED["crossref_records"]["10.1038/nature12968"]
OBOKATA_REF = (
    "Oakafen, H., Wamarno, T., & Sarimar, Y. (2014). Stimulus-triggered fate conversion of "
    "somatic cells into pluripotency. arXiv:1401.99999."
)


def retraction_router(merged: bool) -> Router:
    """An arXiv record that OpenAlex merged with a retracted journal article (``merged``), or a
    plain arXiv record whose published version Crossref finds by title."""
    arxiv_doi = "10.48550/arxiv.1401.99999"
    work = {
        "id": "https://openalex.org/W1",
        "doi": f"https://doi.org/{'10.1038/nature12968' if merged else arxiv_doi}",
        "display_name": OAKAFEN["title"][0],
        "publication_year": 2014,
        "type": "article" if merged else "preprint",
        "is_retracted": False,
        "primary_location": {"source": None},
        "authorships": [
            {"author": {"display_name": f"{a['given']} {a['family']}"}, "institutions": []}
            for a in OAKAFEN["author"][:3]
        ],
        "locations": [],
    }

    def crossref_doi(request: httpx.Request) -> httpx.Response:
        if unquote(request.url.path).lower() == "/works/10.1038/nature12968":
            return httpx.Response(200, json={"status": "ok", "message": OAKAFEN})
        return httpx.Response(404)

    def openalex_doi(request: httpx.Request) -> httpx.Response:
        if unquote(request.url.path).lower() == f"/works/doi:{arxiv_doi}":
            return httpx.Response(200, json=work)
        return httpx.Response(404)

    found = [] if merged else [OAKAFEN]
    return (
        Router()
        .add("api.crossref.org", "/works/", crossref_doi)
        .add("api.crossref.org", "/works", {"status": "ok", "message": {"items": found}})
        .add("api.openalex.org", "/works/doi:", openalex_doi)
        .add("api.openalex.org", "/works", {"results": []})
    )


@pytest.mark.parametrize("merged", [True, False], ids=["merged DOI", "published version"])
async def test_arxiv_reference_to_a_retracted_publication_is_retracted(monkeypatch, merged) -> None:
    install(monkeypatch, retraction_router(merged))
    result = await _check(OBOKATA_REF)
    assert result["status"] == "retracted", result
    assert result["match"]["doi"] == "10.48550/arxiv.1401.99999"
    assert result["retraction"] == {
        "notice_doi": "10.1038/nature13598",
        "url": "https://doi.org/10.1038/nature13598",
    }
    if not merged:
        assert result["published_version"]["doi"] == "10.1038/nature12968"


@pytest.mark.parametrize(
    ("arxiv_id", "year"),
    [
        ("1706.03762", 2017),
        ("2001.08361", 2020),
        ("hep-th/9901001", 1999),
        ("math.GT/0309136", 2003),
    ],
)
def test_arxiv_year_comes_from_the_id(arxiv_id, year) -> None:
    assert citations.arxiv_year(arxiv_id) == year
