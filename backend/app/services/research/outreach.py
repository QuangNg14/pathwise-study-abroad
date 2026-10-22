"""Outreach Composer checks and limits (spec 4.3).

The tool never writes the email or the personal paragraph and never sends anything: the student
copies the text or opens a mailto link. Checks run before a draft becomes ``ready``.

Near-duplicates use word 3-shingle Jaccard similarity against the user's other drafts, a
deterministic stand-in for the spec's embedding cosine > 0.92: at >= 0.6 most of the text is
shared, which is what a template with only the name swapped looks like (about 0.9), while two
emails sharing only a skeleton around different personal paragraphs score about 0.3.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.research import AdvisorWatchlist, OutreachDraft
from app.services.research import citations
from app.services.scholar import crossref, openalex
from app.services.scholar.http import ScholarFetcher
from app.services.scholar.resolve import fold, names_match, orgs_overlap

MIN_WORDS, MAX_WORDS = 120, 220
FOLLOW_UP_MIN_WORDS, FOLLOW_UP_MAX_WORDS = 20, 120
MIN_PERSONAL_WORDS = 40
SHINGLE_SIZE = 3
DUPLICATE_JACCARD = 0.6
WORK_MENTION = 0.5
ACTIVE_STATUSES = ("emailed", "replied", "meeting")
MAX_ACTIVE_THREADS = 30
MAX_NEW_PER_DAY = 5
FOLLOW_UP_MIN_DAYS, FOLLOW_UP_MAX_DAYS = 7, 10
CITED_OK = frozenset({"verified", "preprint_only"})
CLICHES = (
    "since i was a child",
    "since i was young",
    "since childhood",
    "i have always been passionate",
    "i have always been fascinated",
    "i have always dreamed",
    "dream school",
    "dream lab",
    "world renowned",
    "world class",
    "esteemed",
    "prestigious",
    "renowned professor",
    "leading expert",
    "groundbreaking",
    "ground breaking",
    "pioneering work",
    "it would be an honor",
    "it would be a great honor",
    "huge fan",
    "big fan",
    "i have read all your",
    "i have read all of your",
    "to whom it may concern",
    "dear sir or madam",
    "dear sir madam",
    "i am writing to express my interest",
    "perfect candidate",
    "hard working",
    "fast learner",
)
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")
_PLACEHOLDER = re.compile(r"\[[^\]\n]{1,80}\]")
_GREETING = re.compile(
    r"\b(?:dear|hi|hello)\s+(?:prof(?:essor)?\.?|dr\.?|doctor)\s+"
    r"([A-ZÀ-ỸĐ][\w'’\-]+(?:\s+[A-ZÀ-ỸĐ][\w'’\-]+)?)",
    re.IGNORECASE,
)
_STOP = frozenset({"with", "from", "that", "this", "their", "into", "using", "towards", "toward"})


def word_count(text: str) -> int:
    return len(_WORD.findall(text or ""))


def shingles(text: str, size: int = SHINGLE_SIZE) -> set[str]:
    words = fold(text).split()
    if len(words) < size:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i : i + size]) for i in range(len(words) - size + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_cliches(text: str) -> list[str]:
    hay = f" {fold(text)} "
    return [c for c in CLICHES if f" {fold(c)} " in hay]


def mentions_work(paragraph: str, work: dict[str, Any]) -> bool:
    """The paragraph names the work: its DOI, or at least half of the distinctive title words
    (four letters or more), and at least two of them for longer titles."""
    doi = str(work.get("doi") or "").lower()
    if doi and doi in paragraph.lower():
        return True
    title_words = {w for w in fold(work.get("title")).split() if len(w) > 3 and w not in _STOP}
    if not title_words:
        return False
    hits = len(title_words & set(fold(paragraph).split()))
    return hits / len(title_words) >= WORK_MENTION and hits >= min(2, len(title_words))


def content_hash(draft: OutreachDraft) -> str:
    material = json.dumps(
        [
            draft.subject,
            draft.body,
            draft.personal_paragraph,
            draft.cited_works,
            draft.is_follow_up,
        ],
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(material.encode()).hexdigest()


@dataclass
class CheckItem:
    key: str
    passed: bool
    params: dict[str, Any] = field(default_factory=dict)

    def out(self) -> dict[str, Any]:
        return {"key": self.key, "passed": self.passed, "params": self.params}


def greeting_check(body: str, professor: str) -> CheckItem:
    last = citations.surname_key(professor)
    greeted = [m.group(1) for m in _GREETING.finditer(body)]
    if greeted:
        passed = all(last in fold(g).split() for g in greeted)
    else:
        passed = last in fold(body).split()
    return CheckItem("professor_name", passed, {"expected": professor, "found": greeted})


def static_checks(
    draft: OutreachDraft, professor: str, other_bodies: list[tuple[str, str]]
) -> list[CheckItem]:
    """Checks that need no network: length, placeholders, personal paragraph, greeting,
    clichés and near-duplicates. ``other_bodies`` is [(draft id, body)] of the user's drafts."""
    body = draft.body or ""
    words = word_count(body)
    low, high = (
        (FOLLOW_UP_MIN_WORDS, FOLLOW_UP_MAX_WORDS) if draft.is_follow_up else (MIN_WORDS, MAX_WORDS)
    )
    items = [CheckItem("length", low <= words <= high, {"words": words, "min": low, "max": high})]
    placeholders = _PLACEHOLDER.findall(f"{draft.subject}\n{body}")
    items.append(CheckItem("placeholders", not placeholders, {"found": placeholders[:5]}))
    if not draft.is_follow_up:
        personal = draft.personal_paragraph or ""
        personal_words = word_count(personal)
        items.append(
            CheckItem(
                "personal_paragraph",
                personal_words >= MIN_PERSONAL_WORDS,
                {"words": personal_words, "min": MIN_PERSONAL_WORDS},
            )
        )
        in_body = bool(fold(personal)) and f" {fold(personal)} " in f" {fold(body)} "
        items.append(CheckItem("personal_in_body", in_body))
        cited = [w for w in draft.cited_works or [] if isinstance(w, dict)]
        mentioned = [w.get("title") for w in cited if mentions_work(personal, w)]
        items.append(
            CheckItem("personal_cites_work", bool(cited) and bool(mentioned), {"works": mentioned})
        )
    items.append(greeting_check(body, professor))
    found = find_cliches(f"{draft.subject}\n{body}")
    items.append(CheckItem("cliches", not found, {"found": found}))
    mine = shingles(body)
    best_id, best = None, 0.0
    for other_id, other_body in other_bodies:
        score = jaccard(mine, shingles(other_body))
        if score > best:
            best_id, best = other_id, score
    items.append(
        CheckItem(
            "near_duplicate",
            best < DUPLICATE_JACCARD,
            {"similarity": round(best, 3), "threshold": DUPLICATE_JACCARD, "draft_id": best_id},
        )
    )
    return items


async def cited_work_results(f: ScholarFetcher, works: list[dict[str, Any]]) -> list[dict]:
    out = []
    for i, w in enumerate(works, start=1):
        title = " ".join(str(w.get("title") or "").split())
        ref = citations.ParsedRef(
            index=i,
            raw=title,
            title=title or None,
            doi=crossref.normalize_doi(str(w.get("doi") or "")),
            check_authors=False,
        )
        result = await citations.check_reference(f, ref, fields=frozenset({"title", "doi"}))
        out.append(
            {
                "title": title,
                "status": result["status"],
                "reason": result["reason"],
                "match": result["match"],
                "mismatches": result["mismatches"],
            }
        )
    return out


async def run_checks(
    db: AsyncSession,
    draft: OutreachDraft,
    item: AdvisorWatchlist,
    other_bodies: list[tuple[str, str]],
) -> dict[str, Any]:
    items = static_checks(draft, item.display_name, other_bodies)
    warnings: list[dict[str, Any]] = []
    cited: list[dict[str, Any]] = []
    async with ScholarFetcher(db) as f:
        profile = await f.attempt(openalex.get_author(f, item.openalex_author_id), None)
        if not draft.is_follow_up:
            works = [w for w in draft.cited_works or [] if isinstance(w, dict)]
            cited = await cited_work_results(f, works)
            items.append(
                CheckItem(
                    "cited_works_exist",
                    bool(cited) and all(c["status"] in CITED_OK for c in cited),
                    {"statuses": [c["status"] for c in cited]},
                )
            )
        notes = f.notes()
    if profile is None:
        warnings.append({"key": "identity_unchecked", "params": {}})
    else:
        items.append(
            CheckItem(
                "identity",
                names_match(profile.display_name, item.display_name),
                {"openalex_name": profile.display_name, "source_url": profile.source_url},
            )
        )
        current = [i.name for i in profile.institutions]
        if item.institution_name and current and not orgs_overlap([item.institution_name], current):
            warnings.append(
                {
                    "key": "institution_changed",
                    "params": {
                        "saved": item.institution_name,
                        "openalex": current,
                        "source_url": profile.source_url,
                    },
                }
            )
    return {
        "passed": all(i.passed for i in items),
        "items": [i.out() for i in items],
        "warnings": warnings,
        "cited_works": cited,
        "word_count": word_count(draft.body or ""),
        "content_hash": content_hash(draft),
        "checked_at": datetime.now(UTC).isoformat(),
        "notes": notes,
    }


# ── Limits ───────────────────────────────────────────────────────────────────


async def active_threads(db: AsyncSession, user_id: Any) -> int:
    count = (
        await db.execute(
            select(func.count())
            .select_from(AdvisorWatchlist)
            .where(
                AdvisorWatchlist.user_id == user_id,
                AdvisorWatchlist.status.in_(ACTIVE_STATUSES),
            )
        )
    ).scalar()
    return int(count or 0)


async def new_contacts_today(db: AsyncSession, user_id: Any, today: date) -> int:
    """Professors first contacted today: contacted today, excluding today's follow-ups."""
    start = datetime.combine(today, time.min, tzinfo=UTC)
    followed_up = select(OutreachDraft.watchlist_id).where(
        OutreachDraft.user_id == user_id,
        OutreachDraft.is_follow_up.is_(True),
        OutreachDraft.marked_sent_at >= start,
    )
    count = (
        await db.execute(
            select(func.count())
            .select_from(AdvisorWatchlist)
            .where(
                AdvisorWatchlist.user_id == user_id,
                AdvisorWatchlist.last_contacted_on == today,
                AdvisorWatchlist.id.not_in(followed_up),
            )
        )
    ).scalar()
    return int(count or 0)


def limit_error(error: str, limit: int) -> HTTPException:
    return HTTPException(409, {"error": error, "limit": limit})


async def ensure_can_start_thread(db: AsyncSession, item: AdvisorWatchlist, today: date) -> None:
    """Moving a professor into an active thread: at most 30 active threads, and at most 5
    professors contacted for the first time per UTC day."""
    if item.status in ACTIVE_STATUSES:
        return
    if await active_threads(db, item.user_id) >= MAX_ACTIVE_THREADS:
        raise limit_error("active_thread_limit", MAX_ACTIVE_THREADS)
    if item.last_contacted_on is None and (
        await new_contacts_today(db, item.user_id, today) >= MAX_NEW_PER_DAY
    ):
        raise limit_error("daily_new_limit", MAX_NEW_PER_DAY)


def follow_up_open(first_sent_at: datetime | None, today: date) -> bool:
    if first_sent_at is None:
        return False
    days = (today - first_sent_at.astimezone(UTC).date()).days
    return FOLLOW_UP_MIN_DAYS <= days <= FOLLOW_UP_MAX_DAYS
