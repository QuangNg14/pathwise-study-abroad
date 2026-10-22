"""Aid offer comparator math (pure Decimal functions)."""

from __future__ import annotations

from decimal import Decimal

from app.services.applications.funding import Line, Offer, compare, compare_offer, is_cost


def _offer(level: str, duration: int, lines: list[tuple[int, str, str]], **kw) -> Offer:
    return Offer(
        id="o1",
        label=kw.get("label", "Offer"),
        level=level,
        currency=kw.get("currency", "USD"),
        duration_years=duration,
        assistantship=kw.get("assistantship", "none"),
        years_guaranteed=kw.get("years_guaranteed"),
        renewal_conditions=None,
        assumptions="Rent shared with two roommates",
        lines=tuple(Line(year, kind, Decimal(amount)) for year, kind, amount in lines),
    )


def test_cost_kinds() -> None:
    assert is_cost("tuition") and is_cost("living")
    assert not is_cost("scholarship") and not is_cost("loan") and not is_cost("stipend")


def test_net_cost_subtracts_gift_aid_and_lists_loans_and_work_separately() -> None:
    offer = _offer(
        "bachelor",
        2,
        [
            (0, "tuition", "58000.10"),
            (0, "fees", "1999.95"),
            (0, "housing", "12000"),
            (0, "grant", "30000"),
            (0, "scholarship", "5000.05"),
            (0, "tuition_waiver", "1000"),
            (0, "loan", "5500"),
            (0, "work", "3000"),
            (1, "tuition", "60000"),
            (1, "grant", "30000"),
        ],
    )
    result = compare_offer(offer, "net_cost")
    year1, year2 = result["years"]
    assert year1["costs"] == Decimal("72000.05")
    assert year1["gift_aid"] == Decimal("36000.05")
    assert year1["net_cost"] == Decimal("36000.00")
    assert year1["loans"] == Decimal("5500.00") and year1["work"] == Decimal("3000.00")
    assert year2["net_cost"] == Decimal("30000.00") and year2["loans"] == Decimal("0.00")
    assert result["totals"]["net_cost"] == Decimal("66000.00")
    assert result["totals"]["loans"] == Decimal("5500.00")
    assert result["notes"] == []
    assert result["assumptions"] == "Rent shared with two roommates"


def test_missing_years_repeat_the_latest_year_and_say_so() -> None:
    offer = _offer("master", 3, [(0, "tuition", "40000"), (0, "scholarship", "10000")])
    result = compare_offer(offer, "net_cost")
    assert [y["net_cost"] for y in result["years"]] == [Decimal("30000.00")] * 3
    assert result["totals"]["net_cost"] == Decimal("90000.00")
    assert result["notes"] == [
        {"code": "carried_forward", "year": 2, "from_year": 1},
        {"code": "carried_forward", "year": 3, "from_year": 1},
    ]


def test_aid_beyond_guaranteed_years_is_flagged_with_a_worst_case() -> None:
    offer = _offer(
        "master",
        2,
        [(0, "tuition", "40000"), (0, "scholarship", "10000")],
        years_guaranteed=1,
    )
    result = compare_offer(offer, "net_cost")
    assert [y["guaranteed"] for y in result["years"]] == [True, False]
    assert {"code": "aid_not_guaranteed", "year": 2, "from_year": None} in result["notes"]
    assert result["totals"]["net_cost"] == Decimal("60000.00")
    assert result["totals"]["if_unguaranteed_aid_lost"] == Decimal("70000.00")


def test_phd_net_stipend_after_cost_of_living_and_tuition_gap() -> None:
    offer = _offer(
        "phd",
        5,
        [
            (0, "stipend", "36000"),
            (0, "scholarship", "2000"),
            (0, "tuition", "50000"),
            (0, "tuition_waiver", "45000"),
            (0, "fees", "1200.50"),
            (0, "housing", "18000"),
            (0, "living", "9000"),
            (0, "insurance", "1500"),
            (0, "loan", "1000"),
        ],
        years_guaranteed=5,
        assistantship="ra",
    )
    year = compare_offer(offer, "phd_funding")["years"][0]
    assert year["stipend"] == Decimal("36000.00")
    assert year["other_income"] == Decimal("2000.00")
    assert year["cost_of_living"] == Decimal("28500.00")
    assert year["tuition_gap"] == Decimal("5000.00")
    assert year["net_stipend"] == Decimal("3299.50")
    assert year["net_per_month"] == Decimal("274.96")
    assert year["loans"] == Decimal("1000.00")
    assert year["guaranteed"] is True


def test_phd_full_waiver_has_no_gap_and_totals_cover_every_year() -> None:
    offer = _offer(
        "phd",
        4,
        [
            (0, "stipend", "40000"),
            (0, "tuition", "30000"),
            (0, "tuition_waiver", "35000"),
            (0, "living", "30000"),
        ],
        years_guaranteed=2,
    )
    result = compare_offer(offer, "phd_funding")
    assert result["years"][0]["tuition_gap"] == Decimal("0.00")
    assert result["totals"]["net_stipend"] == Decimal("40000.00")
    # Years 3 and 4 lose the stipend and the waiver in the worst case.
    assert result["totals"]["if_unguaranteed_aid_lost"] == Decimal("-100000.00")
    assert "net_per_month" not in result["totals"]


def test_compare_picks_offers_for_the_view_and_flags_mixed_currency() -> None:
    offers = [
        _offer("master", 1, [(0, "tuition", "1")], currency="USD"),
        _offer("bachelor", 1, [(0, "tuition", "1")], currency="EUR"),
        _offer("phd", 1, [(0, "stipend", "1")]),
    ]
    net = compare(offers, "net_cost")
    assert [o["level"] for o in net["offers"]] == ["master", "bachelor"]
    assert net["mixed_currency"] is True
    phd = compare(offers, "phd_funding")
    assert [o["level"] for o in phd["offers"]] == ["phd"] and phd["mixed_currency"] is False
