"""Citation Checker (spec 4.4): parse, resolve, identify tolerantly, then validate strictly.

Resolution order: an arXiv id resolves to that arXiv record first (its DOI and the year its id
encodes, never a later re-posting merged with it); a DOI goes to Crossref (then OpenAlex for
non-Crossref DOIs); otherwise Crossref query.bibliographic, then OpenAlex search, then Semantic
Scholar paper/search/match. Identification only decides which record a reference means: an
exact DOI hit, or title token Dice similarity >= 0.90 plus at least half of the cited surnames.
Validation is then strict, field by field: title, year (any of Crossref's issued, print or
online years), first author, the full author list in order (an APA ellipsis keeps the last
author), venue (normalized name, alias or standard acronym; a cited ISSN or OpenAlex source id
only when no venue name is written) and DOI.

Status precedence: retracted > not_found > metadata_mismatch > preprint_only > verified.
``unresolved`` is not a verdict: it means no title could be read and no DOI was given, or
Crossref or OpenAlex did not answer, so the reference is never reported as not_found then.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.services import ai_gate
from app.services.interview_service import MODEL_NAME, InterviewService
from app.services.llm_client import anthropic_client
from app.services.scholar import crossref, openalex, semantic_scholar
from app.services.scholar.http import ScholarFetcher
from app.services.scholar.resolve import fold

logger = logging.getLogger(__name__)

MAX_REFS = 25
RAW_CHARS = 600
TITLE_MATCH = 0.90
AUTHOR_OVERLAP = 0.5
VENUE_MATCH = 0.34
STATUS_ORDER = ("retracted", "not_found", "metadata_mismatch", "preprint_only", "verified")
ALL_FIELDS = frozenset({"title", "year", "first_author", "authors", "venue", "doi"})
MAX_TOKENS_STRUCTURE = 2500

_ARXIV = re.compile(
    r"(?:arxiv\s*:?\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[a-z]{2})?/\d{7})",
    re.IGNORECASE,
)
_ARXIV_DOI = re.compile(r"^10\.48550/arxiv\.(.+)$")
_ARXIV_YYMM = re.compile(r"^(\d{2})\d{2}\.\d{4,5}$|/(\d{2})\d{5}$")
_ELLIPSIS = re.compile(r"\.\s?\.\s?\.|…")
_ISSN = re.compile(r"\b(?:[ep]-?)?ISSN[\s:]*(\d{4}-\d{3}[\dX])\b", re.IGNORECASE)
_OPENALEX_SOURCE = re.compile(r"\bopenalex(?:\.org/|:?\s*)(S\d{4,12})\b", re.IGNORECASE)
_YEAR = re.compile(r"\b(19[5-9]\d|20\d{2})[a-z]?\b")
_APA_YEAR = re.compile(r"\((19[5-9]\d|20\d{2})[a-z]?(?:,[^)]*)?\)\.?")
_QUOTED = re.compile(r"[\"“”]([^\"“”]{8,400})[\"“”]")
_NUMBERING = re.compile(r"^\s*(?:\[\d{1,3}\]|\d{1,3}[.)])\s+")
_STARTS_AUTHOR = re.compile(
    r"^(?:[A-ZÀ-ỸĐ][\w'’\-]+(?:\s[a-z]{1,3})*,\s+(?:[A-Z]\.|[A-ZÀ-ỸĐ][a-zà-ỹ]+)"
    r"|(?:[A-Z]\.\s?){1,3}[A-ZÀ-ỸĐ][\w'’\-]+"
    r"|[A-ZÀ-ỸĐ][\w'’\-]+\s[A-Z]{1,3},)"
)
_CONTINUATION = re.compile(
    r"^(?:in\b|in:|proceedings\b|proc\.|journal\b|pp\.|vol\.|volume\b|pages?\b|doi\b|https?://"
    r"|retrieved\b|available\b)",
    re.IGNORECASE,
)
_GIVEN_NAME = re.compile(r"^[A-ZÀ-ỸĐ][a-zà-ỹ]{2,}(?:\s[A-Z]\.?)?$")
_RETRACTED_PREFIX = re.compile(r"^(?:retracted(?: article)?|withdrawn)\s*:\s*", re.IGNORECASE)
_INITIALS = re.compile(r"^(?:[A-Z]\.?\s?-?){1,4}$")
_VANCOUVER_AUTHORS = re.compile(
    r"^[A-ZÀ-ỸĐ][\w'’\-]+\s[A-Z]{1,3}(?:,\s[A-ZÀ-ỸĐ][\w'’\-]+\s[A-Z]{1,3})*"
)
_VENUE_STOP = frozenset(
    {
        "proceedings",
        "proc",
        "of",
        "the",
        "in",
        "on",
        "and",
        "international",
        "conference",
        "annual",
        "journal",
        "j",
        "transactions",
        "trans",
        "symposium",
        "workshop",
        "ieee",
        "acm",
    }
)
_ACRONYM_SKIP = frozenset({"a", "an", "and", "at", "for", "in", "of", "on", "the", "to"})
_VENUE_WRAPPERS = frozenset(
    {"proceedings", "proc", "annual", "ieee", "cvf", "acm", "conference", "meeting"}
)
_ORDINALS = frozenset(
    {
        "first",
        "second",
        "third",
        "fourth",
        "fifth",
        "sixth",
        "seventh",
        "eighth",
        "ninth",
        "tenth",
        "eleventh",
        "twelfth",
        "thirteenth",
        "fourteenth",
        "fifteenth",
        "sixteenth",
        "seventeenth",
        "eighteenth",
        "nineteenth",
        "twentieth",
        "twenty",
        "thirtieth",
        "thirty",
        "fortieth",
        "forty",
        "fiftieth",
        "fifty",
    }
)
# Acronyms that are not (or not only) the initials of one conference name: each maps to
# complete names of that conference, never a phrase that also occurs in other venues' names.
VENUE_ACRONYMS: dict[str, tuple[str, ...]] = {
    "naacl": ("north american chapter of the association for computational linguistics",),
    "acl": ("annual meeting of the association for computational linguistics",),
    "hlt": ("human language technologies", "human language technology conference"),
    "emnlp": ("empirical methods in natural language processing",),
    "neurips": ("neural information processing systems",),
    "nips": ("neural information processing systems",),
    "aaai": ("aaai conference on artificial intelligence",),
    "kdd": ("knowledge discovery and data mining",),
    "www": (
        "the web conference",
        "acm web conference",
        "world wide web conference",
        "international conference on world wide web",
    ),
    "sigir": ("research and development in information retrieval",),
    "chi": ("human factors in computing systems",),
}


@dataclass
class ParsedRef:
    index: int
    raw: str
    doi: str | None = None
    arxiv_id: str | None = None
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    et_al: bool = False
    # Surnames cited after an APA ellipsis ("A, B, . . . Z"); they match the end of the list.
    tail_authors: int = 0
    parsed_by: str = "regex"
    check_authors: bool = True

    @property
    def needs_structure(self) -> bool:
        return not self.doi and not self.arxiv_id and (not self.title or self.year is None)

    def stored(self) -> dict[str, Any]:
        out = asdict(self)
        out.pop("check_authors", None)
        return out


@dataclass(frozen=True)
class Candidate:
    source: str
    title: str
    authors: tuple[tuple[str, str], ...]
    years: tuple[int, ...]
    venue: str | None
    venue_aliases: tuple[str, ...]
    doi: str | None
    type: str | None
    is_preprint: bool
    retracted: bool
    retraction_doi: str | None
    url: str
    source_url: str
    issns: tuple[str, ...] = ()
    venue_id: str | None = None

    @property
    def year(self) -> int | None:
        return self.years[0] if self.years else None

    def out(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "title": self.title,
            "authors": [
                " ".join(x for x in (given, family) if x) for family, given in self.authors
            ],
            "year": self.year,
            "venue": self.venue,
            "doi": self.doi,
            "url": self.url,
            "source_url": self.source_url,
        }


# ── Parsing ──────────────────────────────────────────────────────────────────


def split_references(text: str) -> list[str]:
    """One reference per line or per blank-line block; wrapped lines join the previous one."""
    refs: list[str] = []
    fresh = True
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            fresh = True
            continue
        if fresh or not refs or not _continues(refs[-1], line):
            refs.append(line)
        else:
            refs[-1] = f"{refs[-1]} {line}"
        fresh = False
    cleaned = [" ".join(_NUMBERING.sub("", r).split()) for r in refs]
    return [r for r in cleaned if len(r) >= 15]


def _continues(previous: str, line: str) -> bool:
    """A wrapped line belongs to the reference above it unless it clearly starts a new one."""
    if _NUMBERING.match(line) or _STARTS_AUTHOR.match(line):
        return False
    if _CONTINUATION.match(line) or not line[:1].isupper():
        return True
    return not previous.rstrip().endswith((".", ")"))


def _names(segment: str, *, first: bool) -> list[str]:
    pieces = [p.strip(" .") for p in re.split(r",|;|\s&\s|\band\b|&", segment)]
    pieces = [p for p in pieces if p]
    # MLA inverts only the first author: "Vaswani, Ashish, et al." -> skip the given name.
    if first and len(pieces) >= 2 and len(pieces[0].split()) == 1 and _GIVEN_NAME.match(pieces[1]):
        pieces = [pieces[0], *pieces[2:]]
    out: list[str] = []
    for piece in pieces:
        if _INITIALS.match(piece):
            continue
        words = piece.split()
        if len(words) == 1:
            out.append(words[0])
        elif _INITIALS.match(words[-1]):
            out.append(" ".join(words[:-1]))
        else:
            out.append(words[-1])
    return [s for s in out if any(c.isalpha() for c in s)]


def _surnames(segment: str) -> tuple[list[str], bool, int]:
    """Cited surnames, whether the list is cut short, and how many follow an ellipsis."""
    et_al = bool(re.search(r"\bet\.?\s*al\b", segment, re.IGNORECASE))
    segment = re.sub(r"\bet\.?\s*al\.?", "", segment, flags=re.IGNORECASE)
    head, *rest = _ELLIPSIS.split(segment, maxsplit=1)
    names = _names(head, first=True)[:30]
    tail = _names(rest[0], first=False)[: 30 - len(names)] if rest else []
    return [*names, *tail], et_al or (bool(rest) and not tail), len(tail)


def _venue_from(rest: str) -> str | None:
    rest = re.sub(r"^[\s,.:;]+", "", rest)
    rest = re.sub(r"^(?:in|In)[:\s]+", "", rest)
    venue = re.split(r",|\(|\.\s|\b(?:19|20)\d{2}\b|\bvol\b|\bpp\b|\d", rest, maxsplit=1)[0]
    venue = venue.strip(" .,;:")
    return venue if len(venue) >= 3 else None


def parse_reference(index: int, raw: str) -> ParsedRef:
    raw = " ".join(raw.split())[:RAW_CHARS]
    ref = ParsedRef(index=index, raw=raw, doi=crossref.normalize_doi(raw))
    arxiv = _ARXIV.search(raw)
    arxiv_doi = _ARXIV_DOI.match(ref.doi) if ref.doi else None
    if arxiv:
        ref.arxiv_id = arxiv.group(1)
    elif arxiv_doi:
        ref.arxiv_id = arxiv_doi.group(1)
    quoted = _QUOTED.search(raw)
    apa = _APA_YEAR.search(raw)
    if quoted:
        ref.title = quoted.group(1).strip(" ,.")
        ref.authors, ref.et_al, ref.tail_authors = _surnames(raw[: quoted.start()])
        ref.venue = _venue_from(raw[quoted.end() :])
        year = _YEAR.search(raw[quoted.end() :]) or _YEAR.search(raw)
        ref.year = int(year.group(1)) if year else None
    elif apa:
        ref.year = int(apa.group(1))
        ref.authors, ref.et_al, ref.tail_authors = _surnames(raw[: apa.start()])
        rest = raw[apa.end() :].strip()
        parts = re.split(r"(?<=[.?!])\s+", rest, maxsplit=1)
        title = parts[0].rstrip(".").strip()
        ref.title = title if len(title.split()) >= 2 else None
        ref.venue = _venue_from(parts[1]) if len(parts) > 1 else None
    else:
        year = _YEAR.search(raw)
        ref.year = int(year.group(1)) if year else None
        segments = [s.strip() for s in re.split(r"\.\s+", raw) if s.strip()]
        # Vancouver: "Surname AB, Surname C. Title. Journal. 1998;351:637-41."
        if len(segments) >= 3 and _VANCOUVER_AUTHORS.match(segments[0]):
            ref.authors, ref.et_al, ref.tail_authors = _surnames(segments[0])
            ref.title = segments[1] if len(segments[1].split()) >= 2 else None
            ref.venue = _venue_from(segments[2])
    if ref.venue and (
        fold(ref.venue).startswith(("doi", "http", "arxiv", "issn", "e issn", "eissn", "openalex"))
        or "doi.org" in ref.venue
    ):
        ref.venue = None
    return ref


# ── Candidates from each source ──────────────────────────────────────────────


def _split_name(name: str) -> tuple[str, str]:
    words = name.split()
    return (words[-1], " ".join(words[:-1])) if words else ("", "")


def from_crossref(w: crossref.CrossrefWork) -> Candidate:
    return Candidate(
        source="crossref",
        title=w.title,
        authors=tuple((p.family, p.given) for p in w.authors),
        years=w.years,
        venue=w.venue,
        venue_aliases=w.venue_aliases,
        doi=w.doi,
        type=w.type,
        is_preprint=w.is_preprint,
        retracted=w.retracted,
        retraction_doi=w.retraction_doi,
        url=w.url,
        source_url=w.source_url,
        issns=w.issns,
    )


def from_openalex(w: openalex.Work) -> Candidate:
    return Candidate(
        source="openalex",
        title=w.title,
        authors=tuple(_split_name(a.name) for a in w.authors if a.name),
        years=(w.year,) if w.year else (),
        venue=w.venue,
        venue_aliases=(),
        doi=w.doi,
        type=w.type,
        is_preprint=w.is_preprint,
        retracted=w.is_retracted,
        retraction_doi=None,
        url=w.url,
        source_url=w.source_url,
        issns=w.issns,
        venue_id=w.venue_id,
    )


def from_s2(p: semantic_scholar.S2Paper) -> Candidate:
    return Candidate(
        source="semantic_scholar",
        title=p.title,
        authors=tuple(_split_name(a.name) for a in p.authors if a.name),
        years=(p.year,) if p.year else (),
        venue=p.venue,
        venue_aliases=(),
        doi=p.doi,
        type="preprint" if p.is_preprint else None,
        is_preprint=p.is_preprint,
        retracted=False,
        retraction_doi=None,
        url=p.url,
        source_url=p.source_url,
    )


# ── Identify (tolerant) and validate (strict) ────────────────────────────────


def tokens(text: str | None) -> set[str]:
    return set(fold(text).split())


def clean_title(title: str | None) -> str:
    """Retraction notices prefix the original title ("RETRACTED: ..."); compare without it."""
    return _RETRACTED_PREFIX.sub("", (title or "").strip())


def title_similarity(a: str | None, b: str | None) -> float:
    ta, tb = tokens(clean_title(a)), tokens(clean_title(b))
    if not ta or not tb:
        return 0.0
    return 2 * len(ta & tb) / (len(ta) + len(tb))


def surname_key(name: str) -> str:
    parts = fold(name).split()
    return parts[-1] if parts else ""


def author_overlap(ref: ParsedRef, cand: Candidate) -> float:
    cand_keys = [surname_key(family) for family, _ in cand.authors]
    if not cand_keys:
        return 1.0
    if ref.authors:
        ref_keys = [surname_key(s) for s in ref.authors]
        return sum(1 for k in ref_keys if k in set(cand_keys)) / len(ref_keys)
    if not ref.check_authors:
        return 1.0
    raw = tokens(ref.raw)
    first = cand_keys[:3]
    return sum(1 for k in first if k in raw) / len(first)


def identify(ref: ParsedRef, cand: Candidate) -> bool:
    if ref.doi and cand.doi and ref.doi == cand.doi:
        return True
    if ref.title:
        similarity = title_similarity(ref.title, cand.title)
    else:
        cand_tokens = tokens(cand.title)
        if len(cand_tokens) < 3:
            return False
        similarity = len(cand_tokens & tokens(ref.raw)) / len(cand_tokens)
    return similarity >= TITLE_MATCH and author_overlap(ref, cand) >= AUTHOR_OVERLAP


def _venue_tokens(name: str | None) -> set[str]:
    return {t for t in tokens(name) if t not in _VENUE_STOP and not t.isdigit()}


def _venue_initials(venue: str | None) -> set[str]:
    """Initials of the venue's significant words, with and without leading wrapper words
    ("Proceedings of the 37th Annual IEEE/CVF Conference on ...")."""
    words = [
        w
        for w in fold(re.sub(r"\([^)]*\)", " ", venue or "")).split()
        if not w[0].isdigit() and w not in _ORDINALS
    ]
    core = words
    while core and (core[0] in _VENUE_WRAPPERS or core[0] in _ACRONYM_SKIP):
        core = core[1:]
    return {"".join(w[0] for w in ws if w not in _ACRONYM_SKIP) for ws in (words, core)}


def is_acronym(short: str, venue: str | None) -> bool:
    """``short`` is the venue's acronym: for a listed acronym, a complete name of that
    conference; otherwise exactly the initials of the venue's significant words ("CVPR" for
    "IEEE Conference on Computer Vision and Pattern Recognition", never "ICML" for "...
    Machine Learning and Applications")."""
    aliases = VENUE_ACRONYMS.get(short)
    if aliases is not None:
        name = f" {fold((venue or '').replace('&', ' and '))} "
        return any(f" {alias} " in name for alias in aliases)
    return len(short) >= 3 and short.isalpha() and short in _venue_initials(venue)


def cited_venue_ids(raw: str) -> tuple[set[str], set[str]]:
    """ISSNs and OpenAlex source ids written in the reference ("ISSN 0028-0836")."""
    return (
        {m.upper() for m in _ISSN.findall(raw)},
        {m.upper() for m in _OPENALEX_SOURCE.findall(raw)},
    )


def _venue_id_verdict(ref: ParsedRef, cand: Candidate) -> bool | None:
    """Whether a cited ISSN or OpenAlex source id is the candidate's; None if none compares."""
    issns, sources = cited_venue_ids(ref.raw)
    pairs = (
        (issns, {i.upper() for i in cand.issns}),
        (sources, {cand.venue_id.upper()} if cand.venue_id else set()),
    )
    verdicts = [bool(cited & known) for cited, known in pairs if cited and known]
    return any(verdicts) if verdicts else None


def venue_matches(ref: ParsedRef, cand: Candidate) -> bool:
    given = _venue_tokens(ref.venue)
    if not given:
        # Venue ids decide only when the reference names no venue; written text always wins.
        return _venue_id_verdict(ref, cand) is not False
    raw = fold(ref.raw)
    for name in (cand.venue, *cand.venue_aliases):
        if not name:
            continue
        if f" {fold(name)} " in f" {raw} ":
            return True
        known = _venue_tokens(name)
        if known and (
            all(t in known or is_acronym(t, name) for t in given)
            or all(is_acronym(t, ref.venue) for t in known)
            or 2 * len(given & known) / (len(given) + len(known)) >= VENUE_MATCH
        ):
            return True
    return False


def validate(ref: ParsedRef, cand: Candidate, fields: frozenset[str] = ALL_FIELDS) -> list[dict]:
    out: list[dict[str, Any]] = []

    def wrong(name: str, given: Any, correct: Any) -> None:
        if name in fields:
            out.append({"field": name, "given": given, "correct": correct})

    if ref.title and fold(clean_title(ref.title)) != fold(clean_title(cand.title)):
        wrong("title", ref.title, clean_title(cand.title))
    # A bare DOI or arXiv id is not missing a year; a full reference without one is.
    if cand.years and (
        (ref.year is not None and ref.year not in cand.years) or (ref.year is None and ref.title)
    ):
        wrong("year", ref.year, cand.year)
    ref_keys = [surname_key(s) for s in ref.authors]
    cand_keys = [surname_key(family) for family, _ in cand.authors]
    if ref_keys and cand_keys:
        if ref_keys[0] != cand_keys[0]:
            wrong("first_author", ref.authors[0], cand.authors[0][0])
        else:
            tail = ref.tail_authors
            expected: list[str] | None
            if tail:
                head = len(ref_keys) - tail
                # The cited prefix and suffix must be distinct authors of the record.
                fits = len(cand_keys) >= head + tail
                expected = cand_keys[:head] + cand_keys[-tail:] if fits else None
            else:
                expected = cand_keys[: len(ref_keys)] if ref.et_al else cand_keys
            if ref_keys != expected:
                names = [family for family, _ in cand.authors]
                wrong(
                    "authors",
                    ", ".join(ref.authors),
                    ", ".join(names[: len(ref_keys)] if ref.et_al and not tail else names),
                )
    if cand.venue and not venue_matches(ref, cand):
        issns, sources = cited_venue_ids(ref.raw)
        wrong("venue", ref.venue or ", ".join(sorted(issns | sources)), cand.venue)
    if ref.doi and cand.doi and ref.doi != cand.doi:
        wrong("doi", ref.doi, cand.doi)
    return out


def pick_status(flags: set[str]) -> str:
    return next(s for s in STATUS_ORDER if s in flags or s == "verified")


# ── Formatting ───────────────────────────────────────────────────────────────


def _initials(given: str) -> str:
    parts = [p for p in re.split(r"[\s.]+", given) if p]
    return " ".join("-".join(f"{x[0]}." for x in p.split("-") if x) for p in parts)


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "?", "!")) else f"{text}."


def apa(c: Candidate) -> str:
    names = [f"{family}, {_initials(given)}".rstrip(", ") for family, given in c.authors]
    if len(names) > 20:
        names = [*names[:19], ". . .", names[-1]]
        authors = ", ".join(names)
    elif len(names) > 1:
        authors = ", ".join(names[:-1]) + ", & " + names[-1]
    else:
        authors = names[0] if names else ""
    year = c.year or "n.d."
    parts = [f"{authors} ({year}).".strip(), _sentence(c.title)]
    if c.venue:
        parts.append(_sentence(c.venue))
    parts.append(f"https://doi.org/{c.doi}" if c.doi else c.url)
    return " ".join(p for p in parts if p)


_BIBTEX_KIND = {
    "journal-article": ("article", "journal"),
    "article": ("article", "journal"),
    "proceedings-article": ("inproceedings", "booktitle"),
    "book-chapter": ("incollection", "booktitle"),
    "posted-content": ("misc", "howpublished"),
    "preprint": ("misc", "howpublished"),
}


def _bib_escape(value: str) -> str:
    return value.replace("{", "").replace("}", "").replace("&", r"\&").replace("%", r"\%")


def bibtex(c: Candidate) -> str:
    kind, venue_field = _BIBTEX_KIND.get(
        c.type or "", ("article" if c.venue else "misc", "journal")
    )
    first = surname_key(c.authors[0][0]) if c.authors else "anon"
    word = next((t for t in fold(c.title).split() if len(t) > 3), "work")
    entries = [("title", c.title)]
    if c.authors:
        entries.append(("author", " and ".join(f"{f}, {g}".rstrip(", ") for f, g in c.authors)))
    if c.year:
        entries.append(("year", str(c.year)))
    if c.venue:
        entries.append((venue_field, c.venue))
    if c.doi:
        entries.append(("doi", c.doi))
    entries.append(("url", c.url))
    body = ",\n".join(f"  {k} = {{{_bib_escape(v)}}}" for k, v in entries)
    return f"@{kind}{{{first}{c.year or ''}{word},\n{body}\n}}"


# ── Resolution ───────────────────────────────────────────────────────────────


async def _crossref_upgrade(f: ScholarFetcher, cand: Candidate) -> Candidate:
    """Crossref is authoritative for DOIs (metadata and retractions): prefer its record."""
    if cand.source == "crossref" or not cand.doi or cand.doi.startswith("10.48550/"):
        return cand
    record = await f.attempt(crossref.work_by_doi(f, cand.doi), None)
    if record is None or title_similarity(record.title, cand.title) < TITLE_MATCH:
        return cand
    upgraded = from_crossref(record)
    return replace(upgraded, retracted=upgraded.retracted or cand.retracted)


async def _search(f: ScholarFetcher, ref: ParsedRef) -> tuple[Candidate | None, Candidate | None]:
    """(published match, preprint match) in resolution order, stopping at a published one."""
    preprint: Candidate | None = None
    query = ref.title or ref.raw
    own_title = not ref.title or fold(ref.title) in fold(ref.raw)
    stages = (
        lambda: f.attempt(crossref.query_bibliographic(f, ref.raw if own_title else query), []),
        lambda: f.attempt(openalex.search_works(f, query), []),
        lambda: f.attempt(semantic_scholar.paper_search_match(f, query), None),
    )
    for stage in stages:
        found = await stage()
        records = found if isinstance(found, list) else ([found] if found else [])
        for record in records:
            cand = (
                from_crossref(record)
                if isinstance(record, crossref.CrossrefWork)
                else from_openalex(record)
                if isinstance(record, openalex.Work)
                else from_s2(record)
            )
            if not identify(ref, cand):
                continue
            if not cand.is_preprint:
                return cand, preprint
            preprint = preprint or cand
    return None, preprint


async def _by_doi(f: ScholarFetcher, doi: str) -> Candidate | None:
    record = await f.attempt(crossref.work_by_doi(f, doi), None)
    if record is not None:
        return from_crossref(record)
    work = await f.attempt(openalex.work_by_doi(f, doi), None)
    return from_openalex(work) if work is not None else None


def arxiv_year(arxiv_id: str) -> int | None:
    """The year of the first version, which every arXiv id encodes as YYMM."""
    match = _ARXIV_YYMM.search(arxiv_id)
    if not match:
        return None
    yy = int(match.group(1) or match.group(2))
    return 2000 + yy if yy < 91 else 1900 + yy


def as_arxiv(cand: Candidate, arxiv_id: str) -> Candidate:
    """The arXiv record itself. OpenAlex and Semantic Scholar can merge it with a later
    re-posting or the published paper, whose DOI, year and venue the reference did not cite."""
    year = arxiv_year(arxiv_id)
    return replace(
        cand,
        doi=f"10.48550/arxiv.{arxiv_id.lower()}",
        years=(year,) if year else cand.years,
        venue="arXiv",
        venue_aliases=(),
        issns=(),
        venue_id=None,
        type="preprint",
        is_preprint=True,
        url=f"https://arxiv.org/abs/{arxiv_id}",
    )


async def _by_arxiv(f: ScholarFetcher, arxiv_id: str) -> Candidate | None:
    work = await f.attempt(openalex.work_by_doi(f, f"10.48550/arxiv.{arxiv_id}"), None)
    if work is not None:
        merged = from_openalex(work)
    else:
        paper = await f.attempt(semantic_scholar.paper_by_id(f, f"ARXIV:{arxiv_id}"), None)
        if paper is None:
            return None
        merged = from_s2(paper)
    # A record merged with the published version keeps its DOI: Crossref has its retraction.
    checked = await _crossref_upgrade(f, merged)
    return replace(
        as_arxiv(merged, arxiv_id),
        retracted=checked.retracted,
        retraction_doi=checked.retraction_doi,
    )


async def check_reference(
    f: ScholarFetcher, ref: ParsedRef, fields: frozenset[str] = ALL_FIELDS
) -> dict[str, Any]:
    notes: list[str] = []
    match: Candidate | None = None
    published: Candidate | None = None
    doi_record = None
    searched = False
    if ref.doi and not ref.arxiv_id:
        doi_record = await _by_doi(f, ref.doi)
        if doi_record is not None and (
            not ref.title or title_similarity(ref.title, doi_record.title) >= TITLE_MATCH
        ):
            match = doi_record
    if match is None and ref.arxiv_id:
        match = await _by_arxiv(f, ref.arxiv_id)
    if match is None:
        found, preprint = await _search(f, ref)
        match, searched = found or preprint, True
    if doi_record is not None and match is not doi_record:
        notes.append("doi_points_elsewhere")
        match = match or doi_record

    if match is None:
        if not ref.title:
            return _result(ref, "unresolved", reason="add_doi")
        if {"crossref", "openalex"} & set(f.unavailable):
            return _result(ref, "unresolved", reason="source_unavailable")
        return _result(ref, "not_found")

    match = await _crossref_upgrade(f, match)
    if match.is_preprint and not searched:
        found, _ = await _search(f, replace(ref, title=match.title, doi=None))
        if found is not None:
            published = await _crossref_upgrade(f, found)
            notes.append("published_version_available")
    mismatches = validate(ref, match, fields)
    doi_unresolved = (
        ref.doi
        and doi_record is None
        and not ref.arxiv_id
        and "crossref" not in f.unavailable
        and not any(m["field"] == "doi" for m in mismatches)
    )
    if doi_unresolved and "doi" in fields:
        mismatches.append({"field": "doi", "given": ref.doi, "correct": match.doi})
    # A retracted published version retracts the preprint that cites the same work.
    retraction = next((c for c in (match, published) if c is not None and c.retracted), None)
    flags = set()
    if retraction is not None:
        flags.add("retracted")
    if mismatches:
        flags.add("metadata_mismatch")
    if match.is_preprint and published is None:
        flags.add("preprint_only")
    best = published or match
    return _result(
        ref,
        pick_status(flags),
        match=match,
        mismatches=mismatches,
        notes=notes,
        published=published,
        retraction=retraction,
        apa_text=apa(best),
        bibtex_text=bibtex(best),
    )


def _result(
    ref: ParsedRef,
    status: str,
    *,
    reason: str | None = None,
    match: Candidate | None = None,
    mismatches: list[dict] | None = None,
    notes: list[str] | None = None,
    published: Candidate | None = None,
    retraction: Candidate | None = None,
    apa_text: str | None = None,
    bibtex_text: str | None = None,
) -> dict[str, Any]:
    return {
        "index": ref.index,
        "raw": ref.raw,
        "status": status,
        "reason": reason,
        "match": match.out() if match else None,
        "mismatches": mismatches or [],
        "notes": notes or [],
        "published_version": published.out() if published else None,
        "retraction": (
            {
                "notice_doi": retraction.retraction_doi,
                "url": f"https://doi.org/{retraction.retraction_doi}"
                if retraction.retraction_doi
                else retraction.url,
            }
            if retraction is not None
            else None
        ),
        "apa": apa_text,
        "bibtex": bibtex_text,
    }


# ── LLM structuring (only for references the parser could not read) ─────────

STRUCTURE_SYSTEM = (
    "You split bibliographic references into fields. Copy the text exactly as written; never "
    "correct, complete, translate or invent anything. If a field is absent, use null. Reply in "
    "strict JSON only."
)


async def structure_with_llm(db: AsyncSession, user: User, refs: list[ParsedRef]) -> int:
    """Fill title, authors, year and venue from the model; returns how many were filled.

    Runs only with the user's AI-processing consent and inside the AI budget, otherwise the
    references stay as they are and the result asks the user to add a DOI.
    """
    try:
        await ai_gate.ensure_ai_allowed(db, user)
    except HTTPException:
        return 0
    listing = "\n".join(f"[{r.index}] {r.raw}" for r in refs)
    prompt = (
        f"REFERENCES:\n{listing}\n\nReply with JSON of this exact shape:\n"
        '{"refs": [{"n": 1, "title": "...", "authors": ["Surname", "Surname"], '
        '"year": 2020, "venue": "..."}]}'
    )
    try:
        resp = await anthropic_client().messages.create(
            model=MODEL_NAME,
            max_tokens=MAX_TOKENS_STRUCTURE,
            system=STRUCTURE_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
        await ai_gate.track_anthropic_usage(db, resp)
        data = InterviewService._extract_json(InterviewService._extract_text(resp))
    except Exception as exc:
        logger.warning("reference structuring failed: %s", type(exc).__name__)
        return 0
    by_index = {r.index: r for r in refs}
    filled = 0
    for item in data.get("refs") or []:
        if not isinstance(item, dict):
            continue
        try:
            ref = by_index.get(int(item.get("n") or 0))
        except (TypeError, ValueError):
            continue
        title = " ".join(str(item.get("title") or "").split())
        # The model may only copy: a title that is not in the reference text is discarded.
        if ref is None or not title or fold(title) not in fold(ref.raw):
            continue
        ref.title = title
        ref.authors = [str(a) for a in item.get("authors") or [] if str(a).strip()][:30]
        try:
            ref.year = int(item["year"]) if item.get("year") else ref.year
        except (TypeError, ValueError):
            pass
        ref.venue = str(item["venue"]) if item.get("venue") else ref.venue
        ref.parsed_by = "llm"
        filled += 1
    return filled


async def run_check(
    db: AsyncSession, user: User, refs: list[ParsedRef], *, allow_llm: bool = True
) -> tuple[list[dict], dict[str, Any]]:
    # A free same-day repeat never reaches the model; only charged or free-cap runs may.
    unreadable = [r for r in refs if r.needs_structure] if allow_llm else []
    structured = await structure_with_llm(db, user, unreadable) if unreadable else 0
    async with ScholarFetcher(db) as f:
        results = list(await asyncio.gather(*(check_reference(f, r) for r in refs)))
        notes = f.notes()
    counts = {s: 0 for s in (*STATUS_ORDER, "unresolved")}
    for r in results:
        counts[r["status"]] += 1
    summary = {
        "total": len(results),
        "counts": counts,
        "notes": notes,
        "llm_structured": structured,
    }
    return results, summary


def references_from_text(text: str) -> list[ParsedRef]:
    raws = split_references(text)
    if len(raws) > MAX_REFS:
        raise HTTPException(
            422, f"Check at most {MAX_REFS} references per run; split the list and run again."
        )
    if not raws:
        raise HTTPException(422, "No references found. Paste one reference per line.")
    return [parse_reference(i, r) for i, r in enumerate(raws, start=1)]


def to_json(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))
