"""Advisor Finder score: a weighted sum whose weights are shown to the user (spec 4.1).

Topic fit uses the OpenAlex topic share of the author's recent work (works in the chosen topics
over the last three years divided by all their works in those years) instead of embedding
similarity over abstracts; the pgvector step is out of the MVP.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

CareerStage = Literal["early", "established", "unknown"]
CareerPref = Literal["any", "early", "established"]

WEIGHTS: dict[str, float] = {
    "topic_fit": 0.40,
    "recent_activity": 0.20,
    "active_grant": 0.15,
    "shortlist": 0.10,
    "career_stage": 0.10,
    "orcid_verified": 0.05,
}
# Papers in the last 24 months at which recent activity counts as full.
ACTIVITY_SATURATION = 20
# First listed work fewer than this many years ago: likely a student or postdoc, not shown.
MIN_PUBLISHING_YEARS = 6
# First listed work within this many years: early career (an OpenAlex-only proxy).
EARLY_CAREER_YEARS = 15


@dataclass(frozen=True)
class Components:
    topic_fit: float
    recent_activity: float
    active_grant: float
    shortlist: float
    career_stage: float
    orcid_verified: float

    def as_dict(self) -> dict[str, float]:
        return {k: round(v, 4) for k, v in asdict(self).items()}


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def score(c: Components) -> float:
    values = c.as_dict()
    return round(sum(WEIGHTS[k] * _clamp(values[k]) for k in WEIGHTS), 4)


def topic_fit(topic_works: int, recent_works: int) -> float:
    if topic_works <= 0:
        return 0.0
    if recent_works <= 0:
        return 1.0
    return _clamp(topic_works / recent_works)


def recent_activity(papers_24m: int) -> float:
    return _clamp(papers_24m / ACTIVITY_SATURATION)


def career_stage(first_year: int | None, earlier_unlisted: bool, this_year: int) -> CareerStage:
    if first_year is None:
        return "unknown"
    if earlier_unlisted or this_year - first_year > EARLY_CAREER_YEARS:
        return "established"
    return "early"


def likely_trainee(first_year: int | None, earlier_unlisted: bool, this_year: int) -> bool:
    return (
        first_year is not None
        and not earlier_unlisted
        and this_year - first_year < MIN_PUBLISHING_YEARS
    )


def career_match(pref: CareerPref, stage: CareerStage) -> float:
    return 1.0 if pref == "any" or pref == stage else 0.0
