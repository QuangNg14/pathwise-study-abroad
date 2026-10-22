"""OpenAlex client. Every returned fact carries the URL it came from."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.services.scholar.http import TTL_RECORD, TTL_SEARCH, ScholarFetcher
from app.services.scholar.resolve import fold, names_match, normalize_orcid

SOURCE = "openalex"
API = "https://api.openalex.org"
SITE = "https://openalex.org"
AUTHOR_SELECT = (
    "id,display_name,orcid,last_known_institutions,summary_stats,works_count,"
    "cited_by_count,counts_by_year,topics"
)
WORK_SELECT = (
    "id,doi,display_name,publication_year,publication_date,primary_location,authorships,"
    "abstract_inverted_index,locations,type,is_retracted"
)
_AUTHOR_ID = re.compile(r"^A\d{4,12}$")
_TOPIC_ID = re.compile(r"^T\d{3,8}$")
BATCH = 50
ABSTRACT_CHARS = 1500
PREPRINT_VENUES = ("arxiv", "biorxiv", "medrxiv", "ssrn", "research square", "preprints.org")


def short_id(value: str | None) -> str:
    return (value or "").rstrip("/").rsplit("/", 1)[-1]


def is_author_id(value: str) -> bool:
    return bool(_AUTHOR_ID.match(value))


def is_topic_id(value: str) -> bool:
    return bool(_TOPIC_ID.match(value))


def page_url(openalex_id: str) -> str:
    return f"{SITE}/{openalex_id}"


def _params(extra: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    params = dict(extra)
    if settings.openalex_api_key:
        params["api_key"] = settings.openalex_api_key
    if settings.crossref_mailto:
        params["mailto"] = settings.crossref_mailto
    return params


@dataclass(frozen=True)
class AuthorHit:
    openalex_id: str
    display_name: str
    # Display names of OpenAlex last_known_institutions; bibliographic, so it can lag a move.
    institutions: tuple[str, ...]
    orcid: str | None
    source_url: str


@dataclass(frozen=True)
class Topic:
    openalex_id: str
    display_name: str
    subfield: str | None
    field: str | None
    description: str | None
    works_count: int
    source_url: str


@dataclass(frozen=True)
class Institution:
    openalex_id: str
    name: str
    country_code: str | None
    source_url: str


@dataclass(frozen=True)
class AuthorProfile:
    openalex_id: str
    display_name: str
    orcid: str | None
    institutions: tuple[Institution, ...]
    h_index: int | None
    works_count: int
    cited_by_count: int
    works_by_year: tuple[tuple[int, int], ...]
    topics: tuple[str, ...]
    source_url: str

    def works_since(self, year: int) -> int:
        return sum(n for y, n in self.works_by_year if y >= year)

    @property
    def first_year(self) -> int | None:
        """Year of the first listed work (an early-career proxy)."""
        years = [y for y, n in self.works_by_year if n > 0]
        return min(years) if years else None

    @property
    def has_unlisted_earlier_works(self) -> bool:
        """counts_by_year can stop short of the first work; then the career is older still."""
        return sum(n for _, n in self.works_by_year) < self.works_count


@dataclass(frozen=True)
class WorkAuthor:
    openalex_id: str
    name: str
    institution_ids: tuple[str, ...]


@dataclass(frozen=True)
class Work:
    openalex_id: str
    title: str
    year: int | None
    publication_date: str | None
    doi: str | None
    venue: str | None
    venue_id: str | None
    issns: tuple[str, ...]
    authors: tuple[WorkAuthor, ...]
    abstract: str
    arxiv_url: str | None
    type: str | None
    is_retracted: bool
    url: str
    source_url: str

    @property
    def is_preprint(self) -> bool:
        venue = (self.venue or "").lower()
        return self.type == "preprint" or any(p in venue for p in PREPRINT_VENUES)


def bare_doi(value: str | None) -> str | None:
    if not value:
        return None
    doi = value.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix) :]
    return doi or None


def abstract_text(inverted: dict[str, list[int]] | None) -> str:
    if not inverted:
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inverted.items():
        for i in idxs or []:
            positions[i] = word
    return " ".join(positions[i] for i in sorted(positions))[:ABSTRACT_CHARS]


def parse_topic(t: dict[str, Any]) -> Topic | None:
    tid = short_id(t.get("id"))
    if not is_topic_id(tid) or not t.get("display_name"):
        return None
    return Topic(
        openalex_id=tid,
        display_name=str(t["display_name"]),
        subfield=(t.get("subfield") or {}).get("display_name"),
        field=(t.get("field") or {}).get("display_name"),
        description=t.get("description"),
        works_count=int(t.get("works_count") or 0),
        source_url=page_url(tid),
    )


def _institutions(raw: list[dict[str, Any]] | None) -> tuple[Institution, ...]:
    out = []
    for inst in raw or []:
        if not inst or not inst.get("display_name"):
            continue
        iid = short_id(inst.get("id"))
        out.append(
            Institution(
                openalex_id=iid,
                name=str(inst["display_name"]),
                country_code=inst.get("country_code"),
                source_url=page_url(iid) if iid else SITE,
            )
        )
    return tuple(out)


def parse_author(a: dict[str, Any]) -> AuthorProfile | None:
    aid = short_id(a.get("id"))
    if not is_author_id(aid):
        return None
    stats = a.get("summary_stats") or {}
    by_year = tuple(
        sorted(
            (int(c["year"]), int(c.get("works_count") or 0))
            for c in a.get("counts_by_year") or []
            if isinstance(c, dict) and c.get("year")
        )
    )
    return AuthorProfile(
        openalex_id=aid,
        display_name=str(a.get("display_name") or ""),
        orcid=normalize_orcid(a.get("orcid")),
        institutions=_institutions(a.get("last_known_institutions")),
        h_index=stats.get("h_index"),
        works_count=int(a.get("works_count") or 0),
        cited_by_count=int(a.get("cited_by_count") or 0),
        works_by_year=by_year,
        topics=tuple(
            str(t["display_name"]) for t in (a.get("topics") or [])[:6] if t.get("display_name")
        ),
        source_url=page_url(aid),
    )


def parse_work(w: dict[str, Any]) -> Work | None:
    wid = short_id(w.get("id"))
    title = " ".join(str(w.get("display_name") or "").split())
    if not wid or not title:
        return None
    source = (w.get("primary_location") or {}).get("source") or {}
    arxiv_url = None
    for loc in w.get("locations") or []:
        landing = str((loc or {}).get("landing_page_url") or "")
        if "arxiv.org/abs/" in landing:
            arxiv_url = landing.replace("http://", "https://", 1)
            break
    authors = []
    for a in w.get("authorships") or []:
        author = a.get("author") or {}
        authors.append(
            WorkAuthor(
                openalex_id=short_id(author.get("id")),
                name=str(author.get("display_name") or a.get("raw_author_name") or ""),
                institution_ids=tuple(
                    short_id(i.get("id")) for i in a.get("institutions") or [] if i.get("id")
                ),
            )
        )
    doi = bare_doi(w.get("doi"))
    return Work(
        openalex_id=wid,
        title=title,
        year=w.get("publication_year"),
        publication_date=w.get("publication_date"),
        doi=doi,
        venue=source.get("display_name"),
        venue_id=short_id(source.get("id")) or None,
        issns=tuple(source.get("issn") or ()),
        authors=tuple(authors),
        abstract=abstract_text(w.get("abstract_inverted_index")),
        arxiv_url=arxiv_url,
        type=w.get("type"),
        is_retracted=bool(w.get("is_retracted")),
        url=f"https://doi.org/{doi}" if doi else page_url(wid),
        source_url=page_url(wid),
    )


async def find_authors_by_name(db: AsyncSession, name: str, *, limit: int = 5) -> list[AuthorHit]:
    """Same-name authors are returned as separate hits, never merged."""
    query = " ".join((name or "").split())[:200]
    if not query:
        return []
    async with ScholarFetcher(db) as f:
        data = await f.attempt(
            f.get_json(
                SOURCE,
                f"{API}/authors",
                params=_params(
                    {
                        "search": query,
                        "per_page": min(25, max(10, limit * 2)),
                        "select": "id,display_name,orcid,last_known_institutions",
                    }
                ),
                ttl=TTL_SEARCH,
            ),
            None,
        )
    wanted = sorted(fold(query).split())
    hits: list[AuthorHit] = []
    for a in (data or {}).get("results") or []:
        aid = short_id(a.get("id"))
        display = str(a.get("display_name") or "")
        if not is_author_id(aid):
            continue
        if not (names_match(display, query) or sorted(fold(display).split()) == wanted):
            continue
        hits.append(
            AuthorHit(
                openalex_id=aid,
                display_name=display,
                institutions=tuple(i.name for i in _institutions(a.get("last_known_institutions"))),
                orcid=normalize_orcid(a.get("orcid")),
                source_url=page_url(aid),
            )
        )
        if len(hits) >= limit:
            break
    return hits


async def search_topics(f: ScholarFetcher, query: str, *, limit: int = 8) -> list[Topic]:
    data = await f.get_json(
        SOURCE,
        f"{API}/topics",
        params=_params({"search": query, "per_page": limit}),
        ttl=TTL_SEARCH,
    )
    topics = (parse_topic(t) for t in (data or {}).get("results") or [])
    return [t for t in topics if t is not None]


async def top_authors_for_topics(
    f: ScholarFetcher,
    topic_ids: list[str],
    countries: list[str],
    since_year: int,
    *,
    limit: int = 200,
) -> list[tuple[str, str, int]]:
    """(author id, name, works in the topics since since_year), most works first."""
    filters = [f"topics.id:{'|'.join(topic_ids)}", f"publication_year:>{since_year - 1}"]
    if countries:
        filters.append(f"authorships.institutions.country_code:{'|'.join(countries)}")
    data = await f.get_json(
        SOURCE,
        f"{API}/works",
        params=_params(
            {"filter": ",".join(filters), "group_by": "authorships.author.id", "per_page": limit}
        ),
        ttl=TTL_SEARCH,
    )
    out = []
    for g in (data or {}).get("group_by") or []:
        aid = short_id(g.get("key"))
        if is_author_id(aid):
            out.append((aid, str(g.get("key_display_name") or ""), int(g.get("count") or 0)))
    out.sort(key=lambda r: r[2], reverse=True)
    return out[:limit]


async def get_authors(f: ScholarFetcher, author_ids: list[str]) -> list[AuthorProfile]:
    profiles: list[AuthorProfile] = []
    for start in range(0, len(author_ids), BATCH):
        chunk = author_ids[start : start + BATCH]
        data = await f.get_json(
            SOURCE,
            f"{API}/authors",
            params=_params(
                {
                    "filter": "openalex_id:" + "|".join(chunk),
                    "per_page": BATCH,
                    "select": AUTHOR_SELECT,
                }
            ),
            ttl=TTL_RECORD,
        )
        for a in (data or {}).get("results") or []:
            profile = parse_author(a)
            if profile is not None:
                profiles.append(profile)
    return profiles


async def get_author(f: ScholarFetcher, author_id: str) -> AuthorProfile | None:
    data = await f.get_json(
        SOURCE,
        f"{API}/authors/{author_id}",
        params=_params({"select": AUTHOR_SELECT}),
        ttl=TTL_RECORD,
    )
    return parse_author(data) if data else None


async def recent_works(f: ScholarFetcher, author_id: str, *, limit: int = 25) -> list[Work]:
    data = await f.get_json(
        SOURCE,
        f"{API}/works",
        params=_params(
            {
                "filter": f"author.id:{author_id}",
                "sort": "publication_date:desc",
                "per_page": limit,
                "select": WORK_SELECT,
            }
        ),
        ttl=TTL_RECORD,
    )
    works = (parse_work(w) for w in (data or {}).get("results") or [])
    return [w for w in works if w is not None]


async def search_works(f: ScholarFetcher, title: str, *, limit: int = 3) -> list[Work]:
    data = await f.get_json(
        SOURCE,
        f"{API}/works",
        params=_params({"search": title[:300], "per_page": limit, "select": WORK_SELECT}),
        ttl=TTL_SEARCH,
    )
    works = (parse_work(w) for w in (data or {}).get("results") or [])
    return [w for w in works if w is not None]


async def work_by_doi(f: ScholarFetcher, doi: str) -> Work | None:
    data = await f.get_json(
        SOURCE,
        f"{API}/works/doi:{quote(doi, safe='/()._-:;')}",
        params=_params({"select": WORK_SELECT}),
        ttl=TTL_RECORD,
    )
    return parse_work(data) if data else None
