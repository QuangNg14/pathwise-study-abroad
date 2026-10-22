"""Research API: pillar gate, consent, ownership 404s, limits, quota and credit charging.

DB-free: AsyncSession is a MagicMock whose execute() returns queued results; external calls and
credit charging are mocked.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.credit_transaction import CreditAction
from app.models.research import AdvisorWatchlist, CitationCheck, OutreachDraft
from app.rate_limit import limiter
from app.services.ai_gate import CreditCharge
from app.services.research import quota
from app.services.scholar.http import ScholarFetcher

from .conftest import make_user
from .fixtures.research.scholar_mock import Router, install, load

TADALVEL = load("openalex_authors_batch.json")["results"][0]


@pytest.fixture(autouse=True)
def research_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "feature_research", "on")
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def user(override_user):
    u = make_user()
    override_user(u)
    return u


@pytest.fixture
def db():
    session = MagicMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.rollback = AsyncMock()
    session.delete = AsyncMock()
    session.add = MagicMock()
    app.dependency_overrides[get_db] = lambda: session
    yield session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def consent(monkeypatch):
    granted = AsyncMock(return_value=MagicMock())
    monkeypatch.setattr("app.api.research.active_consent", granted)
    return granted


def res(*, scalar=None, scalars=None, rows=None, count=None) -> MagicMock:
    r = MagicMock()
    r.scalar_one_or_none.return_value = scalar
    r.scalars.return_value.all.return_value = scalars or []
    r.all.return_value = rows or []
    r.scalar.return_value = count
    r.first.return_value = None
    return r


def queue(db: MagicMock, *results: MagicMock) -> None:
    db.execute.side_effect = list(results)


def watch_item(user_id, **over) -> AdvisorWatchlist:
    values = {
        "id": uuid.uuid4(),
        "user_id": user_id,
        "openalex_author_id": "A9000000025",
        "display_name": "Haphibex Tadalvel",
        "institution_name": "University of Illinois Urbana-Champaign",
        "status": "saved",
        "last_contacted_on": None,
        "follow_up_due": None,
    }
    values.update(over)
    return AdvisorWatchlist(**values)


def outreach_draft(user_id, watchlist_id, **over) -> OutreachDraft:
    values = {
        "id": uuid.uuid4(),
        "user_id": user_id,
        "watchlist_id": watchlist_id,
        "subject": "s",
        "body": "b",
        "personal_paragraph": "p",
        "cited_works": [],
        "checks": {},
        "state": "draft",
        "is_follow_up": False,
        "marked_sent_at": None,
    }
    values.update(over)
    return OutreachDraft(**values)


def _bound_values(stmt) -> list:
    return list(stmt.compile().params.values())


# ── Gate and consent ─────────────────────────────────────────────────────────


async def test_pillar_off_hides_every_route(client, user, db, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "feature_research", "off")
    for method, path in [
        ("GET", "/research/watchlist"),
        ("POST", "/research/advisors/search"),
        ("GET", "/research/advisors/A9000000025"),
        ("POST", "/research/citations/check"),
    ]:
        assert (await client.request(method, path, json={})).status_code == 404
    db.execute.assert_not_called()


async def test_staff_state_admits_mentors_only(client, user, db, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "feature_research", "staff")
    queue(db, res(scalars=[]))
    assert (await client.get("/research/watchlist")).status_code == 404


async def test_storing_research_data_needs_the_research_consent(
    client, user, db, monkeypatch
) -> None:
    monkeypatch.setattr("app.api.research.active_consent", AsyncMock(return_value=None))
    for path, body in [
        ("/research/watchlist", {"openalex_author_id": "A9000000025"}),
        ("/research/outreach", {"watchlist_id": str(uuid.uuid4())}),
        ("/research/citations/check", {"text": "Lavencor, Y. (2015). Deep learning. Nature."}),
    ]:
        resp = await client.post(path, json=body)
        assert resp.status_code == 403 and resp.json()["detail"] == "research_consent_required"
    db.add.assert_not_called()


async def test_request_models_forbid_extra_fields(client, user, db, consent) -> None:
    resp = await client.post(
        "/research/watchlist", json={"openalex_author_id": "A9000000025", "user_id": "x"}
    )
    assert resp.status_code == 422
    resp = await client.post(
        "/research/advisors/search", json={"topic_ids": ["T1", "T2", "T3", "T4"]}
    )
    assert resp.status_code == 422


# ── Ownership ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/research/outreach/{id}", None),
        ("PATCH", "/research/outreach/{id}", {"body": "x"}),
        ("DELETE", "/research/outreach/{id}", None),
        ("POST", "/research/outreach/{id}/check", None),
        ("POST", "/research/outreach/{id}/mark-sent", None),
        ("PATCH", "/research/watchlist/{id}", {"fit_note": "x"}),
        ("DELETE", "/research/watchlist/{id}", None),
        ("GET", "/research/citations/{id}", None),
    ],
)
async def test_other_users_rows_are_404(client, user, db, consent, method, path, body) -> None:
    queue(db, res(scalar=None))
    resp = await client.request(method, path.format(id=uuid.uuid4()), json=body)
    assert resp.status_code == 404
    stmt = db.execute.call_args.args[0]
    assert user.id in _bound_values(stmt)
    db.delete.assert_not_called()
    db.commit.assert_not_called()


async def test_citation_lookup_filters_expired_rows(client, user, db) -> None:
    queue(db, res(scalar=None))
    await client.get(f"/research/citations/{uuid.uuid4()}")
    sql = str(db.execute.call_args.args[0])
    assert "citation_checks.expires_at >" in sql and "citation_checks.user_id" in sql


# ── Watchlist ────────────────────────────────────────────────────────────────


async def test_add_to_watchlist_copies_identifiers_from_openalex(
    client, user, db, consent, monkeypatch
) -> None:
    install(monkeypatch, Router().add("api.openalex.org", "/authors/A9000000025", TADALVEL))
    monkeypatch.setattr("app.api.research.ScholarFetcher", lambda _db: ScholarFetcher(None))
    queue(db, res(scalar=None), res(count=0))
    resp = await client.post(
        "/research/watchlist", json={"openalex_author_id": "A9000000025", "fit_note": " fit\x07 "}
    )
    assert resp.status_code == 201
    row = db.add.call_args.args[0]
    assert isinstance(row, AdvisorWatchlist) and row.user_id == user.id
    assert (row.display_name, row.institution_name, row.orcid) == (
        "Haphibex Tadalvel",
        "University of Illinois Urbana-Champaign",
        "0000-0009-0000-0154",
    )
    assert row.fit_note == "fit" and row.status == "saved"
    assert resp.json()["source_url"] == "https://openalex.org/A9000000025"


async def test_add_to_watchlist_twice_is_409(client, user, db, consent) -> None:
    existing = uuid.uuid4()
    queue(db, res(scalar=existing))
    resp = await client.post("/research/watchlist", json={"openalex_author_id": "A9000000025"})
    assert resp.status_code == 409 and resp.json()["detail"]["id"] == str(existing)


@pytest.mark.parametrize(
    ("active", "new_today", "error"),
    [(30, 0, "active_thread_limit"), (3, 5, "daily_new_limit")],
)
async def test_moving_to_emailed_respects_limits(
    client, user, db, consent, active, new_today, error
) -> None:
    item = watch_item(user.id)
    queue(db, res(scalar=item), res(count=active), res(count=new_today))
    resp = await client.patch(f"/research/watchlist/{item.id}", json={"status": "emailed"})
    assert resp.status_code == 409 and resp.json()["detail"]["error"] == error
    assert item.status == "saved"
    db.commit.assert_not_called()


async def test_moving_to_emailed_records_first_contact(client, user, db, consent) -> None:
    item = watch_item(user.id)
    queue(db, res(scalar=item), res(count=3), res(count=4))
    resp = await client.patch(f"/research/watchlist/{item.id}", json={"status": "emailed"})
    assert resp.status_code == 200
    assert item.status == "emailed" and item.last_contacted_on == datetime.now(UTC).date()


# ── Outreach ─────────────────────────────────────────────────────────────────


async def test_one_first_email_draft_per_professor(client, user, db, consent) -> None:
    item = watch_item(user.id)
    existing = outreach_draft(user.id, item.id)
    queue(db, res(scalar=item), res(scalars=[existing]))
    resp = await client.post("/research/outreach", json={"watchlist_id": str(item.id)})
    assert resp.status_code == 409 and resp.json()["detail"]["error"] == "draft_exists"


@pytest.mark.parametrize(("days", "status"), [(5, 409), (8, 201), (12, 409)])
async def test_follow_up_only_7_to_10_days_after_sending(
    client, user, db, consent, days, status
) -> None:
    item = watch_item(user.id, status="emailed")
    sent = outreach_draft(
        user.id,
        item.id,
        state="marked_sent",
        marked_sent_at=datetime.now(UTC) - timedelta(days=days),
    )
    queue(db, res(scalar=item), res(scalars=[sent]))
    resp = await client.post(
        "/research/outreach", json={"watchlist_id": str(item.id), "is_follow_up": True}
    )
    assert resp.status_code == status
    if status == 409:
        assert resp.json()["detail"]["error"] == "follow_up_window"
    else:
        assert db.add.call_args.args[0].is_follow_up


async def test_follow_up_needs_a_sent_first_email(client, user, db, consent) -> None:
    item = watch_item(user.id)
    queue(db, res(scalar=item), res(scalars=[outreach_draft(user.id, item.id)]))
    resp = await client.post(
        "/research/outreach", json={"watchlist_id": str(item.id), "is_follow_up": True}
    )
    assert resp.status_code == 409


async def test_editing_a_ready_draft_returns_it_to_draft(client, user, db, consent) -> None:
    item_id = uuid.uuid4()
    row = outreach_draft(user.id, item_id, state="ready", checks={"passed": True})
    queue(db, res(scalar=row))
    resp = await client.patch(f"/research/outreach/{row.id}", json={"body": "new text"})
    assert resp.status_code == 200
    assert row.state == "draft" and row.checks == {}


async def test_sent_drafts_cannot_change(client, user, db, consent) -> None:
    row = outreach_draft(user.id, uuid.uuid4(), state="marked_sent")
    queue(db, res(scalar=row))
    resp = await client.patch(f"/research/outreach/{row.id}", json={"body": "x"})
    assert resp.status_code == 409


async def test_cited_work_urls_must_be_http(client, user, db, consent) -> None:
    resp = await client.post(
        "/research/outreach",
        json={
            "watchlist_id": str(uuid.uuid4()),
            "cited_works": [{"title": "A paper title", "url": "javascript:alert(1)"}],
        },
    )
    assert resp.status_code == 422


@pytest.mark.parametrize(("passed", "state"), [(True, "ready"), (False, "draft")])
async def test_check_moves_a_passing_draft_to_ready(
    client, user, db, consent, monkeypatch, passed, state
) -> None:
    item = watch_item(user.id)
    row = outreach_draft(user.id, item.id)
    queue(db, res(scalar=row), res(scalar=item), res(rows=[(uuid.uuid4(), "other body")]))
    usage = quota.Usage("free", quota.OUTREACH_CHECK, user.id, "x", date.today())
    consume = AsyncMock(return_value=usage)
    monkeypatch.setattr(quota, "consume", consume)
    run = AsyncMock(return_value={"passed": passed, "items": []})
    monkeypatch.setattr("app.api.research.outreach.run_checks", run)
    resp = await client.post(f"/research/outreach/{row.id}/check")
    assert resp.status_code == 200
    assert resp.json()["state"] == state
    assert resp.json()["checks"]["usage"] == {"method": "free", "credits": 0}
    assert consume.call_args.args[2] is quota.OUTREACH_CHECK
    others = run.call_args.args[3]
    assert len(others) == 1 and others[0][1] == "other body"


async def test_failed_check_run_gives_the_free_use_back(
    client, user, db, consent, monkeypatch
) -> None:
    item = watch_item(user.id)
    row = outreach_draft(user.id, item.id)
    queue(db, res(scalar=row), res(scalar=item), res(rows=[]))
    usage = quota.Usage("free", quota.OUTREACH_CHECK, user.id, "x", date.today())
    monkeypatch.setattr(quota, "consume", AsyncMock(return_value=usage))
    release = AsyncMock()
    monkeypatch.setattr(quota, "release", release)
    monkeypatch.setattr(
        "app.api.research.outreach.run_checks", AsyncMock(side_effect=RuntimeError("boom"))
    )
    try:
        resp = await client.post(f"/research/outreach/{row.id}/check")
        assert resp.status_code == 500
    except RuntimeError:
        pass
    release.assert_awaited_once_with(db, usage)


async def test_mark_sent_requires_a_passing_check(client, user, db, consent) -> None:
    row = outreach_draft(user.id, uuid.uuid4(), state="draft")
    queue(db, res(scalar=row))
    resp = await client.post(f"/research/outreach/{row.id}/mark-sent")
    assert resp.status_code == 409 and resp.json()["detail"]["error"] == "not_ready"


async def test_mark_sent_updates_the_watchlist(client, user, db, consent) -> None:
    item = watch_item(user.id)
    row = outreach_draft(user.id, item.id, state="ready")
    queue(db, res(scalar=row), res(scalar=item), res(scalars=[row]), res(count=4), res(count=4))
    resp = await client.post(f"/research/outreach/{row.id}/mark-sent")
    assert resp.status_code == 200
    today = datetime.now(UTC).date()
    assert row.state == "marked_sent" and row.marked_sent_at is not None
    assert item.status == "emailed" and item.last_contacted_on == today
    assert item.follow_up_due == today + timedelta(days=7)


async def test_mark_sent_blocks_the_sixth_new_professor_today(client, user, db, consent) -> None:
    item = watch_item(user.id)
    row = outreach_draft(user.id, item.id, state="ready")
    queue(db, res(scalar=row), res(scalar=item), res(scalars=[row]), res(count=4), res(count=5))
    resp = await client.post(f"/research/outreach/{row.id}/mark-sent")
    assert resp.status_code == 409 and resp.json()["detail"]["error"] == "daily_new_limit"
    assert row.state == "ready" and item.status == "saved"


async def test_no_send_route_exists() -> None:
    paths = {getattr(r, "path", "") for r in app.routes}
    research = {p for p in paths if p.startswith("/research")}
    assert not any("send" in p and "mark-sent" not in p for p in research)


# ── Advisor search and lab summary ───────────────────────────────────────────


async def test_advisor_search_consumes_a_use_and_returns_weights(
    client, user, db, monkeypatch
) -> None:
    usage = quota.Usage(
        "credits", quota.ADVISOR_SEARCH, user.id, "x", date.today(), MagicMock(cost=1)
    )
    consume = AsyncMock(return_value=usage)
    monkeypatch.setattr(quota, "consume", consume)
    search = AsyncMock(
        return_value={
            "candidates": [],
            "weights": {"topic_fit": 0.4},
            "notes": [],
            "openalex_unavailable": False,
        }
    )
    monkeypatch.setattr("app.api.research.advisors.search_advisors", search)
    resp = await client.post(
        "/research/advisors/search",
        json={
            "topic_ids": ["https://openalex.org/T11273"],
            "countries": ["us"],
            "institutions": ["MIT"],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["usage"] == {"method": "credits", "credits": 1}
    kwargs = search.call_args.kwargs
    assert kwargs["topic_ids"] == ["T11273"] and kwargs["countries"] == ["US"]
    assert consume.call_args.args[2] is quota.ADVISOR_SEARCH


async def test_advisor_search_refunds_when_openalex_is_down(client, user, db, monkeypatch) -> None:
    usage = quota.Usage("free", quota.ADVISOR_SEARCH, user.id, "x", date.today())
    monkeypatch.setattr(quota, "consume", AsyncMock(return_value=usage))
    release = AsyncMock()
    monkeypatch.setattr(quota, "release", release)
    monkeypatch.setattr(
        "app.api.research.advisors.search_advisors",
        AsyncMock(
            return_value={
                "candidates": [],
                "notes": [{"source": "openalex"}],
                "openalex_unavailable": True,
            }
        ),
    )
    resp = await client.post("/research/advisors/search", json={"topic_ids": ["T11273"]})
    assert resp.status_code == 503
    release.assert_awaited_once_with(db, usage)


async def test_lab_routes_reject_malformed_ids(client, user, db) -> None:
    assert (await client.get("/research/advisors/not-an-id")).status_code == 404
    assert (
        await client.post("/research/advisors/W123/summary", json={"language": "vi"})
    ).status_code == 404


async def test_lab_summary_requires_ai_consent(client, user, db, monkeypatch) -> None:
    async def refuse(*args, **kwargs):
        raise HTTPException(403, "ai_consent_required")

    monkeypatch.setattr("app.services.research.advisors.ai_gate.ensure_ai_allowed", refuse)
    resp = await client.post("/research/advisors/A9000000025/summary", json={"language": "vi"})
    assert resp.status_code == 403 and resp.json()["detail"] == "ai_consent_required"


# ── Citation checks ──────────────────────────────────────────────────────────


async def test_citation_check_stores_parsed_refs_for_30_days(
    client, user, db, consent, monkeypatch
) -> None:
    usage = quota.Usage("free", quota.CITATION_CHECK, user.id, "x", date.today())
    monkeypatch.setattr(quota, "consume", AsyncMock(return_value=usage))
    run = AsyncMock(return_value=([{"index": 1, "status": "verified"}], {"total": 1}))
    monkeypatch.setattr("app.api.research.citations.run_check", run)
    text = "Lavencor, Y., Baosven, Y., & Hamello, G. (2015). Deep learning. Nature, 521, 436-444."
    resp = await client.post("/research/citations/check", json={"text": text})
    assert resp.status_code == 201
    row = db.add.call_args.args[0]
    assert isinstance(row, CitationCheck) and row.user_id == user.id
    assert row.expires_at - row.created_at == timedelta(days=30)
    assert row.refs[0]["title"] == "Deep learning" and set(row.refs[0]) >= {"raw", "doi", "year"}
    assert row.summary["usage"] == {"method": "free", "credits": 0}
    assert resp.json()["results"] == [{"index": 1, "status": "verified"}]


async def test_citation_check_rejects_more_than_25_refs(
    client, user, db, consent, monkeypatch
) -> None:
    consume = AsyncMock()
    monkeypatch.setattr(quota, "consume", consume)
    text = "\n".join(f"Author{i}, A. (2020). Some title number {i} here." for i in range(26))
    resp = await client.post("/research/citations/check", json={"text": text})
    assert resp.status_code == 422
    consume.assert_not_called()


# ── Free caps and credits ────────────────────────────────────────────────────


def _quota_db(claimed: bool, used: int | None = None) -> MagicMock:
    """Execute results in order: user-row lock, usage claim, then the window count."""
    db = MagicMock()
    claim = MagicMock()
    claim.first.return_value = ("abc",) if claimed else None
    results = [MagicMock(), claim]
    if used is not None:
        count = MagicMock()
        count.scalar.return_value = used
        results.append(count)
    db.execute = AsyncMock(side_effect=results)
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    return db


async def test_quota_free_under_the_cap(monkeypatch) -> None:
    spend = AsyncMock()
    monkeypatch.setattr(quota, "spend_credits", spend)
    db = _quota_db(True, used=5)
    usage = await quota.consume(db, make_user(), quota.ADVISOR_SEARCH, "abc", date(2026, 10, 17))
    assert usage.method == "free" and usage.credits == 0
    spend.assert_not_called()
    db.commit.assert_awaited_once()


async def test_quota_locks_the_user_row_before_claiming(monkeypatch) -> None:
    from sqlalchemy.dialects import postgresql

    monkeypatch.setattr(quota, "spend_credits", AsyncMock())
    db = _quota_db(True, used=1)
    await quota.consume(db, make_user(), quota.ADVISOR_SEARCH, "abc", date(2026, 10, 17))
    lock, claim = (c.args[0] for c in db.execute.call_args_list[:2])
    assert "FOR UPDATE" in str(lock.compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT DO NOTHING" in str(claim.compile(dialect=postgresql.dialect()))


async def test_quota_charges_beyond_the_cap(monkeypatch) -> None:
    user = make_user()
    charge = CreditCharge(user.id, CreditAction.suggest_content, 1, "advisor_search:abc")
    spend = AsyncMock(return_value=charge)
    monkeypatch.setattr(quota, "spend_credits", spend)
    db = _quota_db(True, used=6)
    usage = await quota.consume(db, user, quota.ADVISOR_SEARCH, "abc", date(2026, 10, 17))
    assert usage.method == "credits" and usage.credits == 1
    spend.assert_awaited_once_with(db, user, CreditAction.suggest_content, 1, "advisor_search:abc")


@pytest.mark.parametrize(
    ("cap", "used"),
    [(quota.OUTREACH_CHECK, 4), (quota.CITATION_CHECK, 2)],
)
async def test_weekly_caps_charge_their_feature(monkeypatch, cap, used) -> None:
    spend = AsyncMock(return_value=MagicMock(cost=1))
    monkeypatch.setattr(quota, "spend_credits", spend)
    db = _quota_db(True, used=used)
    await quota.consume(db, make_user(), cap, "ref", date(2026, 10, 17))
    assert spend.call_args.args[4].startswith(f"{cap.feature}:")
    window = db.execute.call_args_list[2].args[0].compile().params
    assert date(2026, 10, 11) in window.values()


async def test_quota_repeat_is_free_and_insufficient_credits_is_402(monkeypatch) -> None:
    spend = AsyncMock(side_effect=HTTPException(402, "insufficient_credits"))
    monkeypatch.setattr(quota, "spend_credits", spend)
    usage = await quota.consume(_quota_db(False), make_user(), quota.ADVISOR_SEARCH, "abc")
    assert usage.method == "repeat"
    spend.assert_not_called()
    db = _quota_db(True, used=6)
    with pytest.raises(HTTPException) as exc:
        await quota.consume(db, make_user(), quota.ADVISOR_SEARCH, "abc")
    assert exc.value.status_code == 402
    db.commit.assert_not_called()
    db.rollback.assert_awaited_once()


async def test_release_returns_the_slot_and_refunds(monkeypatch) -> None:
    refund = AsyncMock()
    monkeypatch.setattr(quota, "refund_credits", refund)
    db = MagicMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    charge = MagicMock()
    usage = quota.Usage("credits", quota.ADVISOR_SEARCH, uuid.uuid4(), "abc", date.today(), charge)
    await quota.release(db, usage)
    assert "DELETE FROM content_views" in str(db.execute.call_args.args[0])
    refund.assert_awaited_once_with(db, charge)


async def test_quota_endpoint_reports_free_uses_left(client, user, db, monkeypatch) -> None:
    monkeypatch.setattr(quota, "free_left", AsyncMock(return_value=2))
    monkeypatch.setattr("app.api.research.active_consent", AsyncMock(return_value=None))
    resp = await client.get("/research/quota")
    body = resp.json()
    assert body["caps"]["advisor_search"] == {
        "free": 5,
        "window_days": 1,
        "free_left": 2,
        "credits": 1,
    }
    assert body["caps"]["outreach_check"]["free"] == 3
    assert body["caps"]["citation_check"]["window_days"] == 7
    assert body["lab_summary_credits"] == 2 and body["research_consent"] is False
