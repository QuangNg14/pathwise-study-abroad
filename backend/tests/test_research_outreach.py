"""Outreach Composer checks and limits (no network, no database)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.models.research import AdvisorWatchlist, OutreachDraft
from app.services.research import outreach

from .fixtures.research.scholar_mock import Router, install, load

TITLE = (
    "SCOUT: Coupling-Free Bounds for Trillion-Scale Top-k Retrieval in Sparse Tensor Factorization"
)
PERSONAL = (
    "I read your 2026 paper on SCOUT and its coupling-free bounds for top-k retrieval in sparse "
    "tensor factorization. I wondered whether the same bounds still hold when the tensor changes "
    "over time, for example with streaming traffic sensors, and whether an incremental index could "
    "reuse earlier bounds instead of recomputing them for every update."
)
EXPERIENCE = (
    "Last year I built a temporal graph model for Hanoi bus delays that cut prediction error by "
    "twelve percent, and the code is public on my GitHub profile."
)


def body(name: str = "Tadalvel", personal: str = PERSONAL, experience: str = EXPERIENCE) -> str:
    return (
        f"Dear Professor {name},\n\n"
        "I am Lan Nadalno, a final-year computer science student at Hanoi University of Science "
        "and Technology, working on graph mining for city traffic data.\n\n"
        f"{personal}\n\n{experience}\n\n"
        "Are you planning to take new PhD students for Fall 2027? If my background fits, I would "
        "appreciate a brief call. My CV is attached.\n\nThank you for your time,\nLan Nadalno"
    )


def draft(**over) -> OutreachDraft:
    values = {
        "id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
        "watchlist_id": uuid.uuid4(),
        "subject": "Prospective PhD student, Fall 2027: tensor retrieval (question on SCOUT)",
        "body": body(),
        "personal_paragraph": PERSONAL,
        "cited_works": [{"title": TITLE, "url": None, "doi": "10.1145/3837123"}],
        "checks": {},
        "state": "draft",
        "is_follow_up": False,
    }
    values.update(over)
    return OutreachDraft(**values)


def failed(items) -> set[str]:
    return {i.key for i in items if not i.passed}


def test_a_personal_draft_passes_the_static_checks() -> None:
    items = outreach.static_checks(draft(), "Haphibex Tadalvel", [])
    assert failed(items) == set()
    length = next(i for i in items if i.key == "length")
    assert outreach.MIN_WORDS <= length.params["words"] <= outreach.MAX_WORDS


def test_length_bounds() -> None:
    assert "length" in failed(
        outreach.static_checks(draft(body="Dear Professor Tadalvel, hi."), "Haphibex Tadalvel", [])
    )
    long_body = body(experience=EXPERIENCE + " " + " ".join(["detail"] * 120))
    assert "length" in failed(
        outreach.static_checks(draft(body=long_body), "Haphibex Tadalvel", [])
    )


def test_personal_paragraph_rules() -> None:
    short = "I liked your SCOUT paper on sparse tensor factorization bounds."
    items = outreach.static_checks(
        draft(personal_paragraph=short, body=body(personal=short)), "Haphibex Tadalvel", []
    )
    assert "personal_paragraph" in failed(items)
    generic = (
        "Your research is very interesting to me and I would like to learn more about it during "
        "my doctoral studies, because I enjoy hard problems in data mining and machine learning "
        "and I believe that working in your group would help me grow as a careful researcher."
    )
    items = outreach.static_checks(
        draft(personal_paragraph=generic, body=body(personal=generic)), "Haphibex Tadalvel", []
    )
    assert "personal_cites_work" in failed(items)
    items = outreach.static_checks(draft(body=body(personal="")), "Haphibex Tadalvel", [])
    assert "personal_in_body" in failed(items)


def test_wrong_professor_in_greeting_fails() -> None:
    items = outreach.static_checks(draft(body=body(name="Smith")), "Haphibex Tadalvel", [])
    check = next(i for i in items if i.key == "professor_name")
    assert not check.passed and check.params["found"] == ["Smith"]


def test_cliches_and_placeholders_fail() -> None:
    flattering = body(experience=EXPERIENCE + " It would be an honor to join your prestigious lab.")
    items = outreach.static_checks(draft(body=flattering), "Haphibex Tadalvel", [])
    cliches = next(i for i in items if i.key == "cliches")
    assert not cliches.passed and set(cliches.params["found"]) == {
        "it would be an honor",
        "prestigious",
    }
    items = outreach.static_checks(
        draft(subject="Prospective PhD student: [topic]"), "Haphibex Tadalvel", []
    )
    assert "placeholders" in failed(items)


def test_near_duplicate_template_with_only_the_name_swapped() -> None:
    other = body(name="Smith").replace("SCOUT", "the GraphX")
    items = outreach.static_checks(draft(), "Haphibex Tadalvel", [("d2", other)])
    dup = next(i for i in items if i.key == "near_duplicate")
    assert not dup.passed and dup.params["similarity"] >= outreach.DUPLICATE_JACCARD
    assert dup.params["draft_id"] == "d2"


def test_shared_skeleton_with_different_personal_content_is_not_a_duplicate() -> None:
    other_personal = (
        "Your 2025 study of robust message passing under adversarial edge deletions made me ask "
        "whether certified radius estimates can guide which edges a defender should audit first, "
        "especially for sparse transport networks where only a few links carry most of the flow."
    )
    other_experience = (
        "During my internship I audited a fraud graph of two million transactions and wrote a "
        "short report on edge sampling strategies that my team still uses today."
    )
    other = body(name="Smith", personal=other_personal, experience=other_experience)
    items = outreach.static_checks(draft(), "Haphibex Tadalvel", [("d2", other)])
    dup = next(i for i in items if i.key == "near_duplicate")
    assert dup.passed and dup.params["similarity"] < 0.4


def test_jaccard_on_shingles() -> None:
    a = outreach.shingles("one two three four")
    assert a == {"one two three", "two three four"}
    assert outreach.jaccard(a, a) == 1.0 and outreach.jaccard(a, set()) == 0.0


def test_follow_up_has_its_own_length_and_skips_paragraph_checks() -> None:
    short = (
        "Dear Professor Tadalvel, I wanted to follow up on my email from last week "
        "about your SCOUT "
        "paper. I would be glad to share more details if helpful. Best regards, Lan Nadalno"
    )
    items = outreach.static_checks(
        draft(is_follow_up=True, body=short, personal_paragraph="", cited_works=[]),
        "Haphibex Tadalvel",
        [],
    )
    assert failed(items) == set()
    assert "personal_paragraph" not in {i.key for i in items}


@pytest.mark.parametrize(("days", "open_"), [(6, False), (7, True), (10, True), (11, False)])
def test_follow_up_window(days, open_) -> None:
    sent = datetime(2026, 10, 1, 23, 30, tzinfo=UTC)
    assert outreach.follow_up_open(sent, date(2026, 10, 1 + days)) is open_
    assert outreach.follow_up_open(None, date(2026, 10, 9)) is False


def test_content_hash_changes_with_content() -> None:
    d = draft()
    first = outreach.content_hash(d)
    d.body = d.body + " Thanks."
    assert outreach.content_hash(d) != first


# ── Limits ───────────────────────────────────────────────────────────────────


def _counts(*values: int) -> MagicMock:
    db = MagicMock()
    results = []
    for v in values:
        r = MagicMock()
        r.scalar.return_value = v
        results.append(r)
    db.execute = AsyncMock(side_effect=results)
    return db


def _item(status: str = "saved", contacted: date | None = None) -> AdvisorWatchlist:
    return AdvisorWatchlist(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        openalex_author_id="A9000000025",
        display_name="Haphibex Tadalvel",
        institution_name="University of Illinois Urbana-Champaign",
        status=status,
        last_contacted_on=contacted,
    )


async def test_thirty_active_threads_is_the_limit() -> None:
    with pytest.raises(Exception) as exc:
        await outreach.ensure_can_start_thread(_counts(30), _item(), date(2026, 10, 17))
    assert exc.value.status_code == 409  # type: ignore[attr-defined]
    assert exc.value.detail == {"error": "active_thread_limit", "limit": 30}  # type: ignore[attr-defined]


async def test_five_new_professors_per_day() -> None:
    with pytest.raises(Exception) as exc:
        await outreach.ensure_can_start_thread(_counts(29, 5), _item(), date(2026, 10, 17))
    assert exc.value.detail == {"error": "daily_new_limit", "limit": 5}  # type: ignore[attr-defined]
    await outreach.ensure_can_start_thread(_counts(29, 4), _item(), date(2026, 10, 17))


async def test_recontacting_skips_the_daily_new_limit_and_active_rows_skip_both() -> None:
    db = _counts(10)
    await outreach.ensure_can_start_thread(
        db, _item("declined", date(2026, 9, 1)), date(2026, 10, 17)
    )
    assert db.execute.await_count == 1
    db = _counts()
    await outreach.ensure_can_start_thread(db, _item("replied"), date(2026, 10, 17))
    assert db.execute.await_count == 0


async def test_new_contacts_query_excludes_todays_follow_ups() -> None:
    db = _counts(2)
    assert await outreach.new_contacts_today(db, uuid.uuid4(), date(2026, 10, 17)) == 2
    sql = str(db.execute.call_args.args[0])
    assert "last_contacted_on" in sql and "is_follow_up" in sql and "NOT IN" in sql


# ── Full check run with the cited work resolved offline ──────────────────────


async def test_run_checks_resolves_cited_work_and_identity(monkeypatch) -> None:
    tong = load("openalex_authors_batch.json")["results"][0]
    crossref_record = {
        "status": "ok",
        "message": {
            "DOI": "10.1145/3837123",
            "title": [TITLE],
            "author": [{"given": "Jazori", "family": "Jasaos"}],
            "issued": {"date-parts": [[2026, 9, 24]]},
            "container-title": ["Proceedings of the ACM on Management of Data"],
            "type": "journal-article",
        },
    }
    install(
        monkeypatch,
        Router()
        .add("api.openalex.org", "/authors/A9000000025", tong)
        .add("api.crossref.org", "/works/10.1145/3837123", crossref_record),
    )
    item = _item()
    result = await outreach.run_checks(None, draft(), item, [])  # type: ignore[arg-type]
    assert result["passed"], result["items"]
    assert result["cited_works"][0]["status"] == "verified"
    assert result["warnings"] == []

    wrong_title = draft(
        cited_works=[{"title": "SCOUT bounds for retrieval", "doi": "10.1145/3837123"}]
    )
    result = await outreach.run_checks(None, wrong_title, item, [])  # type: ignore[arg-type]
    assert not result["passed"]
    assert {i["key"] for i in result["items"] if not i["passed"]} >= {"cited_works_exist"}


async def test_run_checks_warns_when_affiliation_moved(monkeypatch) -> None:
    tong = load("openalex_authors_batch.json")["results"][0]
    install(
        monkeypatch,
        Router()
        .add("api.openalex.org", "/authors/A9000000025", tong)
        .add("api.crossref.org", "/works", lambda r: httpx.Response(404)),
    )
    item = _item()
    item.institution_name = "Arizona State University"
    result = await outreach.run_checks(None, draft(), item, [])  # type: ignore[arg-type]
    assert result["warnings"][0]["key"] == "institution_changed"
    assert not result["passed"]
