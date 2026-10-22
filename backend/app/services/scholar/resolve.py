"""Identity rules ported from people-finder (core/resolve.py).

Records from one source are never merged, and a name alone never links records across
sources: a link needs a weighted score of at least MERGE_THRESHOLD, e.g. a shared ORCID, or a
matching name plus a corroborating institution. ``shared_work`` extends the original weights:
two sources attributing the same DOI to the same name.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

WEIGHTS = {"orcid": 1.0, "shared_work": 0.5, "name_org": 0.5, "name": 0.2}
MERGE_THRESHOLD = 0.7
ORG_STOPWORDS = frozenset({"inc", "llc", "ltd", "corp", "corporation", "co", "the", "company"})
_ORCID = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])")


def fold(text: str | None) -> str:
    """Casefold, strip accents, and reduce to alphanumeric tokens separated by single spaces."""
    decomposed = unicodedata.normalize("NFKD", (text or "").replace("đ", "d").replace("Đ", "D"))
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^0-9a-z]+", " ", ascii_only.casefold()).split())


def names_match(a: str | None, b: str | None) -> bool:
    ta, tb = fold(a).split(), fold(b).split()
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    if len(ta) < 2 or len(tb) < 2 or ta[-1] != tb[-1]:
        return False
    fa, fb = ta[0], tb[0]
    # "Geoffrey Hinton" ~ "Geoffrey E. Hinton" ~ "G. Hinton". Weak by design (weight 0.2).
    return fa == fb or (len(fa) == 1 and fb.startswith(fa)) or (len(fb) == 1 and fa.startswith(fb))


def name_parts(name: str | None) -> tuple[str, str] | None:
    """(first, last) tokens of a display name, punctuation stripped; None for one-word names."""
    tokens = [t.strip(".,;()") for t in (name or "").split()]
    tokens = [t for t in tokens if t and not (len(t) == 1 and t.isalpha() and t.isupper())]
    if len(tokens) < 2:
        return None
    return tokens[0], tokens[-1]


def org_tokens(org: str | None) -> frozenset[str]:
    return frozenset(t for t in fold(org).split() if t not in ORG_STOPWORDS and len(t) > 1)


def orgs_overlap(a: Iterable[str], b: Iterable[str]) -> bool:
    ta = [org_tokens(x) for x in a]
    tb = [org_tokens(x) for x in b]
    return any(x and y and (x <= y or y <= x) for x in ta for y in tb)


def normalize_orcid(value: str | None) -> str | None:
    match = _ORCID.search(value or "")
    return match.group(1) if match else None


@dataclass(frozen=True)
class Record:
    """One source's view of a person: only what identity matching needs."""

    source: str
    name: str
    orgs: tuple[str, ...] = ()
    orcid: str | None = None
    dois: frozenset[str] = field(default_factory=frozenset)


def merge_score(a: Record, b: Record) -> float:
    """Weighted sum over matched signals. Conflicting ORCIDs veto the link."""
    oa, ob = normalize_orcid(a.orcid), normalize_orcid(b.orcid)
    if oa and ob and oa != ob:
        return 0.0
    score = 0.0
    if oa and oa == ob:
        score += WEIGHTS["orcid"]
    if names_match(a.name, b.name):
        score += WEIGHTS["name"]
        if orgs_overlap(a.orgs, b.orgs):
            score += WEIGHTS["name_org"]
        if a.dois & b.dois:
            score += WEIGHTS["shared_work"]
    return round(score, 4)


def same_person(a: Record, b: Record) -> bool:
    """Two records describe one person only across two sources with enough evidence."""
    return a.source != b.source and merge_score(a, b) >= MERGE_THRESHOLD
