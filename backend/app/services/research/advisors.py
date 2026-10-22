"""Advisor Finder and Lab Fit Card (spec 4.1 and 4.2).

Nothing here claims a professor is taking students: every result carries an evidence checklist
(lab page, prospective-students page, recent student coauthors) that the student verifies on
official pages. Same-name authors stay separate candidates, and every displayed fact carries
its source_url.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal
from urllib.parse import quote_plus

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.services import ai_gate
from app.services.interview_service import MODEL_NAME, InterviewService
from app.services.llm_client import anthropic_client
from app.services.research import scoring
from app.services.scholar import grants, openalex, orcid, semantic_scholar
from app.services.scholar.facts import Fact
from app.services.scholar.http import ScholarFetcher
from app.services.scholar.resolve import Record, name_parts, orgs_overlap, same_person

logger = logging.getLogger(__name__)

SEARCH_YEARS = 3
MAX_CANDIDATES = 200
RESULT_LIMIT = 25
# Grants and ORCID are looked up for the top candidates only, then the list is re-ranked.
DEEP_CHECKS = 10
CARD_WORKS = 10
CARD_WORKS_SCAN = 25
SUMMARY_WORKS = 8
MAX_TOKENS_SUMMARY = 1200


def evidence_checklist(name: str, institution: str | None) -> list[dict[str, str | None]]:
    where = institution or ""
    return [
        {
            "key": "lab_page",
            "search_url": "https://www.google.com/search?q="
            + quote_plus(f'"{name}" {where} lab'.strip()),
        },
        {
            "key": "prospective_students",
            "search_url": "https://www.google.com/search?q="
            + quote_plus(f'"{name}" {where} prospective students'.strip()),
        },
        {"key": "student_coauthors", "search_url": None},
    ]


def _grant_out(g: grants.Grant) -> dict[str, Any]:
    return {
        "agency": g.agency,
        "award_id": g.award_id,
        "title": g.title,
        "institution": g.institution,
        "start_date": g.start_date.isoformat() if g.start_date else None,
        "end_date": g.end_date.isoformat() if g.end_date else None,
        "source_url": g.source_url,
    }


def _institutions_out(p: openalex.AuthorProfile) -> list[dict[str, Any]]:
    return [
        {"name": i.name, "country_code": i.country_code, "source_url": i.source_url}
        for i in p.institutions
    ]


@dataclass
class Candidate:
    profile: openalex.AuthorProfile
    topic_works: int
    recent_works: int
    papers_24m: int
    stage: scoring.CareerStage
    on_shortlist: bool
    grants: list[grants.Grant] = field(default_factory=list)
    grants_checked: bool = False
    orcid_employment: orcid.Employment | None = None
    orcid_checked: bool = False

    def components(self, pref: scoring.CareerPref) -> scoring.Components:
        return scoring.Components(
            topic_fit=scoring.topic_fit(self.topic_works, self.recent_works),
            recent_activity=scoring.recent_activity(self.papers_24m),
            active_grant=1.0 if self.grants else 0.0,
            shortlist=1.0 if self.on_shortlist else 0.0,
            career_stage=scoring.career_match(pref, self.stage),
            orcid_verified=1.0 if self.orcid_employment else 0.0,
        )


def build_candidates(
    groups: list[tuple[str, str, int]],
    profiles: list[openalex.AuthorProfile],
    *,
    countries: list[str],
    shortlist: list[str],
    this_year: int,
) -> list[Candidate]:
    """One candidate per OpenAlex author id: authors who share a name are never merged."""
    by_id = {p.openalex_id: p for p in profiles}
    since = this_year - SEARCH_YEARS + 1
    out: list[Candidate] = []
    for author_id, _name, topic_works in groups:
        p = by_id.get(author_id)
        if p is None or not p.institutions:
            continue
        if countries and not any(i.country_code in countries for i in p.institutions):
            continue
        if scoring.likely_trainee(p.first_year, p.has_unlisted_earlier_works, this_year):
            continue
        out.append(
            Candidate(
                profile=p,
                topic_works=topic_works,
                recent_works=p.works_since(since),
                papers_24m=p.works_since(this_year - 1),
                stage=scoring.career_stage(p.first_year, p.has_unlisted_earlier_works, this_year),
                on_shortlist=bool(shortlist)
                and orgs_overlap([i.name for i in p.institutions], shortlist),
            )
        )
    return out


def rank(candidates: list[Candidate], pref: scoring.CareerPref) -> list[Candidate]:
    return sorted(
        candidates,
        key=lambda c: (scoring.score(c.components(pref)), c.topic_works),
        reverse=True,
    )


async def _deep_check(f: ScholarFetcher, c: Candidate, today: date) -> None:
    names = [i.name for i in c.profile.institutions]
    parts = name_parts(c.profile.display_name)
    if parts:
        nsf, nih = await asyncio.gather(
            f.attempt(grants.nsf_awards(f, *parts), None),
            f.attempt(grants.nih_projects(f, *parts), None),
        )
        found = [*(nsf or []), *(nih or [])]
        c.grants = grants.grants_for(found, c.profile.display_name, names, today)
        c.grants_checked = nsf is not None or nih is not None
    if c.profile.orcid:
        employments = await f.attempt(orcid.employments(f, c.profile.orcid), None)
        if employments is not None:
            c.orcid_checked = True
            c.orcid_employment = next(
                (e for e in employments if e.current and orgs_overlap([e.organization], names)),
                None,
            )


def candidate_facts(
    c: Candidate, topic_ids: list[str], since: int, this_year: int
) -> list[dict[str, str]]:
    p = c.profile
    works_url = (
        f"{openalex.SITE}/works?filter=author.id:{p.openalex_id},"
        f"topics.id:{'|'.join(topic_ids)},publication_year:>{since - 1}"
    )
    facts = [Fact("institution", i.name, i.source_url) for i in p.institutions[:2]]
    facts.append(Fact("topic_works", f"{c.topic_works}/{c.recent_works}", works_url))
    facts.append(Fact("recent_works", str(c.papers_24m), p.source_url))
    if p.h_index is not None:
        facts.append(Fact("h_index", str(p.h_index), p.source_url))
    if p.first_year is not None:
        facts.append(Fact("first_year", str(p.first_year), p.source_url))
    for g in c.grants[:2]:
        facts.append(Fact("active_grant", f"{g.agency} {g.award_id}", g.source_url))
    if c.orcid_employment is not None:
        e = c.orcid_employment
        facts.append(Fact("orcid_employment", e.organization, e.source_url))
    return [x.as_dict() for x in facts]


def candidate_out(
    c: Candidate, pref: scoring.CareerPref, topic_ids: list[str], this_year: int
) -> dict[str, Any]:
    p = c.profile
    components = c.components(pref)
    since = this_year - SEARCH_YEARS + 1
    return {
        "openalex_id": p.openalex_id,
        "display_name": p.display_name,
        "source_url": p.source_url,
        "institutions": _institutions_out(p),
        "orcid": p.orcid,
        "score": scoring.score(components),
        "components": components.as_dict(),
        "career_stage": c.stage,
        "facts": candidate_facts(c, topic_ids, since, this_year),
        "grants": [_grant_out(g) for g in c.grants],
        "checks": {"grants": c.grants_checked, "orcid": c.orcid_checked},
        "evidence_checklist": evidence_checklist(
            p.display_name, p.institutions[0].name if p.institutions else None
        ),
    }


async def suggest_topics(db: AsyncSession, query: str) -> dict[str, Any]:
    async with ScholarFetcher(db) as f:
        topics = await f.attempt(openalex.search_topics(f, query), [])
        notes = f.notes()
    return {
        "topics": [
            {
                "openalex_id": t.openalex_id,
                "display_name": t.display_name,
                "subfield": t.subfield,
                "field": t.field,
                "description": t.description,
                "works_count": t.works_count,
                "source_url": t.source_url,
            }
            for t in topics
        ],
        "notes": notes,
    }


async def search_advisors(
    db: AsyncSession,
    *,
    topic_ids: list[str],
    countries: list[str],
    shortlist: list[str],
    pref: scoring.CareerPref,
    today: date,
) -> dict[str, Any]:
    this_year = today.year
    since = this_year - SEARCH_YEARS + 1
    async with ScholarFetcher(db) as f:
        groups = await f.attempt(
            openalex.top_authors_for_topics(f, topic_ids, countries, since, limit=MAX_CANDIDATES),
            [],
        )
        profiles = (
            await f.attempt(openalex.get_authors(f, [g[0] for g in groups]), []) if groups else []
        )
        candidates = rank(
            build_candidates(
                groups, profiles, countries=countries, shortlist=shortlist, this_year=this_year
            ),
            pref,
        )
        await asyncio.gather(*(_deep_check(f, c, today) for c in candidates[:DEEP_CHECKS]))
        candidates = rank(candidates, pref)
        notes = f.notes()
    return {
        "candidates": [
            candidate_out(c, pref, topic_ids, this_year) for c in candidates[:RESULT_LIMIT]
        ],
        "weights": scoring.WEIGHTS,
        "deep_checked": DEEP_CHECKS,
        "since_year": since,
        "notes": notes,
        "openalex_unavailable": "openalex" in {n["source"] for n in notes},
    }


async def _likely_students(
    f: ScholarFetcher, profile: openalex.AuthorProfile, works: list[openalex.Work], this_year: int
) -> list[dict[str, Any]]:
    """Recurring same-institution coauthors whose first listed work is recent: a signal only."""
    home = {i.openalex_id for i in profile.institutions}
    counts: Counter[str] = Counter()
    for w in works:
        for a in w.authors:
            if (
                a.openalex_id
                and a.openalex_id != profile.openalex_id
                and home & set(a.institution_ids)
            ):
                counts[a.openalex_id] += 1
    recurring = [aid for aid, n in counts.most_common(15) if n >= 2]
    if not recurring:
        return []
    coauthors = await f.attempt(openalex.get_authors(f, recurring), [])
    out = [
        {
            "openalex_id": p.openalex_id,
            "display_name": p.display_name,
            "shared_works": counts[p.openalex_id],
            "first_year": p.first_year,
            "source_url": p.source_url,
        }
        for p in coauthors
        if scoring.likely_trainee(p.first_year, p.has_unlisted_earlier_works, this_year)
    ]
    return sorted(out, key=lambda s: s["shared_works"], reverse=True)


async def semantic_scholar_link(
    f: ScholarFetcher, profile: openalex.AuthorProfile, works: list[openalex.Work]
) -> semantic_scholar.S2AuthorProfile | None:
    """The S2 author for this OpenAlex author, linked only when both sources attribute the same
    DOI to a matching name (name + shared work) and no ORCID conflicts."""
    for doi in [w.doi for w in works if w.doi][:2]:
        paper = await f.attempt(semantic_scholar.paper_by_id(f, f"DOI:{doi}"), None)
        if paper is None:
            if semantic_scholar.SOURCE in f.unavailable:
                return None
            continue
        ours = Record("openalex", profile.display_name, orcid=profile.orcid, dois=frozenset({doi}))
        matches = [
            a
            for a in paper.authors
            if a.author_id
            and same_person(ours, Record("semantic_scholar", a.name, dois=frozenset({doi})))
        ]
        if len(matches) != 1:
            continue
        author_id = str(matches[0].author_id)
        s2 = await f.attempt(semantic_scholar.get_author(f, author_id), None)
        if s2 is None:
            return semantic_scholar.S2AuthorProfile(
                author_id=author_id,
                name=matches[0].name,
                affiliations=(),
                homepage=None,
                orcid=None,
                dblp_names=(),
                url=f"{semantic_scholar.SITE}/author/{author_id}",
            )
        if s2.orcid and profile.orcid and s2.orcid != profile.orcid:
            return None
        return s2
    return None


def _work_out(w: openalex.Work) -> dict[str, Any]:
    return {
        "openalex_id": w.openalex_id,
        "title": w.title,
        "year": w.year,
        "venue": w.venue,
        "doi": w.doi,
        "url": w.url,
        "arxiv_url": w.arxiv_url,
        "source_url": w.source_url,
    }


async def lab_card(db: AsyncSession, author_id: str, today: date) -> dict[str, Any]:
    this_year = today.year
    async with ScholarFetcher(db) as f:
        profile = await f.attempt(openalex.get_author(f, author_id), None)
        if profile is None:
            if openalex.SOURCE in f.unavailable:
                raise HTTPException(503, "OpenAlex is unavailable right now. Try again later.")
            raise HTTPException(404, "Author not found")
        works = await f.attempt(openalex.recent_works(f, author_id, limit=CARD_WORKS_SCAN), [])
        names = [i.name for i in profile.institutions]
        parts = name_parts(profile.display_name)
        nsf, nih, employments = await asyncio.gather(
            f.attempt(grants.nsf_awards(f, *parts), None) if parts else _none(),
            f.attempt(grants.nih_projects(f, *parts), None) if parts else _none(),
            f.attempt(orcid.employments(f, profile.orcid), None) if profile.orcid else _none(),
        )
        students = await _likely_students(f, profile, works, this_year)
        s2 = await semantic_scholar_link(f, profile, works)
        notes = f.notes()

    active = grants.grants_for([*(nsf or []), *(nih or [])], profile.display_name, names, today)
    p = profile
    metrics = [Fact("works_count", str(p.works_count), p.source_url)]
    if p.h_index is not None:
        metrics.append(Fact("h_index", str(p.h_index), p.source_url))
    metrics.append(Fact("recent_works", str(p.works_since(this_year - 1)), p.source_url))
    if p.first_year is not None:
        metrics.append(Fact("first_year", str(p.first_year), p.source_url))
    arxiv = [w.arxiv_url for w in works if w.arxiv_url][:5]
    return {
        "openalex_id": p.openalex_id,
        "display_name": p.display_name,
        "source_url": p.source_url,
        "orcid": p.orcid,
        "institutions": _institutions_out(p),
        "topics": list(p.topics),
        "metrics": [m.as_dict() for m in metrics],
        "career_stage": scoring.career_stage(p.first_year, p.has_unlisted_earlier_works, this_year),
        "works": [_work_out(w) for w in works[:CARD_WORKS]],
        "likely_students": students,
        "grants": [_grant_out(g) for g in active],
        "grants_checked": nsf is not None or nih is not None,
        "orcid_employments": [
            {
                "organization": e.organization,
                "role_title": e.role_title,
                "start_year": e.start_year,
                "end_year": e.end_year,
                "current": e.current,
                "source_url": e.source_url,
            }
            for e in (employments or [])[:5]
        ],
        "links": {
            "openalex": p.source_url,
            "orcid": f"https://orcid.org/{p.orcid}" if p.orcid else None,
            "semantic_scholar": s2.url if s2 else None,
            "dblp": [
                f"https://dblp.org/search?q={quote_plus(n)}" for n in (s2.dblp_names if s2 else ())
            ][:2],
            "arxiv": arxiv,
        },
        "evidence_checklist": evidence_checklist(p.display_name, names[0] if names else None),
        "notes": notes,
    }


async def _none() -> None:
    return None


SUMMARY_SYSTEM = (
    "You explain a researcher's recent papers to a student who plans to read them before "
    "writing to the researcher. Use only the papers given; do not invent results, methods or "
    "facts about the person. Never say whether the researcher is taking students and never "
    "mention personal traits. Write plainly for a non-native reader. Reply in strict JSON "
    "only. Do not use em dashes."
)


def summary_prompt(name: str, works: list[dict[str, Any]], language: Literal["vi", "en"]) -> str:
    lang = (
        "Vietnamese (plain, friendly, keep technical terms in English in brackets)"
        if (language == "vi")
        else "plain English"
    )
    papers = "\n\n".join(
        f"[{i + 1}] {w['title']} ({w.get('year') or 'n.d.'}, {w.get('venue') or 'venue unknown'})"
        f"\nAbstract: {w.get('abstract') or '(no abstract available; use the title only)'}"
        for i, w in enumerate(works)
    )
    return (
        f"RESEARCHER: {name}\n\nRECENT PAPERS:\n{papers}\n\n"
        f"Write in {lang}. Summarize what this researcher works on now in 120 to 180 words, "
        "naming the problems and methods. Then write exactly 3 specific questions a student "
        "could ask about these papers in an email (about the research, not about admission). "
        "Cite papers by their numbers.\n\n"
        "Reply with JSON of this exact shape:\n"
        '{"summary": "...", "questions": ["...", "...", "..."], "papers_used": [1, 2]}'
    )


def _clean(text: str) -> str:
    return " ".join(str(text).replace("\u2014", ", ").replace("\u2013", "-").split())


def parse_summary(data: dict[str, Any], works: list[dict[str, Any]]) -> dict[str, Any]:
    summary = _clean(data.get("summary") or "")
    questions = [_clean(q) for q in data.get("questions") or [] if str(q).strip()][:3]
    if not summary or len(questions) != 3:
        raise ValueError("incomplete summary")
    used = []
    for n in data.get("papers_used") or []:
        try:
            idx = int(n) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= idx < len(works) and idx not in used:
            used.append(idx)
    cited = [works[i] for i in (used or range(len(works)))]
    return {
        "summary": summary,
        "questions": questions,
        "cited_works": [
            {
                "title": w["title"],
                "year": w.get("year"),
                "url": w["url"],
                "source_url": w["source_url"],
            }
            for w in cited
        ],
    }


async def summary_works(db: AsyncSession, author_id: str, today: date) -> tuple[str, list[dict]]:
    """The researcher's name and up to SUMMARY_WORKS recent works with abstracts where known;
    Semantic Scholar fills missing abstracts when the author can be linked."""
    async with ScholarFetcher(db) as f:
        profile = await f.attempt(openalex.get_author(f, author_id), None)
        if profile is None:
            if openalex.SOURCE in f.unavailable:
                raise HTTPException(503, "OpenAlex is unavailable right now. Try again later.")
            raise HTTPException(404, "Author not found")
        works = await f.attempt(openalex.recent_works(f, author_id, limit=CARD_WORKS_SCAN), [])
        chosen = works[:SUMMARY_WORKS]
        abstracts = {w.openalex_id: w.abstract for w in chosen}
        if sum(1 for a in abstracts.values() if a) < 3:
            s2 = await semantic_scholar_link(f, profile, works)
            if s2 is not None:
                papers = await f.attempt(
                    semantic_scholar.author_papers(
                        f, s2.author_id, since_year=today.year - SEARCH_YEARS, limit=50
                    ),
                    [],
                )
                by_doi = {p.doi: p.abstract for p in papers if p.doi and p.abstract}
                for w in chosen:
                    if not abstracts[w.openalex_id] and w.doi in by_doi:
                        abstracts[w.openalex_id] = by_doi[w.doi]
    return profile.display_name, [
        {**_work_out(w), "abstract": abstracts[w.openalex_id]} for w in chosen
    ]


async def lab_summary(
    db: AsyncSession, user: User, author_id: str, language: Literal["vi", "en"], today: date
) -> dict[str, Any]:
    # Consent and budget first, so a refused call does no lookups.
    await ai_gate.ensure_ai_allowed(db, user)
    name, works = await summary_works(db, author_id, today)
    if not works:
        raise HTTPException(422, "No recent works to summarize for this author.")
    charge = await ai_gate.charge_ai_feature(db, user, "lab_summary", author_id)
    try:
        resp = await anthropic_client().messages.create(
            model=MODEL_NAME,
            max_tokens=MAX_TOKENS_SUMMARY,
            system=SUMMARY_SYSTEM,
            messages=[{"role": "user", "content": summary_prompt(name, works, language)}],
        )
        await ai_gate.track_anthropic_usage(db, resp)
        data = InterviewService._extract_json(InterviewService._extract_text(resp))
        result = parse_summary(data, works)
    except Exception as exc:
        logger.warning("lab summary failed: %s", type(exc).__name__)
        await ai_gate.refund_credits(db, charge)
        raise HTTPException(
            status_code=503,
            detail="Could not write the summary right now. You were not charged.",
        ) from exc
    return {**result, "language": language, "credits_charged": charge.cost}
