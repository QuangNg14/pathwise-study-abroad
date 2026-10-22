"""Undergrad admissions studio: Common App activity list, honors and the school-list builder.

The school list is rule-based and transparent: every band comes with the rules that produced
it, and there are no admission "chance" numbers. Selectivity comes from the College Scorecard
admission rate when available, otherwise from the curated international aid policy (the
need-blind and full-need schools are all highly selective), otherwise the school is unrated.
"""

import enum
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import ColumnElement, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.models.admissions import Activity, Honor
from app.models.catalog import Institution, Program
from app.models.consent import ConsentPurpose
from app.models.user import User
from app.services import scorecard
from app.services.consents import active_consent
from app.services.guardian import require_collection_allowed


class ActivityCategory(str, enum.Enum):
    """Common App activity types."""

    academic = "academic"
    art = "art"
    athletics_club = "athletics_club"
    athletics_jv_varsity = "athletics_jv_varsity"
    career_oriented = "career_oriented"
    community_service = "community_service"
    computer_technology = "computer_technology"
    cultural = "cultural"
    dance = "dance"
    debate_speech = "debate_speech"
    environmental = "environmental"
    family_responsibilities = "family_responsibilities"
    foreign_exchange = "foreign_exchange"
    foreign_language = "foreign_language"
    internship = "internship"
    journalism_publication = "journalism_publication"
    junior_rotc = "junior_rotc"
    lgbt = "lgbt"
    music_instrumental = "music_instrumental"
    music_vocal = "music_vocal"
    religious = "religious"
    research = "research"
    robotics = "robotics"
    school_spirit = "school_spirit"
    science_math = "science_math"
    social_justice = "social_justice"
    student_govt_politics = "student_govt_politics"
    theater_drama = "theater_drama"
    work_paid = "work_paid"
    other = "other"


HonorLevel = Literal["school", "provincial", "national", "international"]

# Common App grade levels are 9-12 plus post-graduate, stored as 13.
POST_GRADUATE = 13
GRADE_LEVELS = (9, 10, 11, 12, POST_GRADUATE)
MAX_ACTIVITIES = 10
MAX_HONORS = 5
LIMITS = {
    "activities": MAX_ACTIVITIES,
    "honors": MAX_HONORS,
    "role": 50,
    "org": 100,
    "desc_150": 150,
    "honor_title": 100,
    "hours_week": 168,
    "weeks_year": 52,
}


# ── Write gate ───────────────────────────────────────────────────────────────


async def ensure_can_write(db: AsyncSession, user: User) -> None:
    """Minors gate first (age is always asked first), then the journey_profile consent."""
    await require_collection_allowed(db, user)
    if await active_consent(db, user.id, ConsentPurpose.journey_profile) is None:
        raise HTTPException(status_code=403, detail="journey_consent_required")


# ── Activities and honors ────────────────────────────────────────────────────

_NOT_FOUND = {Activity: "activity_not_found", Honor: "honor_not_found"}
_CAPS = {Activity: (MAX_ACTIVITIES, "activity_limit"), Honor: (MAX_HONORS, "honor_limit")}


async def list_rows[R: (Activity, Honor)](
    db: AsyncSession, model: type[R], user_id: uuid.UUID
) -> list[R]:
    result = await db.execute(
        select(model).where(model.user_id == user_id).order_by(model.position, model.created_at)
    )
    return list(result.scalars().all())


async def get_owned[R: (Activity, Honor)](
    db: AsyncSession, model: type[R], user_id: uuid.UUID, row_id: uuid.UUID
) -> R:
    result = await db.execute(select(model).where(model.id == row_id, model.user_id == user_id))
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND[model])
    return row


async def _next_position(
    db: AsyncSession, model: type[Activity] | type[Honor], user_id: uuid.UUID
) -> int:
    cap, detail = _CAPS[model]
    count, highest = (
        await db.execute(
            select(func.count(), func.max(model.position)).where(model.user_id == user_id)
        )
    ).one()
    if count >= cap:
        raise HTTPException(status_code=409, detail=detail)
    return 0 if highest is None else int(highest) + 1


async def create_activity(db: AsyncSession, user_id: uuid.UUID, data: dict) -> Activity:
    position = await _next_position(db, Activity, user_id)
    row = Activity(user_id=user_id, position=position, **data)
    db.add(row)
    await db.flush()
    return row


async def create_honor(db: AsyncSession, user_id: uuid.UUID, data: dict) -> Honor:
    position = await _next_position(db, Honor, user_id)
    row = Honor(user_id=user_id, position=position, **data)
    db.add(row)
    await db.flush()
    return row


async def update_row(db: AsyncSession, row: Activity | Honor, data: dict) -> None:
    for key, value in data.items():
        setattr(row, key, value)
    await db.flush()


async def reorder_activities(
    db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID]
) -> list[Activity]:
    rows = await list_rows(db, Activity, user_id)
    by_id = {row.id: row for row in rows}
    if any(i not in by_id for i in ids):
        raise HTTPException(status_code=404, detail="activity_not_found")
    if len(ids) != len(set(ids)) or set(ids) != set(by_id):
        raise HTTPException(status_code=422, detail="order_mismatch")
    for index, activity_id in enumerate(ids):
        by_id[activity_id].position = index
    await db.flush()
    return [by_id[i] for i in ids]


def activity_out(row: Activity) -> dict:
    return {
        "id": str(row.id),
        "category": row.category,
        "role": row.role,
        "org": row.org,
        "grades": sorted(row.grades or []),
        "hours_week": row.hours_week,
        "weeks_year": row.weeks_year,
        "desc_150": row.desc_150,
        "impact_metric": row.impact_metric,
        "position": row.position,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def honor_out(row: Honor) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "level": row.level,
        "grades": sorted(row.grades or []),
        "position": row.position,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


# ── School-list builder (pure scoring) ───────────────────────────────────────

GpaBand = Literal["9_plus", "8_to_9", "7_to_8", "below_7"]
BudgetBand = Literal["under_15k", "15k_30k", "30k_50k", "50k_70k", "over_70k"]
Band = Literal["reach", "target", "likely", "unrated"]
Tier = Literal["most_selective", "highly_selective", "selective", "less_selective"]

# Academic strength 0-3 from the Vietnamese /10 GPA band (never self-converted to /4).
GPA_STRENGTH: dict[str, int] = {"9_plus": 3, "8_to_9": 2, "7_to_8": 1, "below_7": 0}
# Upper end of the family's yearly budget for all costs, in USD; None is open-ended.
BUDGET_CAP_USD: dict[str, int | None] = {
    "under_15k": 15_000,
    "15k_30k": 30_000,
    "30k_50k": 50_000,
    "50k_70k": 70_000,
    "over_70k": None,
}
AID_POLICIES = ("need_blind_full_need", "need_aware_full_need", "merit_only", "limited", "unknown")
FULL_NEED_POLICIES = frozenset({"need_blind_full_need", "need_aware_full_need"})
ENGLISH_FLOORS: dict[str, float] = {"ielts": 6.5, "toefl": 90, "duolingo": 120}
STRONG_SAT, LOW_SAT, STRONG_ACT, LOW_ACT = 1500, 1200, 34, 25
BAND_ORDER: tuple[Band, ...] = ("reach", "target", "likely", "unrated")
# Band by selectivity tier, indexed by academic strength 0..3.
BAND_TABLE: dict[Tier, tuple[Band, Band, Band, Band]] = {
    "most_selective": ("reach", "reach", "reach", "reach"),
    "highly_selective": ("reach", "reach", "reach", "target"),
    "selective": ("reach", "reach", "target", "target"),
    "less_selective": ("target", "target", "likely", "likely"),
}
HARDER: dict[Band, Band] = {"likely": "target", "target": "reach"}
AFFORDABLE = frozenset({"within_budget", "need_based_aid"})
MIN_AFFORDABLE_LIKELY = 3
CANDIDATE_LIMIT = 100


@dataclass(frozen=True)
class ExamScores:
    sat: int | None = None
    act: int | None = None
    ielts: float | None = None
    toefl: int | None = None
    duolingo: int | None = None


@dataclass(frozen=True)
class Applicant:
    gpa_band: str
    budget_band: str
    scores: ExamScores = field(default_factory=ExamScores)
    intended_fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class Candidate:
    institution_id: str
    name: str
    country: str
    intl_aid_policy: str = "unknown"
    city: str | None = None
    website: str | None = None
    source_url: str | None = None
    verified_at: str | None = None
    # (program name, field) of verified bachelor programs in the catalog.
    bachelor_programs: tuple[tuple[str, str | None], ...] = ()
    admission_rate: float | None = None
    size: int | None = None
    cost_of_attendance_usd: int | None = None


def rule(code: str, **params: str | int | float) -> dict:
    return {"code": code, "params": params}


def academic_strength(applicant: Applicant) -> tuple[int, list[dict]]:
    base = GPA_STRENGTH[applicant.gpa_band]
    rules = [rule("gpa_strength", gpa_band=applicant.gpa_band, strength=base)]
    s = applicant.scores
    strong = (s.sat is not None and s.sat >= STRONG_SAT) or (
        s.act is not None and s.act >= STRONG_ACT
    )
    low = (s.sat is not None and s.sat < LOW_SAT) or (s.act is not None and s.act < LOW_ACT)
    strength = base
    if strong:
        strength = min(3, base + 1)
        rules.append(rule("test_strong", strength=strength))
    elif low:
        strength = max(0, base - 1)
        rules.append(rule("test_low", strength=strength))
    for test, floor in ENGLISH_FLOORS.items():
        score = getattr(s, test)
        if score is not None and score < floor:
            rules.append(rule("english_below_floor", test=test, score=score, floor=floor))
    return strength, rules


def selectivity(candidate: Candidate) -> tuple[Tier | None, dict]:
    rate = candidate.admission_rate
    if rate is not None:
        tier: Tier = (
            "most_selective"
            if rate < 0.10
            else "highly_selective"
            if rate < 0.25
            else "selective"
            if rate < 0.50
            else "less_selective"
        )
        return tier, rule("admit_rate", rate_pct=round(rate * 100, 1), tier=tier)
    if candidate.intl_aid_policy == "need_blind_full_need":
        return "most_selective", rule("selectivity_proxy_need_blind", tier="most_selective")
    if candidate.intl_aid_policy == "need_aware_full_need":
        return "highly_selective", rule("selectivity_proxy_full_need", tier="highly_selective")
    return None, rule("no_selectivity_data")


def _matched_programs(candidate: Candidate, wanted: tuple[str, ...]) -> list[str]:
    terms = [w.lower() for w in wanted]
    return [
        name
        for name, program_field in candidate.bachelor_programs
        if any(t in name.lower() or (program_field and t in program_field.lower()) for t in terms)
    ]


def score_school(applicant: Applicant, strength: int, candidate: Candidate) -> dict:
    rules: list[dict] = []
    tier, tier_rule = selectivity(candidate)
    rules.append(tier_rule)
    band: Band = "unrated"
    if tier is not None:
        band = BAND_TABLE[tier][strength]
        rules.append(rule("band_table", tier=tier, strength=strength, band=band))

    policy = candidate.intl_aid_policy if candidate.intl_aid_policy in AID_POLICIES else "unknown"
    rules.append(rule(f"aid_{policy}"))

    cap = BUDGET_CAP_USD[applicant.budget_band]
    cost = candidate.cost_of_attendance_usd
    if cost is None:
        affordability = "unknown"
        rules.append(rule("cost_unknown"))
    else:
        rules.append(rule("cost_of_attendance", usd=cost))
        if cap is None or cost <= cap:
            affordability = "within_budget"
        elif policy in FULL_NEED_POLICIES:
            affordability = "need_based_aid"
            rules.append(rule("over_budget_full_need", usd=cost, budget=cap))
        else:
            affordability = "over_budget"
            rules.append(rule("over_budget", usd=cost, budget=cap))

    if policy == "need_aware_full_need" and affordability == "need_based_aid" and band in HARDER:
        harder = HARDER[band]
        rules.append({"code": "need_aware_shift", "params": {"from": band, "to": harder}})
        band = harder
    if band == "likely" and affordability == "over_budget":
        rules.append(rule("likely_not_affordable"))

    matched: list[str] = []
    if applicant.intended_fields:
        matched = _matched_programs(candidate, applicant.intended_fields)
        if matched:
            rules.append(rule("field_match", programs=", ".join(matched[:3])))
        else:
            rules.append(rule("field_not_listed"))
    elif not candidate.bachelor_programs:
        rules.append(rule("no_bachelor_listed"))

    return {
        "institution_id": candidate.institution_id,
        "name": candidate.name,
        "country": candidate.country,
        "city": candidate.city,
        "website": candidate.website,
        "source_url": candidate.source_url,
        "verified_at": candidate.verified_at,
        "intl_aid_policy": policy,
        "band": band,
        "affordability": affordability,
        "admission_rate": candidate.admission_rate,
        "size": candidate.size,
        "cost_of_attendance_usd": cost,
        "matched_programs": matched,
        "rules": rules,
    }


def score_school_list(
    applicant: Applicant, candidates: list[Candidate], scorecard_state: str
) -> dict:
    """Deterministic bands with every fired rule; no chance percentages."""
    strength, profile_rules = academic_strength(applicant)
    schools = [score_school(applicant, strength, c) for c in candidates]
    schools.sort(
        key=lambda s: (BAND_ORDER.index(s["band"]), not s["matched_programs"], s["name"].lower())
    )

    counts = Counter(s["band"] for s in schools)
    affordable_likely = sum(
        1 for s in schools if s["band"] == "likely" and s["affordability"] in AFFORDABLE
    )
    list_rules = [
        rule(
            "balance_guide",
            reach=counts["reach"],
            target=counts["target"],
            likely=counts["likely"],
            unrated=counts["unrated"],
        )
    ]
    if affordable_likely < MIN_AFFORDABLE_LIKELY:
        list_rules.append(rule("few_affordable_likely", count=affordable_likely))

    notes = [rule("not_a_chance"), rule("net_price_us_citizens_only"), rule("verify_each_cycle")]
    if scorecard_state == "disabled":
        notes.append(rule("scorecard_disabled"))
    elif scorecard_state == "unavailable":
        notes.append(rule("scorecard_unavailable"))

    return {
        "academic_strength": strength,
        "profile_rules": profile_rules,
        "schools": schools,
        "list_rules": list_rules,
        "notes": notes,
        "scorecard": scorecard_state,
    }


# ── School-list builder (catalog and Scorecard) ──────────────────────────────


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_any(column: InstrumentedAttribute, terms: tuple[str, ...]) -> ColumnElement[bool]:
    return or_(*[column.ilike(f"%{_escape_like(t)}%", escape="\\") for t in terms])


async def load_candidates(
    db: AsyncSession,
    *,
    countries: tuple[str, ...],
    intended_fields: tuple[str, ...],
    institution_ids: tuple[uuid.UUID, ...],
) -> tuple[list[Institution], dict[uuid.UUID, list[tuple[str, str | None]]]]:
    """Verified institutions (explicit ids win over the country filter) and their verified
    bachelor programs. Field matches and curated aid policies sort first under the cap."""
    bachelor = (Program.level == "bachelor", Program.verified_at.is_not(None))
    stmt = select(Institution).where(Institution.verified_at.is_not(None))
    if institution_ids:
        stmt = stmt.where(Institution.id.in_(institution_ids))
    elif countries:
        stmt = stmt.where(Institution.country.in_(countries))
    order: list = []
    if intended_fields:
        field_match = exists().where(
            Program.institution_id == Institution.id,
            *bachelor,
            or_(
                _like_any(Program.field, intended_fields), _like_any(Program.name, intended_fields)
            ),
        )
        order.append(case((field_match, 0), else_=1))
    order.append(case((Institution.intl_aid_policy == "unknown", 1), else_=0))
    order.append(Institution.name)
    result = await db.execute(stmt.order_by(*order).limit(CANDIDATE_LIMIT))
    institutions = list(result.scalars().all())

    programs: dict[uuid.UUID, list[tuple[str, str | None]]] = defaultdict(list)
    if institutions:
        rows = await db.execute(
            select(Program.institution_id, Program.name, Program.field)
            .where(Program.institution_id.in_([i.id for i in institutions]), *bachelor)
            .order_by(Program.name)
        )
        for institution_id, name, program_field in rows.all():
            programs[institution_id].append((name, program_field))
    return institutions, programs


async def suggest_school_list(
    db: AsyncSession,
    applicant: Applicant,
    *,
    countries: tuple[str, ...] = (),
    institution_ids: tuple[uuid.UUID, ...] = (),
) -> dict:
    institutions, programs = await load_candidates(
        db,
        countries=countries,
        intended_fields=applicant.intended_fields,
        institution_ids=institution_ids,
    )
    unitids = [i.scorecard_unitid for i in institutions if i.scorecard_unitid is not None]
    facts, state = await scorecard.scorecard_facts(db, unitids)
    candidates = []
    for inst in institutions:
        fact = facts.get(inst.scorecard_unitid) if inst.scorecard_unitid is not None else None
        candidates.append(
            Candidate(
                institution_id=str(inst.id),
                name=inst.name,
                country=inst.country,
                intl_aid_policy=inst.intl_aid_policy,
                city=inst.city,
                website=inst.website,
                source_url=inst.source_url,
                verified_at=inst.verified_at.date().isoformat() if inst.verified_at else None,
                bachelor_programs=tuple(programs.get(inst.id, [])),
                admission_rate=fact.admission_rate if fact else None,
                size=fact.size if fact else None,
                cost_of_attendance_usd=fact.cost_of_attendance_usd if fact else None,
            )
        )
    result = score_school_list(applicant, candidates, state)
    result["truncated"] = len(institutions) >= CANDIDATE_LIMIT
    return result
