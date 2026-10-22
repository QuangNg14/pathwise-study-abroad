"""Crossref REST API: DOI lookup, bibliographic search and retraction status.

Retractions come from the work's ``updated-by`` notices, which include the Retraction Watch
data Crossref hosts. Requests carry ``mailto`` so they use the polite pool.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from app.config import get_settings
from app.services.scholar.http import TTL_RECORD, TTL_SEARCH, ScholarFetcher

SOURCE = "crossref"
API = "https://api.crossref.org"
RETRACTION_TYPES = frozenset({"retraction", "withdrawal", "removal"})
PREPRINT_TYPES = frozenset({"posted-content"})
# Crossref rejects the whole query (HTTP 400) if any select field is unknown to /works.
SELECT = (
    "DOI,title,author,issued,published-print,published-online,container-title,"
    "short-container-title,type,ISSN,updated-by,relation"
)
_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)
_OPENERS = {")": "(", "]": "[", "}": "{"}


def normalize_doi(value: str | None) -> str | None:
    """The first DOI in the text, lowercased, without trailing punctuation or an unbalanced
    closing bracket from the surrounding prose (DOIs such as 10.1016/S0140-6736(97)11096-0
    keep their own brackets)."""
    match = _DOI.search(value or "")
    if not match:
        return None
    doi = match.group(0)
    while doi and (
        doi[-1] in ".,;:"
        or (doi[-1] in _OPENERS and doi.count(doi[-1]) > doi.count(_OPENERS[doi[-1]]))
    ):
        doi = doi[:-1]
    return doi.lower() or None


@dataclass(frozen=True)
class Person:
    family: str
    given: str


@dataclass(frozen=True)
class CrossrefWork:
    doi: str
    title: str
    authors: tuple[Person, ...]
    years: tuple[int, ...]
    venue: str | None
    venue_aliases: tuple[str, ...]
    issns: tuple[str, ...]
    type: str | None
    retracted: bool
    retraction_doi: str | None
    url: str
    source_url: str

    @property
    def year(self) -> int | None:
        return self.years[0] if self.years else None

    @property
    def is_preprint(self) -> bool:
        return (self.type or "") in PREPRINT_TYPES or self.doi.startswith("10.48550/")


def _date_year(part: dict[str, Any] | None) -> int | None:
    try:
        return int(((part or {}).get("date-parts") or [[None]])[0][0])
    except (TypeError, ValueError, IndexError):
        return None


def retraction_of(m: dict[str, Any]) -> tuple[bool, str | None]:
    for notice in m.get("updated-by") or []:
        if str((notice or {}).get("type") or "").lower() in RETRACTION_TYPES:
            return True, (str(notice["DOI"]).lower() if notice.get("DOI") else None)
    for rel in (m.get("relation") or {}).get("is-retracted-by") or []:
        return True, (str(rel.get("id")).lower() if rel.get("id") else None)
    title = " ".join(m.get("title") or [])
    if title.upper().startswith(("RETRACTED:", "RETRACTED ARTICLE:", "WITHDRAWN:")):
        return True, None
    return False, None


def parse_work(m: dict[str, Any]) -> CrossrefWork | None:
    doi = str(m.get("DOI") or "").lower()
    title = " ".join(" ".join(m.get("title") or []).split())
    if not doi or not title:
        return None
    years: list[int] = []
    for key in ("issued", "published-print", "published-online"):
        year = _date_year(m.get(key))
        if year and year not in years:
            years.append(year)
    containers = [c for c in m.get("container-title") or [] if c]
    shorts = [c for c in m.get("short-container-title") or [] if c]
    retracted, retraction_doi = retraction_of(m)
    return CrossrefWork(
        doi=doi,
        title=title,
        authors=tuple(
            Person(
                family=str(a.get("family") or a.get("name") or ""), given=str(a.get("given") or "")
            )
            for a in m.get("author") or []
            if a.get("family") or a.get("name")
        ),
        years=tuple(years),
        venue=containers[0] if containers else None,
        venue_aliases=tuple(dict.fromkeys(containers[1:] + shorts)),
        issns=tuple(m.get("ISSN") or ()),
        type=m.get("type"),
        retracted=retracted,
        retraction_doi=retraction_doi,
        url=f"https://doi.org/{doi}",
        source_url=f"{API}/works/{doi}",
    )


def _params(extra: dict[str, Any]) -> dict[str, Any]:
    mailto = get_settings().crossref_mailto
    return {**extra, **({"mailto": mailto} if mailto else {})}


async def work_by_doi(f: ScholarFetcher, doi: str) -> CrossrefWork | None:
    data = await f.get_json(
        SOURCE,
        f"{API}/works/{quote(doi, safe='/()._-:;')}",
        params=_params({}),
        ttl=TTL_RECORD,
    )
    return parse_work(data.get("message") or {}) if data else None


async def query_bibliographic(f: ScholarFetcher, text: str, *, rows: int = 3) -> list[CrossrefWork]:
    data = await f.get_json(
        SOURCE,
        f"{API}/works",
        params=_params({"query.bibliographic": text[:600], "rows": rows, "select": SELECT}),
        ttl=TTL_SEARCH,
    )
    items = ((data or {}).get("message") or {}).get("items") or []
    works = (parse_work(i) for i in items)
    return [w for w in works if w is not None]
