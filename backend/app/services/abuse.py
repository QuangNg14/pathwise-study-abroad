"""Anti-scraping and abuse protection, evaluated per request by AbuseProtectionMiddleware.

Order: exemptions, active ban, bot heuristics (content GETs), global rate limits, then the
daily distinct detail-view cap. Every block is a strike; ``abuse_strike_threshold`` strikes
within ``abuse_strike_window_seconds`` escalate to a ban persisted in ``abuse_bans`` so it
holds across replicas. Strikes, detail-view sets and the ban snapshot are per process;
rate-limit counters share RATE_LIMIT_STORAGE_URI with slowapi.

Signed-in callers (verified Clerk token) are keyed per user; only anonymous callers are keyed
per IP, so carrier-grade NAT does not pool signed-in users into one bucket.
"""

import asyncio
import hashlib
import ipaddress
import logging
import math
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from limits import (
    RateLimitItem,
    RateLimitItemPerHour,
    RateLimitItemPerMinute,
    RateLimitItemPerSecond,
)
from limits.storage import storage_from_string
from limits.strategies import FixedWindowRateLimiter
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers, QueryParams
from starlette.responses import JSONResponse
from starlette.types import Scope

from app.config import Settings, get_settings
from app.models.abuse import AbuseBan
from app.models.user import PRO_TIERS
from app.models.user_role import Role
from app.utils.client_ip import client_ip_from_scope

logger = logging.getLogger("app.abuse")

# Automatic ban ladder; past its end bans are permanent and only an admin can lift them.
BAN_LADDER: tuple[timedelta, ...] = (
    timedelta(minutes=15),
    timedelta(hours=24),
    timedelta(days=7),
)

# Store calls run on the request path, so a slow database must not stall it.
_STORE_TIMEOUT_SECONDS = 3.0
_USER_CLASS_TTL_SECONDS = 300.0
_MAX_TRACKED_SUBJECTS = 50_000

# Unauthenticated landing-page SSR (Vercel, no Origin), webhooks and health checks.
EXEMPT_PATHS = frozenset(
    {
        "/public/stats",
        "/public/companies",
        "/app-config",
        "/interviews/companies/public",
        "/billing/webhook",
        "/billing/sepay/webhook",
        "/billing/payos/webhook",
    }
)
LANDING_RESUME_LIMIT = 5

CONTENT_PREFIXES = (
    "/interviews",
    "/practice",
    "/mock-interview",
    "/guides",
    "/library",
    "/learning",
    "/resume-profiles",
    "/examples",
    "/jobs",
    "/kb",
    "/solutions",
    "/pillars",
)

DETAIL_PATTERNS = tuple(
    re.compile(p)
    for p in (
        r"^/interviews/questions/[^/]+$",
        r"^/interviews/structured/(?!stats$)[^/]+$",
        r"^/interviews/companies/(?!public$)[^/]+$",
        r"^/practice/problems/[^/]+$",
        r"^/mock-interview/tracks/[^/]+/problems$",
        r"^/library/oas/(?!companies$)[^/]+$",
        r"^/library/resources/[^/]+$",
        r"^/library/companies/[^/]+/prep(?:-guides)?$",
        r"^/learning/lessons/[^/]+$",
        r"^/resume-profiles/(?!filters$|access$)[^/]+$",
        r"^/guides/[^/]+$",
        r"^/jobs/[^/]+$",
    )
)

SCRAPER_UA_TOKENS = (
    "python-requests",
    "python-urllib",
    "python-httpx",
    "httpx",
    "aiohttp",
    "scrapy",
    "curl/",
    "wget",
    "go-http-client",
    "okhttp",
    "java/",
    "apache-httpclient",
    "libwww",
    "lwp::",
    "httpie",
    "postmanruntime",
    "insomnia",
    "headlesschrome",
    "phantomjs",
    "puppeteer",
    "playwright",
    "selenium",
    "webdriver",
    "node-fetch",
    "axios/",
    "undici",
    "gptbot",
    "chatgpt-user",
    "oai-searchbot",
    "ccbot",
    "claudebot",
    "claude-web",
    "anthropic-ai",
    "cohere-ai",
    "google-extended",
    "googlebot",
    "bingbot",
    "applebot",
    "bytespider",
    "perplexitybot",
    "amazonbot",
    "youbot",
    "diffbot",
    "imagesiftbot",
    "timpibot",
    "omgili",
    "dataforseobot",
    "ahrefsbot",
    "semrushbot",
    "mj12bot",
    "petalbot",
    "dotbot",
    "blexbot",
    "yandexbot",
    "baiduspider",
    "crawler",
    "spider",
)
SCRAPER_UA_RE = re.compile(
    "|".join(re.escape(t) for t in SCRAPER_UA_TOKENS) + r"|^node$", re.IGNORECASE
)

_PAID_TIERS = frozenset(t.value for t in PRO_TIERS)
_STAFF_ROLES = (Role.admin.value, Role.content_moderator.value, Role.data_moderator.value)


# ── Request classification ────────────────────────────────────────────────────


def _int_param(value: str | None, default: int) -> int:
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


def is_exempt(method: str, path: str, query: QueryParams) -> bool:
    path = path.rstrip("/") or "/"
    if method == "OPTIONS" or path.startswith("/health") or path in EXEMPT_PATHS:
        return True
    # Public company pages are server-rendered on Vercel; the endpoint serves cached teasers.
    if method in ("GET", "HEAD") and path.startswith("/public/companies/"):
        return True
    if method in ("GET", "HEAD") and path == "/resume-profiles":
        return (
            _int_param(query.get("limit"), 24) <= LANDING_RESUME_LIMIT
            and _int_param(query.get("offset"), 0) == 0
        )
    return False


def is_content_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in CONTENT_PREFIXES)


def is_detail_path(path: str) -> bool:
    return any(p.match(path) for p in DETAIL_PATTERNS)


def is_scraper_user_agent(user_agent: str) -> bool:
    return not user_agent.strip() or bool(SCRAPER_UA_RE.search(user_agent))


# ── Bans ──────────────────────────────────────────────────────────────────────


def ban_duration(level: int) -> timedelta | None:
    """Length of the ``level``-th automatic ban (1-based); None means permanent."""
    return BAN_LADDER[max(level, 1) - 1] if level <= len(BAN_LADDER) else None


@dataclass(frozen=True)
class BanRecord:
    subject: str
    banned_until: datetime | None
    permanent: bool

    @classmethod
    def from_row(cls, row: AbuseBan) -> "BanRecord":
        return cls(row.subject, row.banned_until, row.permanent)

    def active(self, now: datetime) -> bool:
        return self.permanent or (self.banned_until is not None and self.banned_until > now)

    def retry_after(self, now: datetime) -> int | None:
        if self.permanent or self.banned_until is None:
            return None
        return max(1, math.ceil((self.banned_until - now).total_seconds()))


def apply_escalation(
    row: AbuseBan, now: datetime, reason: str, path: str | None, user_agent: str | None
) -> None:
    row.strikes = (row.strikes or 0) + 1
    duration = ban_duration(row.strikes)
    row.permanent = duration is None
    row.banned_until = None if duration is None else now + duration
    row.reason = reason[:200]
    row.last_path = path[:300] if path else None
    row.last_user_agent = user_agent[:300] if user_agent else None


def normalize_subject(subject: str) -> str:
    """Validate an admin-supplied subject: ``ip:<address>`` or ``user:<clerk_id>``."""
    kind, _, value = subject.strip().partition(":")
    value = value.strip()
    if kind == "ip":
        return f"ip:{ipaddress.ip_address(value)}"
    if kind == "user" and value and len(value) <= 190 and value.isprintable():
        return f"user:{value}"
    raise ValueError("subject must be ip:<address> or user:<clerk_id>")


def _session() -> AsyncSession:
    from app import database

    database._get_engine()
    assert database._AsyncSessionLocal is not None, "Engine not initialized"
    return database._AsyncSessionLocal()


class BanStore(Protocol):
    async def load_active(self) -> list[BanRecord]: ...

    async def escalate(
        self, subject: str, reason: str, path: str | None, user_agent: str | None
    ) -> BanRecord: ...


class DatabaseBanStore:
    async def load_active(self) -> list[BanRecord]:
        async with _session() as db:
            rows = (
                await db.execute(
                    select(AbuseBan.subject, AbuseBan.banned_until, AbuseBan.permanent).where(
                        or_(AbuseBan.permanent.is_(True), AbuseBan.banned_until > datetime.now(UTC))
                    )
                )
            ).all()
        return [BanRecord(subject, until, permanent) for subject, until, permanent in rows]

    async def escalate(
        self, subject: str, reason: str, path: str | None, user_agent: str | None
    ) -> BanRecord:
        # Row lock serializes replicas escalating the same subject; a concurrent first
        # insert loses on the unique subject and retries against the winner's row.
        for _ in range(2):
            async with _session() as db:
                row = (
                    await db.execute(
                        select(AbuseBan).where(AbuseBan.subject == subject).with_for_update()
                    )
                ).scalar_one_or_none()
                now = datetime.now(UTC)
                if row is not None and row.is_active(now):
                    return BanRecord.from_row(row)
                if row is None:
                    row = AbuseBan(subject=subject, strikes=0, permanent=False, reason=reason)
                    db.add(row)
                apply_escalation(row, now, reason, path, user_agent)
                try:
                    await db.commit()
                except IntegrityError:
                    await db.rollback()
                    continue
                return BanRecord.from_row(row)
        raise RuntimeError("ban escalation lost two insert races")


# ── Identity ──────────────────────────────────────────────────────────────────


async def verified_token_subject(token: str) -> str | None:
    """Clerk ``sub`` of a signature-verified token, else None (treated as anonymous).

    Unverified subjects would let a scraper mint a fresh per-user bucket per request. No
    rotation retry here: get_current_user already refreshes the shared JWKS cache.
    """
    from app.auth import clerk

    if not get_settings().clerk_expected_issuer:
        return None
    try:
        claims = clerk._decode(token, await clerk._fetch_jwks())
    except Exception:
        return None
    sub = claims.get("sub")
    return sub if isinstance(sub, str) and sub else None


async def lookup_user_class(clerk_id: str) -> str | None:
    """Detail-cap class: "staff", "paid" or "free"; None if the user has no row yet."""
    async with _session() as db:
        row = (
            await db.execute(
                text(
                    "SELECT u.tier::text, u.email, u.is_admin OR EXISTS ("
                    "SELECT 1 FROM user_roles r WHERE r.user_id = u.id AND r.role = ANY(:staff)) "
                    "FROM users u WHERE u.clerk_id = :sub"
                ),
                {"sub": clerk_id, "staff": list(_STAFF_ROLES)},
            )
        ).first()
    if row is None:
        return None
    tier, email, staff = row
    admin_emails = {e.strip().lower() for e in get_settings().admin_emails.split(",") if e.strip()}
    if staff or (email and email.lower() in admin_emails):
        return "staff"
    return "paid" if tier in _PAID_TIERS else "free"


# ── Responses and logging ─────────────────────────────────────────────────────

_NO_STORE = {"Cache-Control": "no-store"}


def too_many_requests(retry_after: int) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": "too_many_requests", "retry_after": retry_after},
        headers={**_NO_STORE, "Retry-After": str(retry_after)},
    )


def access_denied() -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": "access_denied"}, headers=_NO_STORE)


def ban_response(ban: BanRecord, now: datetime) -> JSONResponse:
    retry_after = ban.retry_after(now)
    return access_denied() if retry_after is None else too_many_requests(retry_after)


def masked_ip(ip: str) -> str:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "unknown"
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def subject_tag(subject: str) -> str:
    kind, _, _ = subject.partition(":")
    return f"{kind}:{hashlib.sha256(subject.encode()).hexdigest()[:12]}"


@dataclass(frozen=True)
class _Context:
    subject: str
    ip: str
    method: str
    path: str
    user_agent: str


def _log(event: str, ctx: _Context, level: int = logging.WARNING, **fields: object) -> None:
    extra = " ".join(f"{k}={v}" for k, v in fields.items())
    logger.log(
        level,
        "%s subject=%s ip=%s method=%s path=%s %s",
        event,
        subject_tag(ctx.subject),
        masked_ip(ctx.ip),
        ctx.method,
        ctx.path[:200],
        extra,
    )


# ── Guard ─────────────────────────────────────────────────────────────────────

TokenVerifier = Callable[[str], Awaitable[str | None]]
UserClassLookup = Callable[[str], Awaitable[str | None]]


def _seconds_until_utc_midnight(now: datetime) -> int:
    tomorrow = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
    return max(1, math.ceil((tomorrow - now).total_seconds()))


class AbuseGuard:
    def __init__(
        self,
        store: BanStore | None = None,
        verify_token: TokenVerifier | None = None,
        user_class: UserClassLookup | None = None,
    ) -> None:
        self.store: BanStore = store or DatabaseBanStore()
        self.verify_token: TokenVerifier = verify_token or verified_token_subject
        self.user_class: UserClassLookup = user_class or lookup_user_class
        self.reset()

    def reset(self) -> None:
        """Drop all in-process state (counters, strikes, ban snapshot)."""
        self._limiter = FixedWindowRateLimiter(
            storage_from_string(get_settings().rate_limit_storage_uri)
        )
        self._strikes: dict[str, deque[float]] = {}
        self._detail_day: date | None = None
        self._detail_views: dict[str, set[str]] = {}
        self._user_classes: dict[str, tuple[float, str]] = {}
        self._bans: dict[str, BanRecord] = {}
        self._bans_loaded_at = float("-inf")
        self._bans_lock = asyncio.Lock()

    # Admin endpoints update this replica immediately; others catch up on the next refresh.
    def remember_ban(self, ban: BanRecord) -> None:
        self._bans[ban.subject] = ban

    def forget_ban(self, subject: str) -> None:
        self._bans.pop(subject, None)
        self._strikes.pop(subject, None)

    async def evaluate(self, scope: Scope) -> JSONResponse | None:
        """A blocking response for this request, or None to let it through."""
        settings = get_settings()
        if not settings.abuse_protection_active:
            return None
        method: str = scope["method"]
        path: str = scope["path"]
        if is_exempt(method, path, QueryParams(scope.get("query_string", b""))):
            return None

        headers = Headers(scope=scope)
        user_sub = await self._user_subject(headers)
        ip = client_ip_from_scope(scope)
        ctx = _Context(
            subject=f"user:{user_sub}" if user_sub else f"ip:{ip}",
            ip=ip,
            method=method,
            path=path,
            user_agent=headers.get("user-agent", ""),
        )

        now = datetime.now(UTC)
        ban = await self._active_ban(ctx.subject, now, settings)
        if ban is not None:
            _log("abuse.banned_request", ctx, logging.INFO, permanent=ban.permanent)
            return ban_response(ban, now)

        reason = self._bot_reason(method, path, headers, ctx.user_agent, settings)
        if reason:
            return await self._block(ctx, reason, settings)

        retry_after = self._rate_limited(ctx.subject, user_sub is not None, settings)
        if retry_after is not None:
            return await self._block(ctx, "rate_limit", settings, retry_after)

        if method in ("GET", "HEAD") and is_detail_path(path):
            if await self._detail_capped(ctx.subject, user_sub, path, now, settings):
                return await self._block(
                    ctx, "detail_cap", settings, _seconds_until_utc_midnight(now)
                )
        return None

    async def _user_subject(self, headers: Headers) -> str | None:
        auth = headers.get("authorization", "")
        if not auth.startswith("Bearer ") or not auth[7:].strip():
            return None
        try:
            return await self.verify_token(auth[7:].strip())
        except Exception:
            return None

    @staticmethod
    def _bot_reason(
        method: str, path: str, headers: Headers, user_agent: str, settings: Settings
    ) -> str | None:
        if method not in ("GET", "HEAD") or not is_content_path(path):
            return None
        if is_scraper_user_agent(user_agent):
            return "bot_user_agent"
        # The browser app always calls cross-origin, so its content requests carry Origin.
        allowed = {o.rstrip("/") for o in settings.allowed_origins}
        if headers.get("origin", "").rstrip("/") not in allowed:
            return "origin_not_allowed"
        return None

    def _rate_limited(self, subject: str, signed_in: bool, settings: Settings) -> int | None:
        per_minute, per_hour = (
            (settings.abuse_user_per_minute, settings.abuse_user_per_hour)
            if signed_in
            else (settings.abuse_anon_per_minute, settings.abuse_anon_per_hour)
        )
        items: tuple[RateLimitItem, ...] = (
            RateLimitItemPerSecond(settings.abuse_burst_limit, settings.abuse_burst_window_seconds),
            RateLimitItemPerMinute(per_minute),
            RateLimitItemPerHour(per_hour),
        )
        for item in items:
            if not self._limiter.hit(item, "abuse", subject):
                reset_at = self._limiter.get_window_stats(item, "abuse", subject).reset_time
                return max(1, math.ceil(reset_at - time.time()))
        return None

    async def _detail_capped(
        self, subject: str, user_sub: str | None, path: str, now: datetime, settings: Settings
    ) -> bool:
        today = now.date()
        if self._detail_day != today:
            self._detail_views.clear()
            self._detail_day = today
        seen = self._detail_views.setdefault(subject, set())
        key = path.lower()
        if key in seen:
            return False
        cap = await self._detail_cap(user_sub, len(seen), settings)
        if cap is not None and len(seen) >= cap:
            return True
        seen.add(key)
        return False

    async def _detail_cap(self, user_sub: str | None, used: int, settings: Settings) -> int | None:
        if user_sub is None:
            return settings.abuse_detail_views_anon_per_day
        # The tier lookup only matters once a user is past the free allowance.
        if used < settings.abuse_detail_views_free_per_day:
            return settings.abuse_detail_views_free_per_day
        user_class = await self._cached_user_class(user_sub)
        if user_class == "staff":
            return None
        if user_class == "free":
            return settings.abuse_detail_views_free_per_day
        return settings.abuse_detail_views_paid_per_day

    async def _cached_user_class(self, user_sub: str) -> str:
        cached = self._user_classes.get(user_sub)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        try:
            user_class = await asyncio.wait_for(
                self.user_class(user_sub), timeout=_STORE_TIMEOUT_SECONDS
            )
        except Exception as exc:
            # Unknown is treated as paid: fail open to the larger cap.
            logger.warning("abuse.user_class_lookup_failed error=%s", type(exc).__name__)
            return "paid"
        if len(self._user_classes) >= _MAX_TRACKED_SUBJECTS:
            self._user_classes.clear()
        resolved = user_class or "free"
        self._user_classes[user_sub] = (time.monotonic() + _USER_CLASS_TTL_SECONDS, resolved)
        return resolved

    async def _active_ban(
        self, subject: str, now: datetime, settings: Settings
    ) -> BanRecord | None:
        await self._refresh_bans(settings)
        ban = self._bans.get(subject)
        return ban if ban is not None and ban.active(now) else None

    async def _refresh_bans(self, settings: Settings) -> None:
        if self._bans_lock.locked():
            return
        if time.monotonic() - self._bans_loaded_at < settings.abuse_ban_cache_seconds:
            return
        async with self._bans_lock:
            try:
                records = await asyncio.wait_for(
                    self.store.load_active(), timeout=_STORE_TIMEOUT_SECONDS
                )
            except Exception as exc:
                # Fail open: keep serving the last snapshot rather than blocking traffic.
                logger.warning("abuse.ban_refresh_failed error=%s", type(exc).__name__)
            else:
                self._bans = {r.subject: r for r in records}
            finally:
                self._bans_loaded_at = time.monotonic()

    def _record_strike(self, subject: str, settings: Settings) -> int:
        now = time.monotonic()
        window_start = now - settings.abuse_strike_window_seconds
        if len(self._strikes) >= _MAX_TRACKED_SUBJECTS:
            for key in [k for k, q in self._strikes.items() if not q or q[-1] < window_start]:
                del self._strikes[key]
        strikes = self._strikes.setdefault(subject, deque())
        while strikes and strikes[0] < window_start:
            strikes.popleft()
        strikes.append(now)
        return len(strikes)

    async def _block(
        self, ctx: _Context, reason: str, settings: Settings, retry_after: int | None = None
    ) -> JSONResponse:
        strikes = self._record_strike(ctx.subject, settings)
        _log("abuse.block", ctx, reason=reason, strikes=strikes)
        if strikes < settings.abuse_strike_threshold:
            return access_denied() if retry_after is None else too_many_requests(retry_after)

        self._strikes.pop(ctx.subject, None)
        try:
            ban = await asyncio.wait_for(
                self.store.escalate(ctx.subject, reason, ctx.path, ctx.user_agent),
                timeout=_STORE_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            # Not persisted: hold a first-rung ban on this replica only.
            logger.warning("abuse.ban_persist_failed error=%s", type(exc).__name__)
            first = ban_duration(1)
            assert first is not None
            ban = BanRecord(ctx.subject, datetime.now(UTC) + first, False)
        self.remember_ban(ban)
        _log(
            "abuse.ban",
            ctx,
            reason=reason,
            permanent=ban.permanent,
            until=ban.banned_until.isoformat() if ban.banned_until else "never",
        )
        return ban_response(ban, datetime.now(UTC))


guard = AbuseGuard()
