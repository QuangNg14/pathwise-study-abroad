"""Activity recording, GET /admin/retention and the digest's company block. DB-free."""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.database import get_db
from app.main import app
from app.services import activity
from app.services.newsletter.content import build_digest, pick_companies

from .conftest import make_user


@pytest.fixture(autouse=True)
def _reset():
    activity._visited.clear()
    activity._visited_day = None
    activity._pending.clear()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def live(monkeypatch):
    """Recording is a no-op under ENVIRONMENT=test; switch it on and capture writes."""
    monkeypatch.setattr(activity, "get_settings", lambda: SimpleNamespace(environment="production"))
    write = AsyncMock()
    monkeypatch.setattr(activity, "_write", write)
    return write


async def _drain() -> None:
    await asyncio.gather(*list(activity._pending))


async def test_record_is_noop_in_tests(monkeypatch) -> None:
    write = AsyncMock()
    monkeypatch.setattr(activity, "_write", write)
    await activity.record(uuid.uuid4(), "practice")
    write.assert_not_awaited()


async def test_visit_written_once_per_day_other_actions_every_time(live) -> None:
    uid = uuid.uuid4()
    for _ in range(3):
        await activity.record(uid, "visit")
        await activity.record(uid, "practice")
        await _drain()
    actions = [c.args[1] for c in live.await_args_list]
    assert actions.count("visit") == 1
    assert actions.count("practice") == 3


async def test_visit_memo_resets_on_new_day(live, monkeypatch) -> None:
    from datetime import date

    uid = uuid.uuid4()
    monkeypatch.setattr(activity, "_today", lambda: date(2026, 10, 19))
    await activity.record(uid, "visit")
    monkeypatch.setattr(activity, "_today", lambda: date(2026, 10, 20))
    await activity.record(uid, "visit")
    await _drain()
    assert [c.args[2] for c in live.await_args_list] == [date(2026, 10, 19), date(2026, 10, 20)]


async def test_failure_is_swallowed_and_visit_retried(live) -> None:
    uid = uuid.uuid4()
    live.side_effect = [RuntimeError("db down"), None]
    await activity.record(uid, "visit")
    await _drain()
    await activity.record(uid, "visit")
    await _drain()
    assert live.await_count == 2


async def test_writes_dropped_when_saturated(live) -> None:
    gate = asyncio.Event()

    async def blocked(*_):
        await gate.wait()

    live.side_effect = blocked
    for _ in range(activity._MAX_PENDING + 3):
        await activity.record(uuid.uuid4(), "practice")
    assert len(activity._pending) == activity._MAX_PENDING
    gate.set()
    await _drain()
    assert live.await_count == activity._MAX_PENDING


async def test_retention_requires_admin(client, override_user) -> None:
    db = MagicMock()
    db.execute = AsyncMock()
    user = make_user()
    user.roles = []
    override_user(user)
    app.dependency_overrides[get_db] = lambda: db
    assert (await client.get("/admin/retention")).status_code == 403
    db.execute.assert_not_awaited()


async def test_retention_summary_shape(monkeypatch) -> None:
    from datetime import date

    monkeypatch.setattr(activity, "_today", lambda: date(2026, 12, 1))
    actives = MagicMock()
    actives.one.return_value = SimpleNamespace(dau=1, wau=2, mau=3)
    since = MagicMock()
    since.scalar.return_value = date(2026, 10, 19)
    per_action = MagicMock()
    per_action.all.return_value = [SimpleNamespace(action="practice", users=2, total=5)]
    cohorts = MagicMock()
    cohorts.all.return_value = [
        SimpleNamespace(
            week=date(2026, w[0], w[1]), signups=4, activated=2, returned_week1=1, returned_month1=1
        )
        for w in ((11, 23), (11, 9), (10, 19), (10, 12))
    ]
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[actives, since, per_action, cohorts])
    out = await activity.retention_summary(db, weeks=8)
    assert out["tracking_since"] == "2026-10-19"
    assert (out["dau"], out["wau"], out["mau"]) == (1, 2, 3)
    assert out["actions_30d"]["practice"] == {"users": 2, "total": 5}
    assert out["actions_30d"]["mock"] == {"users": 0, "total": 0}
    rates = [(c["returned_week1"], c["returned_month1"]) for c in out["cohorts"]]
    # Immature windows and pre-tracking cohorts are unknown, not zero.
    assert rates == [(None, None), (1, None), (1, 1), (None, None)]
    for call in db.execute.await_args_list:
        sql = str(call.args[0])
        assert "NOT u.is_admin" in sql or "min(day)" in sql


def test_pick_companies_prefers_targets() -> None:
    counts = {"google": ("Google", 10), "meta": ("Meta", 50), "stripe": ("Stripe", 3)}
    assert pick_companies(counts, ["stripe", "Google", "Nobody"]) == (
        [("Stripe", 3), ("Google", 10)],
        True,
    )


def test_pick_companies_falls_back_to_busiest() -> None:
    counts = {"google": ("Google", 10), "meta": ("Meta", 50), "x": ("X", 1)}
    picked, personal = pick_companies(counts, ["Nobody"], limit=2)
    assert picked == [("Meta", 50), ("Google", 10)]
    assert personal is False


def test_digest_renders_company_block() -> None:
    rows = [("Google", 10, "https://site/interview-questions/google")]
    personal = build_digest(
        [],
        issue_key="2026-W43",
        site_url="https://site",
        unsubscribe_url="https://api/u",
        companies=rows,
        companies_personal=True,
    )
    assert "New questions at your target companies" in personal.html
    assert "https://site/interview-questions/google" in personal.text
    general = build_digest(
        [],
        issue_key="2026-W43",
        site_url="https://site",
        unsubscribe_url="https://api/u",
        companies=rows,
    )
    assert "Most new interview questions this week" in general.html
    none = build_digest(
        [], issue_key="2026-W43", site_url="https://site", unsubscribe_url="https://api/u"
    )
    assert "interview-questions/google" not in none.html
