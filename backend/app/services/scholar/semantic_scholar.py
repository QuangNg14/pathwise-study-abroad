"""Semantic Scholar Graph API client. Keyless calls share a small pool and 429 quickly; set
settings.semantic_scholar_api_key in production."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from app.config import get_settings
from app.services.scholar.http import TTL_RECORD, TTL_SEARCH, ScholarFetcher

SOURCE = "semantic_scholar"
API = "https://api.semanticscholar.org/graph/v1"
SITE = "https://www.semanticscholar.org"
PAPER_FIELDS = "title,year,venue,authors,externalIds,url,publicationTypes,abstract,publicationDate"
AUTHOR_FIELDS = "name,url,affiliations,homepage,externalIds"


def _headers() -> dict[str, str] | None:
    key = get_settings().semantic_scholar_api_key
    return {"x-api-key": key} if key else None


@dataclass(frozen=True)
class S2Author:
    author_id: str | None
    name: str


@dataclass(frozen=True)
class S2Paper:
    paper_id: str
    title: str
    year: int | None
    venue: str | None
    authors: tuple[S2Author, ...]
    doi: str | None
    arxiv_id: str | None
    abstract: str
    publication_date: str | None
    publication_types: tuple[str, ...]
    url: str
    source_url: str

    @property
    def is_preprint(self) -> bool:
        venue = (self.venue or "").lower()
        published = self.doi is not None and not self.doi.startswith("10.48550/")
        return bool(self.arxiv_id) and not published and (not venue or "arxiv" in venue)


@dataclass(frozen=True)
class S2AuthorProfile:
    author_id: str
    name: str
    affiliations: tuple[str, ...]
    homepage: str | None
    orcid: str | None
    dblp_names: tuple[str, ...]
    url: str


def parse_paper(p: dict[str, Any]) -> S2Paper | None:
    pid = p.get("paperId")
    title = " ".join(str(p.get("title") or "").split())
    if not pid or not title:
        return None
    ext = p.get("externalIds") or {}
    doi = str(ext["DOI"]).lower() if ext.get("DOI") else None
    page = str(p.get("url") or f"{SITE}/paper/{pid}")
    return S2Paper(
        paper_id=str(pid),
        title=title,
        year=p.get("year"),
        venue=p.get("venue") or None,
        authors=tuple(
            S2Author(author_id=a.get("authorId"), name=str(a.get("name") or ""))
            for a in p.get("authors") or []
        ),
        doi=doi,
        arxiv_id=ext.get("ArXiv"),
        abstract=str(p.get("abstract") or "")[:1500],
        publication_date=p.get("publicationDate"),
        publication_types=tuple(p.get("publicationTypes") or ()),
        url=f"https://doi.org/{doi}" if doi else page,
        source_url=page,
    )


async def paper_search_match(f: ScholarFetcher, title: str) -> S2Paper | None:
    """Best title match, or None (the endpoint answers 404 when nothing matches)."""
    data = await f.get_json(
        SOURCE,
        f"{API}/paper/search/match",
        params={"query": title[:300], "fields": PAPER_FIELDS},
        headers=_headers(),
        ttl=TTL_SEARCH,
    )
    rows = (data or {}).get("data") or []
    return parse_paper(rows[0]) if rows else None


async def paper_by_id(f: ScholarFetcher, paper_ref: str) -> S2Paper | None:
    """paper_ref is an S2 external id such as "DOI:10.1/x" or "ARXIV:1706.03762"."""
    data = await f.get_json(
        SOURCE,
        f"{API}/paper/{quote(paper_ref, safe='/:()._-;')}",
        params={"fields": PAPER_FIELDS},
        headers=_headers(),
        ttl=TTL_RECORD,
    )
    return parse_paper(data) if data else None


async def author_papers(
    f: ScholarFetcher, author_id: str, *, since_year: int | None = None, limit: int = 10
) -> list[S2Paper]:
    """An author's papers, newest first. The endpoint has no date filter or ordering, so one
    page is read, older papers dropped and the rest sorted (people-finder author_papers)."""
    data = await f.get_json(
        SOURCE,
        f"{API}/author/{author_id}/papers",
        params={"fields": PAPER_FIELDS, "limit": 100},
        headers=_headers(),
        ttl=TTL_RECORD,
    )
    papers = [p for p in (parse_paper(x) for x in (data or {}).get("data") or []) if p]
    if since_year is not None:
        papers = [p for p in papers if p.year is None or p.year >= since_year]
    papers.sort(key=lambda p: str(p.publication_date or p.year or ""), reverse=True)
    return papers[:limit]


async def get_author(f: ScholarFetcher, author_id: str) -> S2AuthorProfile | None:
    data = await f.get_json(
        SOURCE,
        f"{API}/author/{author_id}",
        params={"fields": AUTHOR_FIELDS},
        headers=_headers(),
        ttl=TTL_RECORD,
    )
    if not data or not data.get("authorId"):
        return None
    ext = data.get("externalIds") or {}
    dblp = ext.get("DBLP") or []
    orcid = ext.get("ORCID")
    return S2AuthorProfile(
        author_id=str(data["authorId"]),
        name=str(data.get("name") or ""),
        affiliations=tuple(str(a) for a in data.get("affiliations") or [] if a),
        homepage=data.get("homepage"),
        orcid=str(orcid) if orcid else None,
        dblp_names=tuple(str(n) for n in (dblp if isinstance(dblp, list) else [dblp]) if n),
        url=str(data.get("url") or f"{SITE}/author/{data['authorId']}"),
    )
