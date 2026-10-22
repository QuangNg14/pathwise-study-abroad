"""Faculty-fit signal for the coach: professor names in an SOP checked against OpenAlex.

Bibliographic affiliation can lag a move or list several institutions, so this is a signal and
never a verification. A mismatch is phrased as "check the official faculty page"; the coach never
says a professor has left.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.scholar.openalex import AuthorHit, find_authors_by_name

logger = logging.getLogger(__name__)

MAX_NAMES = 5
_TITLE = re.compile(r"\b(?:Professor|Prof\.|Dr\.)\s+")
_TRIM = "\"'()[]\u201c\u201d\u2018\u2019"
_INSTITUTION_STOPWORDS = frozenset({"the", "of", "at", "and", "in"})


def _name_after(text: str, pos: int) -> str | None:
    parts: list[str] = []
    for raw in text[pos : pos + 120].split()[:4]:
        word = raw.strip(_TRIM)
        core = word.rstrip(".,;:!?")
        possessive = core.endswith(("'s", "\u2019s"))
        if possessive:
            core = core[:-2]
        if not core or not core[0].isalpha() or not core[0].isupper():
            break
        initial = len(core) == 1 and word.endswith(".")
        parts.append(f"{core}." if initial else core)
        if possessive or (word != core and not initial):
            break
    return " ".join(parts) or None


def extract_professor_names(body: str, listed: list[str]) -> list[str]:
    """Names after "Professor", "Prof." or "Dr." in the text, then the ones the user listed."""
    found = [name for m in _TITLE.finditer(body) if (name := _name_after(body, m.end()))]
    names: list[str] = []
    seen: set[str] = set()
    for name in [*found, *(n.strip() for n in listed)]:
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names[:MAX_NAMES]


def _institution_key(name: str) -> str:
    tokens = re.findall(r"[^\W_]+", name.casefold())
    return " ".join(t for t in tokens if t not in _INSTITUTION_STOPWORDS)


def same_institution(a: str, b: str) -> bool:
    ka, kb = _institution_key(a), _institution_key(b)
    return bool(ka and kb) and (ka == kb or ka in kb or kb in ka)


def fit_status(hits: list[AuthorHit], institution: str) -> str:
    if not hits:
        return "not_found"
    if any(same_institution(inst, institution) for hit in hits for inst in hit.institutions):
        return "listed_at_target"
    return "check_official_page"


def _candidate(hit: AuthorHit) -> dict[str, Any]:
    url = hit.source_url if hit.source_url.startswith("https://") else None
    return {
        "display_name": hit.display_name,
        "institutions": list(hit.institutions[:3]),
        "source_url": url,
    }


async def check_faculty_fit(
    db: AsyncSession, names: list[str], institution: str | None
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for name in names:
        entry: dict[str, Any] = {
            "name": name,
            "institution": institution,
            "status": "no_target_program",
            "candidates": [],
        }
        if institution:
            try:
                # A savepoint keeps a failed cache read or write from poisoning the session.
                async with db.begin_nested():
                    hits = await find_authors_by_name(db, name, limit=5)
            except Exception as exc:  # NotImplementedError until the scholar service ships
                logger.warning("faculty fit lookup failed: %s", type(exc).__name__)
                entry["status"] = "could_not_check"
            else:
                entry["status"] = fit_status(hits, institution)
                entry["candidates"] = [_candidate(h) for h in hits[:3]]
        results.append(entry)
    return results
