"""School-list builder: deterministic rule-based bands, aid-policy labels, the US-citizen net
price note, and College Scorecard use only with a key (mocked transport, no network)."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from sqlalchemy.dialects import postgresql

from app.auth.clerk import get_current_user
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.catalog import Institution
from app.rate_limit import limiter
from app.services import admissions, scorecard
from app.services.admissions import Applicant, Candidate, ExamScores, score_school_list

from .conftest import make_user


def res(*, scalars=(), rows=()) -> MagicMock:
    r = MagicMock()
    r.scalars.return_value.all.return_value = list(scalars)
    r.all.return_value = list(rows)
    return r


class FakeDB:
    def __init__(self, *results: MagicMock):
        self.results = list(results)
        self.sql: list[str] = []
        self.commit = AsyncMock()

    async def execute(self, stmt, params=None):
        self.sql.append(" ".join(str(stmt.compile(dialect=postgresql.dialect())).split()))
        return self.results.pop(0) if self.results else res()


def cand(name: str = "Example College", **kw) -> Candidate:
    return Candidate(institution_id=str(uuid.uuid4()), name=name, country="US", **kw)


def codes(item: dict) -> list[str]:
    return [r["code"] for r in item["rules"]]


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield
    limiter.reset()


# ── Pure scoring ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("gpa", "rate", "band"),
    [
        ("9_plus", 0.05, "reach"),
        ("below_7", 0.05, "reach"),
        ("9_plus", 0.20, "target"),
        ("8_to_9", 0.20, "reach"),
        ("8_to_9", 0.40, "target"),
        ("7_to_8", 0.40, "reach"),
        ("8_to_9", 0.70, "likely"),
        ("7_to_8", 0.70, "target"),
        ("below_7", 0.70, "target"),
    ],
)
def test_band_table_is_deterministic(gpa, rate, band) -> None:
    applicant = Applicant(gpa_band=gpa, budget_band="over_70k")
    first = score_school_list(applicant, [cand(admission_rate=rate)], "used")
    again = score_school_list(applicant, [cand(admission_rate=rate)], "used")
    school = first["schools"][0]
    assert school["band"] == band
    assert {k: v for k, v in school.items() if k != "institution_id"} == {
        k: v for k, v in again["schools"][0].items() if k != "institution_id"
    }
    assert "admit_rate" in codes(school) and "band_table" in codes(school)


def test_tests_shift_academic_strength() -> None:
    strong = Applicant(gpa_band="8_to_9", budget_band="over_70k", scores=ExamScores(sat=1520))
    out = score_school_list(strong, [cand(admission_rate=0.20)], "used")
    assert out["academic_strength"] == 3
    assert out["schools"][0]["band"] == "target"
    assert [r["code"] for r in out["profile_rules"]] == ["gpa_strength", "test_strong"]

    low = Applicant(gpa_band="8_to_9", budget_band="over_70k", scores=ExamScores(act=22))
    out = score_school_list(low, [cand(admission_rate=0.40)], "used")
    assert out["academic_strength"] == 1 and out["schools"][0]["band"] == "reach"


def test_english_below_common_floor_is_flagged_not_banded() -> None:
    applicant = Applicant(
        gpa_band="9_plus", budget_band="over_70k", scores=ExamScores(ielts=6.0, toefl=95)
    )
    out = score_school_list(applicant, [cand(admission_rate=0.70)], "used")
    flagged = [r for r in out["profile_rules"] if r["code"] == "english_below_floor"]
    assert flagged == [
        {"code": "english_below_floor", "params": {"test": "ielts", "score": 6.0, "floor": 6.5}}
    ]
    assert out["schools"][0]["band"] == "likely"


def test_aid_policy_proxies_without_scorecard() -> None:
    applicant = Applicant(gpa_band="9_plus", budget_band="15k_30k")
    out = score_school_list(
        applicant,
        [
            cand("A Need Blind", intl_aid_policy="need_blind_full_need"),
            cand("B Need Aware", intl_aid_policy="need_aware_full_need"),
            cand("C Merit", intl_aid_policy="merit_only"),
            cand("D Mystery", intl_aid_policy="something_else"),
        ],
        "disabled",
    )
    by_name = {s["name"]: s for s in out["schools"]}
    assert by_name["A Need Blind"]["band"] == "reach"
    assert "selectivity_proxy_need_blind" in codes(by_name["A Need Blind"])
    assert "aid_need_blind_full_need" in codes(by_name["A Need Blind"])
    assert by_name["B Need Aware"]["band"] == "target"
    assert "aid_need_aware_full_need" in codes(by_name["B Need Aware"])
    assert by_name["C Merit"]["band"] == "unrated"
    assert "no_selectivity_data" in codes(by_name["C Merit"])
    assert "aid_merit_only" in codes(by_name["C Merit"])
    assert by_name["D Mystery"]["intl_aid_policy"] == "unknown"
    assert "aid_unknown" in codes(by_name["D Mystery"])
    for school in out["schools"]:
        assert school["affordability"] == "unknown" and "cost_unknown" in codes(school)
    assert [r["code"] for r in out["notes"]][-1] == "scorecard_disabled"


def test_every_school_labels_exactly_one_aid_policy() -> None:
    schools = [cand(intl_aid_policy=p) for p in admissions.AID_POLICIES]
    out = score_school_list(Applicant(gpa_band="8_to_9", budget_band="30k_50k"), schools, "used")
    for school in out["schools"]:
        aid = [c for c in codes(school) if c.startswith("aid_")]
        assert aid == [f"aid_{school['intl_aid_policy']}"]


def test_cost_of_attendance_against_budget() -> None:
    applicant = Applicant(gpa_band="8_to_9", budget_band="30k_50k")
    out = score_school_list(
        applicant,
        [
            cand("Affordable", admission_rate=0.6, cost_of_attendance_usd=42_000),
            cand("Pricey", admission_rate=0.6, cost_of_attendance_usd=80_000),
            cand(
                "Full Need",
                admission_rate=0.6,
                cost_of_attendance_usd=85_000,
                intl_aid_policy="need_blind_full_need",
            ),
        ],
        "used",
    )
    by_name = {s["name"]: s for s in out["schools"]}
    assert by_name["Affordable"]["affordability"] == "within_budget"
    assert by_name["Pricey"]["affordability"] == "over_budget"
    assert "over_budget" in codes(by_name["Pricey"])
    assert "likely_not_affordable" in codes(by_name["Pricey"])
    assert by_name["Full Need"]["affordability"] == "need_based_aid"
    assert "over_budget_full_need" in codes(by_name["Full Need"])
    assert out["list_rules"][0]["params"] == {"reach": 0, "target": 0, "likely": 3, "unrated": 0}
    assert {"code": "few_affordable_likely", "params": {"count": 2}} in out["list_rules"]


def test_need_aware_school_is_one_band_harder_when_aid_is_needed() -> None:
    applicant = Applicant(gpa_band="9_plus", budget_band="under_15k")
    school = score_school_list(
        applicant,
        [
            cand(
                admission_rate=0.6,
                cost_of_attendance_usd=80_000,
                intl_aid_policy="need_aware_full_need",
            )
        ],
        "used",
    )["schools"][0]
    assert school["band"] == "target"
    assert {"code": "need_aware_shift", "params": {"from": "likely", "to": "target"}} in school[
        "rules"
    ]


def test_net_price_is_never_returned_and_note_is_explicit() -> None:
    out = score_school_list(
        Applicant(gpa_band="8_to_9", budget_band="30k_50k"),
        [cand(admission_rate=0.3, cost_of_attendance_usd=60_000)],
        "used",
    )
    assert {"code": "net_price_us_citizens_only", "params": {}} in out["notes"]
    assert {"code": "not_a_chance", "params": {}} in out["notes"]
    dumped = json.dumps(out)
    assert 'net_price"' not in dumped and "avg_net_price" not in dumped
    for school in out["schools"]:
        assert not [k for k in school if "chance" in k or "probab" in k or "net_price" in k]
    assert out["schools"][0]["cost_of_attendance_usd"] == 60_000


def test_field_match_rules_and_ordering() -> None:
    applicant = Applicant(
        gpa_band="8_to_9", budget_band="over_70k", intended_fields=("computer science",)
    )
    out = score_school_list(
        applicant,
        [
            cand("Zeta", admission_rate=0.4, bachelor_programs=(("BSc CS", "Computer Science"),)),
            cand("Alpha", admission_rate=0.4, bachelor_programs=(("BA History", "History"),)),
            cand("Beta", admission_rate=0.05),
        ],
        "used",
    )
    assert [s["name"] for s in out["schools"]] == ["Beta", "Zeta", "Alpha"]
    zeta, alpha = out["schools"][1], out["schools"][2]
    assert zeta["matched_programs"] == ["BSc CS"] and "field_match" in codes(zeta)
    assert "field_not_listed" in codes(alpha)

    no_fields = score_school_list(
        Applicant(gpa_band="8_to_9", budget_band="over_70k"), [cand()], "used"
    )
    assert "no_bachelor_listed" in codes(no_fields["schools"][0])


# ── College Scorecard ────────────────────────────────────────────────────────


@pytest.fixture
def no_network(monkeypatch):
    def _boom():
        raise AssertionError("Scorecard must not be called")

    monkeypatch.setattr(scorecard, "_client", _boom)


async def test_no_scorecard_call_without_key(monkeypatch, no_network) -> None:
    monkeypatch.setattr(get_settings(), "scorecard_api_key", "")
    db = FakeDB()
    facts, state = await scorecard.scorecard_facts(db, [166027, 130794])
    assert (facts, state) == ({}, "disabled")
    assert db.sql == []


def _mock_client(handler, seen: list):
    def _factory():
        def _record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        return httpx.AsyncClient(
            transport=httpx.MockTransport(_record), headers={"User-Agent": scorecard.USER_AGENT}
        )

    return _factory


async def test_scorecard_fetch_parses_and_caches(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "scorecard_api_key", "test-key")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 166027,
                        scorecard.FIELD_ADMISSION_RATE: 0.0324,
                        scorecard.FIELD_SIZE: 7100,
                        scorecard.FIELD_COST: 82866,
                    }
                ]
            },
        )

    monkeypatch.setattr(scorecard, "_client", _mock_client(handler, seen))
    db = FakeDB(res(rows=[]))
    facts, state = await scorecard.scorecard_facts(db, [166027, 999999])
    assert state == "used"
    assert facts == {
        166027: scorecard.ScorecardFacts(
            admission_rate=0.0324, size=7100, cost_of_attendance_usd=82866
        )
    }
    request = seen[0]
    assert request.url.host == "api.data.gov"
    assert request.headers["x-api-key"] == "test-key"
    assert "test-key" not in str(request.url)
    assert request.url.params["id"] == "166027,999999"
    assert "net_price" not in request.url.params["fields"]
    assert request.headers["user-agent"].startswith("PathwisePrep/")
    inserts = [s for s in db.sql if s.startswith("INSERT INTO external_api_cache")]
    assert len(inserts) == 2 and all("ON CONFLICT (key) DO UPDATE" in s for s in inserts)


async def test_scorecard_cache_hit_skips_network(monkeypatch, no_network) -> None:
    monkeypatch.setattr(get_settings(), "scorecard_api_key", "test-key")
    cached = {"admission_rate": 0.5, "size": 1000, "cost_of_attendance_usd": 40000}
    db = FakeDB(res(rows=[(scorecard.cache_key(1), cached), (scorecard.cache_key(2), None)]))
    facts, state = await scorecard.scorecard_facts(db, [1, 2])
    assert state == "used"
    assert facts == {1: scorecard.ScorecardFacts(0.5, 1000, 40000)}
    assert "external_api_cache.expires_at > " in db.sql[0]


async def test_scorecard_failure_degrades(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "scorecard_api_key", "test-key")
    seen: list = []
    monkeypatch.setattr(scorecard, "_client", _mock_client(lambda r: httpx.Response(503), seen))
    db = FakeDB(res(rows=[]))
    facts, state = await scorecard.scorecard_facts(db, [1])
    assert (facts, state) == ({}, "unavailable")
    assert not any(s.startswith("INSERT") for s in db.sql)


def test_parse_row_rejects_out_of_range_values() -> None:
    facts = scorecard.parse_row(
        {scorecard.FIELD_ADMISSION_RATE: 1.7, scorecard.FIELD_SIZE: True, scorecard.FIELD_COST: 0}
    )
    assert facts == scorecard.ScorecardFacts()


# ── Endpoint ─────────────────────────────────────────────────────────────────


@pytest.fixture
def allowed(monkeypatch):
    monkeypatch.setattr(get_settings(), "feature_undergrad", "on")
    monkeypatch.setattr(get_settings(), "scorecard_api_key", "")

    async def _status(db, user):
        return "adult"

    async def _consent(db, user_id, purpose):
        return SimpleNamespace(id=uuid.uuid4())

    monkeypatch.setattr("app.services.guardian.minor_status", _status)
    monkeypatch.setattr("app.services.admissions.active_consent", _consent)
    yield
    app.dependency_overrides.clear()


async def test_suggest_endpoint_uses_verified_catalog(client, allowed, no_network) -> None:
    harvard = Institution(
        id=uuid.uuid4(),
        name="Harvard University",
        country="US",
        intl_aid_policy="need_blind_full_need",
        scorecard_unitid=166027,
        verified_at=datetime.now(UTC) - timedelta(days=10),
        source_url="https://college.harvard.edu/financial-aid",
    )
    db = FakeDB(
        res(scalars=[harvard]),
        res(rows=[(harvard.id, "AB Computer Science", "Computer Science")]),
    )
    app.dependency_overrides[get_current_user] = lambda: make_user()
    app.dependency_overrides[get_db] = lambda: db
    resp = await client.post(
        "/admissions/school-list/suggest",
        json={
            "gpa_band": "9_plus",
            "budget_band": "15k_30k",
            "countries": ["us", "US"],
            "intended_fields": ["Computer  Science"],
            "test_scores": {"sat": 1550},
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    school = body["schools"][0]
    assert school["band"] == "reach"
    assert school["intl_aid_policy"] == "need_blind_full_need"
    assert school["matched_programs"] == ["AB Computer Science"]
    assert body["scorecard"] == "disabled"
    assert body["truncated"] is False
    assert "net_price_us_citizens_only" in [n["code"] for n in body["notes"]]
    inst_sql, program_sql = db.sql
    assert "institutions.verified_at IS NOT NULL" in inst_sql
    assert "institutions.country IN" in inst_sql
    assert "programs.field ILIKE " in inst_sql
    assert "programs.level = " in program_sql and "programs.verified_at IS NOT NULL" in program_sql


@pytest.mark.parametrize(
    "body",
    [
        {"gpa_band": "4.0", "budget_band": "30k_50k"},
        {"gpa_band": "9_plus", "budget_band": "lots"},
        {"gpa_band": "9_plus", "budget_band": "30k_50k", "countries": ["USA"]},
        {"gpa_band": "9_plus", "budget_band": "30k_50k", "test_scores": {"sat": 1700}},
        {"gpa_band": "9_plus", "budget_band": "30k_50k", "chance": True},
    ],
)
async def test_suggest_validates_input(client, allowed, body) -> None:
    app.dependency_overrides[get_current_user] = lambda: make_user()
    app.dependency_overrides[get_db] = lambda: FakeDB()
    resp = await client.post("/admissions/school-list/suggest", json=body)
    assert resp.status_code == 422
