"""Anti-scraping middleware, ban escalation and admin ban endpoints. DB-free."""

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.database import get_db
from app.main import app as real_app
from app.middleware.abuse import AbuseProtectionMiddleware
from app.models.abuse import AbuseBan
from app.models.user_role import UserRole
from app.services import abuse
from app.services.abuse import AbuseGuard, BanRecord, apply_escalation, ban_duration
from app.utils.client_ip import client_ip_from_scope, last_forwarded_hop

from .conftest import make_user

ORIGIN = "https://www.pathwiseprep.com"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
BROWSER = {"User-Agent": BROWSER_UA, "Origin": ORIGIN}


class MemoryBanStore:
    """In-memory twin of DatabaseBanStore."""

    def __init__(self) -> None:
        self.rows: dict[str, AbuseBan] = {}
        self.loads = 0
        self.fail = False

    async def load_active(self) -> list[BanRecord]:
        self.loads += 1
        if self.fail:
            raise ConnectionError("db down")
        now = datetime.now(UTC)
        return [BanRecord.from_row(r) for r in self.rows.values() if r.is_active(now)]

    async def escalate(self, subject, reason, path, user_agent) -> BanRecord:
        if self.fail:
            raise ConnectionError("db down")
        now = datetime.now(UTC)
        row = self.rows.get(subject)
        if row is not None and row.is_active(now):
            return BanRecord.from_row(row)
        if row is None:
            row = self.rows[subject] = AbuseBan(subject=subject, strikes=0, permanent=False)
        apply_escalation(row, now, reason, path, user_agent)
        return BanRecord.from_row(row)

    def expire(self, subject: str) -> None:
        self.rows[subject].banned_until = datetime.now(UTC) - timedelta(seconds=1)


async def _verify(token: str) -> str | None:
    return token.removeprefix("valid-") if token.startswith("valid-") else None


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "environment", "production")
    monkeypatch.setattr(s, "abuse_protection_enabled", True)
    monkeypatch.setattr(s, "trust_proxy_headers", True)
    monkeypatch.setattr(s, "allowed_origins", [ORIGIN, "https://pathwiseprep.com"])
    monkeypatch.setattr(s, "abuse_burst_limit", 1000)
    monkeypatch.setattr(s, "abuse_ban_cache_seconds", 30)
    return s


@pytest.fixture
def store() -> MemoryBanStore:
    return MemoryBanStore()


@pytest.fixture
def user_classes() -> dict[str, str]:
    return {}


@pytest.fixture
def guard(settings, store, user_classes) -> AbuseGuard:
    async def _user_class(sub: str) -> str | None:
        return user_classes.get(sub)

    return AbuseGuard(store=store, verify_token=_verify, user_class=_user_class)


@pytest.fixture
async def http(guard):
    app = FastAPI()

    @app.get("/health")
    async def health():
        return {"ok": True}

    @app.get("/public/stats")
    async def stats():
        return {}

    @app.get("/interviews/companies/public")
    async def companies_public():
        return []

    @app.get("/interviews/questions/{qid}")
    async def question(qid: str):
        return {"id": qid}

    @app.get("/resume-profiles")
    async def resumes():
        return []

    @app.post("/billing/sepay/webhook")
    async def webhook():
        return {"ok": True}

    @app.get("/me")
    async def me():
        return {}

    app.add_middleware(AbuseProtectionMiddleware, guard=guard)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


def _from(ip: str, headers: dict | None = None) -> dict:
    return {**(headers or BROWSER), "X-Forwarded-For": ip}


# ── Client IP ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "values, expected",
    [
        (["203.0.113.7"], "203.0.113.7"),
        (["6.6.6.6, 10.0.0.1, 203.0.113.7"], "203.0.113.7"),
        (["6.6.6.6", "198.51.100.2, 203.0.113.7"], "203.0.113.7"),
        (["1.1.1.1, [2001:db8::1]"], "2001:db8::1"),
        (["1.1.1.1, not-an-ip"], None),
        ([], None),
    ],
)
def test_last_forwarded_hop(values, expected) -> None:
    assert last_forwarded_hop(values) == expected


def test_client_ip_ignores_forwarded_header_when_proxy_untrusted(monkeypatch) -> None:
    scope = {"headers": [(b"x-forwarded-for", b"6.6.6.6")], "client": ("10.1.2.3", 5000)}
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    assert client_ip_from_scope(scope) == "6.6.6.6"
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", False)
    assert client_ip_from_scope(scope) == "10.1.2.3"


# ── Activation ────────────────────────────────────────────────────────────────


def test_protection_is_inactive_under_the_test_environment() -> None:
    assert get_settings().environment == "test"
    assert get_settings().abuse_protection_active is False
    assert any(m.cls is AbuseProtectionMiddleware for m in real_app.user_middleware)


@pytest.mark.parametrize("env", ["development", "test", "testing", "Development"])
async def test_disabled_outside_deployed_environments(http, settings, monkeypatch, env) -> None:
    monkeypatch.setattr(settings, "environment", env)
    resp = await http.get("/interviews/questions/1", headers={"User-Agent": "python-requests/2.32"})
    assert resp.status_code == 200


async def test_kill_switch_disables_protection(http, settings, monkeypatch) -> None:
    monkeypatch.setattr(settings, "abuse_protection_enabled", False)
    resp = await http.get("/interviews/questions/1", headers={"User-Agent": "curl/8.5.0"})
    assert resp.status_code == 200


# ── Bot heuristics ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "ua",
    [
        "",
        "python-requests/2.32.3",
        "Python-urllib/3.12",
        "curl/8.5.0",
        "Wget/1.21",
        "Go-http-client/2.0",
        "Scrapy/2.11 (+https://scrapy.org)",
        "axios/1.7.2",
        "node",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 HeadlessChrome/126.0 Safari/537.36",
        "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2)",
        "CCBot/2.0 (https://commoncrawl.org/faq/)",
        "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)",
        "Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)",
    ],
)
async def test_scraper_user_agents_are_blocked_on_content(http, ua) -> None:
    resp = await http.get("/interviews/questions/1", headers={"User-Agent": ua, "Origin": ORIGIN})
    assert resp.status_code == 403
    assert resp.json() == {"detail": "access_denied"}


async def test_browser_with_allowed_origin_is_allowed(http) -> None:
    resp = await http.get("/interviews/questions/1", headers=BROWSER)
    assert resp.status_code == 200
    resp = await http.get(
        "/interviews/questions/2", headers={**BROWSER, "Origin": "https://pathwiseprep.com/"}
    )
    assert resp.status_code == 200


@pytest.mark.parametrize("origin", [None, "https://evil.example", "null"])
async def test_content_without_allowed_origin_is_blocked(http, origin) -> None:
    headers = {"User-Agent": BROWSER_UA}
    if origin:
        headers["Origin"] = origin
    resp = await http.get("/interviews/questions/1", headers=headers)
    assert resp.status_code == 403


async def test_non_content_routes_skip_bot_heuristics(http) -> None:
    resp = await http.get("/me", headers={"User-Agent": "curl/8.5.0"})
    assert resp.status_code == 200


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/health"),
        ("GET", "/public/stats"),
        ("GET", "/interviews/companies/public"),
        ("GET", "/public/companies"),
        ("GET", "/public/companies/google"),
        ("GET", "/resume-profiles?limit=5&sort=popular"),
        ("POST", "/billing/sepay/webhook"),
        ("OPTIONS", "/interviews/questions/1"),
    ],
)
async def test_exempt_paths_are_never_blocked(http, method, path) -> None:
    headers = {"User-Agent": "python-requests/2.32"}
    for _ in range(10):
        resp = await http.request(method, path, headers=headers)
        assert resp.status_code != 403 and resp.status_code != 429


async def test_landing_exemption_is_limited_to_the_first_five_resumes(http) -> None:
    headers = {"User-Agent": "node"}
    assert (await http.get("/resume-profiles?limit=24", headers=headers)).status_code == 403
    assert (await http.get("/resume-profiles?limit=5&offset=5", headers=headers)).status_code == 403
    assert (await http.get("/resume-profiles", headers=headers)).status_code == 403


# ── Rate limits ───────────────────────────────────────────────────────────────


async def test_global_rate_limit_returns_429_with_retry_after(http, settings, monkeypatch):
    monkeypatch.setattr(settings, "abuse_anon_per_minute", 3)
    for _ in range(3):
        assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 200
    resp = await http.get("/me", headers=_from("203.0.113.7"))
    assert resp.status_code == 429
    assert 1 <= int(resp.headers["Retry-After"]) <= 60
    assert resp.json() == {
        "detail": "too_many_requests",
        "retry_after": int(resp.headers["Retry-After"]),
    }
    assert resp.headers["Cache-Control"] == "no-store"


async def test_spoofed_forwarded_prefix_does_not_reset_the_bucket(http, settings, monkeypatch):
    monkeypatch.setattr(settings, "abuse_anon_per_minute", 2)
    for i in range(2):
        resp = await http.get("/me", headers=_from(f"10.0.0.{i}, 203.0.113.7"))
        assert resp.status_code == 200
    resp = await http.get("/me", headers=_from("10.0.0.99, 203.0.113.7"))
    assert resp.status_code == 429
    resp = await http.get("/me", headers=_from("203.0.113.8"))
    assert resp.status_code == 200


async def test_signed_in_users_are_keyed_per_user_not_per_ip(http, settings, monkeypatch):
    monkeypatch.setattr(settings, "abuse_user_per_minute", 2)
    for user in ("a", "b"):
        headers = {**_from("203.0.113.7"), "Authorization": f"Bearer valid-{user}"}
        for _ in range(2):
            assert (await http.get("/me", headers=headers)).status_code == 200
        assert (await http.get("/me", headers=headers)).status_code == 429


async def test_unverified_token_is_treated_as_anonymous(http, settings, monkeypatch):
    monkeypatch.setattr(settings, "abuse_anon_per_minute", 2)
    for i in range(2):
        headers = {**_from("203.0.113.7"), "Authorization": f"Bearer forged-{i}"}
        assert (await http.get("/me", headers=headers)).status_code == 200
    headers = {**_from("203.0.113.7"), "Authorization": "Bearer forged-3"}
    assert (await http.get("/me", headers=headers)).status_code == 429


async def test_burst_limit(http, settings, monkeypatch):
    monkeypatch.setattr(settings, "abuse_burst_limit", 2)
    monkeypatch.setattr(settings, "abuse_burst_window_seconds", 60)
    for _ in range(2):
        assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 200
    assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 429


# ── Detail-view caps ──────────────────────────────────────────────────────────


async def test_anonymous_detail_cap_counts_distinct_pages(http, settings, monkeypatch):
    monkeypatch.setattr(settings, "abuse_detail_views_anon_per_day", 2)
    headers = _from("203.0.113.7")
    assert (await http.get("/interviews/questions/1", headers=headers)).status_code == 200
    assert (await http.get("/interviews/questions/2", headers=headers)).status_code == 200
    assert (await http.get("/interviews/questions/1", headers=headers)).status_code == 200
    resp = await http.get("/interviews/questions/3", headers=headers)
    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) <= 86_400


@pytest.mark.parametrize("user_class, allowed", [("free", 2), ("paid", 4), ("staff", 6)])
async def test_signed_in_detail_cap_depends_on_tier(
    http, settings, monkeypatch, user_classes, user_class, allowed
):
    monkeypatch.setattr(settings, "abuse_detail_views_free_per_day", 2)
    monkeypatch.setattr(settings, "abuse_detail_views_paid_per_day", 4)
    user_classes["u1"] = user_class
    headers = {**BROWSER, "Authorization": "Bearer valid-u1"}
    codes = [
        (await http.get(f"/interviews/questions/{i}", headers=headers)).status_code
        for i in range(6)
    ]
    assert codes == [200] * allowed + [429] * (6 - allowed)


# ── Strikes and bans ──────────────────────────────────────────────────────────


def test_ban_ladder() -> None:
    assert ban_duration(1) == timedelta(minutes=15)
    assert ban_duration(2) == timedelta(hours=24)
    assert ban_duration(3) == timedelta(days=7)
    assert ban_duration(4) is None


def test_apply_escalation_walks_the_ladder() -> None:
    row = AbuseBan(subject="ip:203.0.113.7", strikes=0, permanent=False)
    now = datetime.now(UTC)
    expected = [timedelta(minutes=15), timedelta(hours=24), timedelta(days=7)]
    for duration in expected:
        apply_escalation(row, now, "bot_user_agent", "/x", "curl/8" * 100)
        assert row.banned_until == now + duration and row.permanent is False
        assert len(row.last_user_agent or "") == 300
    apply_escalation(row, now, "rate_limit", None, None)
    assert row.permanent is True and row.banned_until is None and row.strikes == 4


async def _strike_out(http, headers: dict, threshold: int) -> list:
    return [await http.get("/interviews/questions/1", headers=headers) for _ in range(threshold)]


async def test_strikes_escalate_to_persisted_bans(http, settings, store, guard, monkeypatch):
    monkeypatch.setattr(settings, "abuse_strike_threshold", 3)
    bot = _from("203.0.113.7", {"User-Agent": "python-requests/2.32"})
    subject = "ip:203.0.113.7"

    responses = await _strike_out(http, bot, 3)
    assert [r.status_code for r in responses] == [403, 403, 429]
    assert 890 <= int(responses[-1].headers["Retry-After"]) <= 900
    assert store.rows[subject].strikes == 1

    # Banned subjects are refused everywhere, even on otherwise clean requests.
    resp = await http.get("/me", headers=_from("203.0.113.7"))
    assert resp.status_code == 429

    for expected in (timedelta(hours=24), timedelta(days=7)):
        store.expire(subject)
        guard.forget_ban(subject)
        responses = await _strike_out(http, bot, 3)
        retry = int(responses[-1].headers["Retry-After"])
        assert expected.total_seconds() - 10 <= retry <= expected.total_seconds()

    store.expire(subject)
    guard.forget_ban(subject)
    responses = await _strike_out(http, bot, 3)
    assert responses[-1].status_code == 403
    assert store.rows[subject].permanent is True
    assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 403
    # Other subjects are unaffected.
    assert (await http.get("/me", headers=_from("203.0.113.8"))).status_code == 200


async def test_strikes_outside_the_window_do_not_count(http, settings, store, monkeypatch):
    monkeypatch.setattr(settings, "abuse_strike_threshold", 2)
    monkeypatch.setattr(settings, "abuse_strike_window_seconds", 10)
    clock = iter(range(0, 1_000_000, 100))
    fake_time = SimpleNamespace(monotonic=lambda: float(next(clock)), time=time.time)
    monkeypatch.setattr(abuse, "time", fake_time)
    bot = _from("203.0.113.7", {"User-Agent": "curl/8.5.0"})
    responses = await _strike_out(http, bot, 4)
    assert all(r.status_code == 403 for r in responses)
    assert store.rows == {}


async def test_ban_lookups_are_cached(http, settings, store, guard) -> None:
    assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 200
    assert store.loads == 1
    # A ban written by another replica is picked up only after the cache window.
    store.rows["ip:203.0.113.7"] = AbuseBan(
        subject="ip:203.0.113.7",
        strikes=1,
        permanent=False,
        banned_until=datetime.now(UTC) + timedelta(minutes=15),
    )
    for _ in range(5):
        assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 200
    assert store.loads == 1
    guard._bans_loaded_at -= settings.abuse_ban_cache_seconds + 1
    assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 429
    assert store.loads == 2


async def test_store_outage_fails_open_with_a_local_ban(http, settings, store, monkeypatch):
    monkeypatch.setattr(settings, "abuse_strike_threshold", 2)
    store.fail = True
    assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 200
    bot = _from("203.0.113.7", {"User-Agent": "curl/8.5.0"})
    responses = await _strike_out(http, bot, 2)
    assert [r.status_code for r in responses] == [403, 429]
    assert (await http.get("/me", headers=_from("203.0.113.7"))).status_code == 429
    assert (await http.get("/me", headers=_from("203.0.113.9"))).status_code == 200


async def test_guard_errors_never_break_requests(http, guard, monkeypatch) -> None:
    monkeypatch.setattr(guard, "evaluate", AsyncMock(side_effect=RuntimeError("boom")))
    assert (await http.get("/me")).status_code == 200


async def test_block_logs_are_redacted(http, caplog) -> None:
    caplog.set_level(logging.INFO, logger="app.abuse")
    await http.get(
        "/interviews/questions/1", headers=_from("203.0.113.7", {"User-Agent": "curl/8"})
    )
    assert "abuse.block" in caplog.text and "reason=bot_user_agent" in caplog.text
    assert "203.0.113.0/24" in caplog.text
    assert "203.0.113.7" not in caplog.text


# ── Security headers ──────────────────────────────────────────────────────────


async def test_api_responses_are_noindex_and_authenticated_ones_no_store(client) -> None:
    resp = await client.get("/health")
    assert resp.headers["X-Robots-Tag"] == "noindex, nofollow"
    assert "no-store" not in resp.headers.get("Cache-Control", "")
    resp = await client.get("/health", headers={"Authorization": "Bearer x"})
    assert resp.headers["Cache-Control"] == "no-store"


# ── Admin endpoints ───────────────────────────────────────────────────────────


def _admin_db(*, rows=None, existing=None, get=None) -> MagicMock:
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows or []
    result.scalar_one_or_none.return_value = existing
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.get = AsyncMock(return_value=get)
    return db


@pytest.fixture
def as_user(override_user):
    def _apply(db: MagicMock, role: str | None = None):
        user = make_user()
        user.roles = [UserRole(role=role, scope="")] if role else []
        override_user(user)
        real_app.dependency_overrides[get_db] = lambda: db
        return user

    yield _apply
    abuse.guard.reset()


@pytest.mark.parametrize("role", [None, "content_moderator"])
async def test_ban_admin_endpoints_require_admin(client, as_user, role) -> None:
    as_user(_admin_db(), role)
    ban_id = uuid.uuid4()
    body = {"subject": "ip:203.0.113.7", "reason": "scraping", "permanent": True}
    assert (await client.get("/admin/abuse/bans")).status_code == 403
    assert (await client.post("/admin/abuse/bans", json=body)).status_code == 403
    assert (await client.delete(f"/admin/abuse/bans/{ban_id}")).status_code == 403


async def test_admin_lists_active_bans(client, as_user) -> None:
    row = AbuseBan(
        id=uuid.uuid4(),
        subject="user:user_123",
        reason="rate_limit",
        strikes=2,
        permanent=False,
        banned_until=datetime.now(UTC) + timedelta(hours=1),
    )
    as_user(_admin_db(rows=[row]), "admin")
    resp = await client.get("/admin/abuse/bans")
    assert resp.status_code == 200
    [item] = resp.json()
    assert item["subject"] == "user:user_123" and item["strikes"] == 2


async def test_admin_bans_a_subject(client, as_user) -> None:
    db = _admin_db()
    as_user(db, "admin")
    body = {"subject": " ip:203.0.113.7 ", "reason": "manual", "duration_minutes": 60}
    resp = await client.post("/admin/abuse/bans", json=body)
    assert resp.status_code == 201, resp.text
    row = db.add.call_args.args[0]
    assert row.subject == "ip:203.0.113.7" and row.permanent is False
    assert timedelta(minutes=59) < row.banned_until - datetime.now(UTC) <= timedelta(minutes=60)
    db.commit.assert_awaited_once()
    assert abuse.guard._bans["ip:203.0.113.7"].active(datetime.now(UTC))


@pytest.mark.parametrize(
    "body",
    [
        {"subject": "ip:not-an-ip", "reason": "x", "permanent": True},
        {"subject": "email:a@b.c", "reason": "x", "permanent": True},
        {"subject": "ip:203.0.113.7", "reason": "x"},
        {"subject": "ip:203.0.113.7", "reason": "x", "permanent": True, "duration_minutes": 5},
        {"subject": "ip:203.0.113.7", "reason": "x", "duration_minutes": 0},
    ],
)
async def test_admin_ban_validation(client, as_user, body) -> None:
    db = _admin_db()
    as_user(db, "admin")
    assert (await client.post("/admin/abuse/bans", json=body)).status_code == 422
    db.commit.assert_not_awaited()


async def test_admin_unbans_and_resets_strikes(client, as_user) -> None:
    row = AbuseBan(id=uuid.uuid4(), subject="ip:203.0.113.7", reason="x", strikes=4, permanent=True)
    db = _admin_db(get=row)
    as_user(db, "admin")
    abuse.guard.remember_ban(BanRecord(row.subject, None, True))
    resp = await client.delete(f"/admin/abuse/bans/{row.id}")
    assert resp.status_code == 200
    assert (row.permanent, row.banned_until, row.strikes) == (False, None, 0)
    assert "ip:203.0.113.7" not in abuse.guard._bans


async def test_admin_unban_unknown_id_is_404(client, as_user) -> None:
    as_user(_admin_db(get=None), "admin")
    assert (await client.delete(f"/admin/abuse/bans/{uuid.uuid4()}")).status_code == 404
