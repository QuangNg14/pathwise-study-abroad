"""Financial-aid offer comparator. Pure Decimal math, no I/O.

Undergrad and Master's view ("net_cost"): costs minus grants, scholarships, tuition waivers and
stipends, per year and in total; loans and work are listed separately because they are repaid or
earned, not aid. PhD view ("phd_funding"): stipend and cash fellowships minus the cost of living,
fees and any tuition not waived. A year with no lines repeats the latest earlier year, and that
assumption is reported; aid in years beyond ``years_guaranteed`` is flagged.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

View = Literal["net_cost", "phd_funding"]

COST_KINDS = frozenset({"tuition", "fees", "housing", "insurance", "travel", "living"})
GIFT_KINDS = frozenset({"grant", "scholarship", "tuition_waiver"})
SELF_HELP_KINDS = frozenset({"loan", "work"})
LINE_KINDS = COST_KINDS | GIFT_KINDS | SELF_HELP_KINDS | {"stipend"}
LIVING_KINDS = frozenset({"living", "housing", "insurance", "travel"})
VIEW_LEVELS: dict[str, frozenset[str]] = {
    "net_cost": frozenset({"bachelor", "master"}),
    "phd_funding": frozenset({"phd"}),
}

ZERO = Decimal("0")
CENT = Decimal("0.01")
MONTHS = Decimal("12")


@dataclass(frozen=True)
class Line:
    year_index: int
    kind: str
    amount: Decimal


@dataclass(frozen=True)
class Offer:
    id: str
    label: str
    level: str
    currency: str
    duration_years: int
    assistantship: str
    years_guaranteed: int | None
    renewal_conditions: str | None
    assumptions: str | None
    lines: tuple[Line, ...]


def is_cost(kind: str) -> bool:
    return kind in COST_KINDS


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _sum(lines: list[Line], kinds: frozenset[str] | set[str]) -> Decimal:
    return sum((line.amount for line in lines if line.kind in kinds), ZERO)


def years_with_carry_forward(offer: Offer) -> tuple[list[list[Line]], list[dict[str, Any]]]:
    by_year: list[list[Line]] = [[] for _ in range(offer.duration_years)]
    for line in offer.lines:
        if 0 <= line.year_index < offer.duration_years:
            by_year[line.year_index].append(line)
    notes: list[dict[str, Any]] = []
    last: int | None = None
    for year in range(offer.duration_years):
        if by_year[year]:
            last = year
        elif last is not None:
            by_year[year] = list(by_year[last])
            notes.append({"code": "carried_forward", "year": year + 1, "from_year": last + 1})
    return by_year, notes


def _guaranteed(offer: Offer, year: int) -> bool | None:
    return None if offer.years_guaranteed is None else year < offer.years_guaranteed


def net_cost_row(lines: list[Line]) -> dict[str, Decimal]:
    costs = _sum(lines, COST_KINDS)
    gift_aid = _sum(lines, GIFT_KINDS)
    stipend = _sum(lines, {"stipend"})
    return {
        "costs": costs,
        "gift_aid": gift_aid,
        "stipend": stipend,
        "net_cost": costs - gift_aid - stipend,
        "loans": _sum(lines, {"loan"}),
        "work": _sum(lines, {"work"}),
    }


def phd_funding_row(lines: list[Line]) -> dict[str, Decimal]:
    stipend = _sum(lines, {"stipend"})
    other_income = _sum(lines, {"grant", "scholarship"})
    cost_of_living = _sum(lines, LIVING_KINDS)
    fees = _sum(lines, {"fees"})
    tuition_gap = max(ZERO, _sum(lines, {"tuition"}) - _sum(lines, {"tuition_waiver"}))
    net = stipend + other_income - cost_of_living - fees - tuition_gap
    return {
        "stipend": stipend,
        "other_income": other_income,
        "cost_of_living": cost_of_living,
        "fees": fees,
        "tuition_gap": tuition_gap,
        "net_stipend": net,
        "net_per_month": net / MONTHS,
        "loans": _sum(lines, {"loan"}),
        "work": _sum(lines, {"work"}),
    }


def _without_aid(view: View, lines: list[Line]) -> Decimal:
    """The year's bottom line if none of its aid came through."""
    costs = _sum(lines, COST_KINDS)
    return costs if view == "net_cost" else -costs


def _has_aid(lines: list[Line]) -> bool:
    return _sum(lines, GIFT_KINDS | {"stipend"}) > ZERO


def compare_offer(offer: Offer, view: View) -> dict[str, Any]:
    by_year, notes = years_with_carry_forward(offer)
    row_fn = net_cost_row if view == "net_cost" else phd_funding_row
    bottom = "net_cost" if view == "net_cost" else "net_stipend"
    years: list[dict[str, Any]] = []
    totals: dict[str, Decimal] = {}
    worst_case = ZERO
    for index, lines in enumerate(by_year):
        row = row_fn(lines)
        guaranteed = _guaranteed(offer, index)
        at_risk = guaranteed is False and _has_aid(lines)
        if at_risk:
            notes.append({"code": "aid_not_guaranteed", "year": index + 1, "from_year": None})
        worst_case += _without_aid(view, lines) if at_risk else row[bottom]
        for key, value in row.items():
            if key != "net_per_month":
                totals[key] = totals.get(key, ZERO) + value
        years.append(
            {
                "year": index + 1,
                "guaranteed": guaranteed,
                **{k: money(v) for k, v in row.items()},
            }
        )
    totals["if_unguaranteed_aid_lost"] = worst_case
    return {
        "offer_id": offer.id,
        "label": offer.label,
        "level": offer.level,
        "currency": offer.currency,
        "duration_years": offer.duration_years,
        "assistantship": offer.assistantship,
        "years_guaranteed": offer.years_guaranteed,
        "renewal_conditions": offer.renewal_conditions,
        "assumptions": offer.assumptions,
        "years": years,
        "totals": {k: money(v) for k, v in totals.items()},
        "notes": notes,
    }


def compare(offers: list[Offer], view: View) -> dict[str, Any]:
    chosen = [o for o in offers if o.level in VIEW_LEVELS[view]]
    return {
        "view": view,
        "mixed_currency": len({o.currency for o in chosen}) > 1,
        "offers": [compare_offer(o, view) for o in chosen],
    }
