"""Shared async HTTP for the scholarly clients.

Responses are cached in Postgres (external_api_cache) so every replica shares one cache; the key
is sha256(source + normalized URL), with credentials and the contact address left out of the
URL. A source that times out, rate-limits or errors never fails the request: the caller gets a
stale cached copy when one exists, otherwise the source is recorded as unavailable and the
caller degrades to partial results.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.research import ExternalApiCache

logger = logging.getLogger(__name__)

T = TypeVar("T")

TTL_RECORD = timedelta(days=7)
TTL_SEARCH = timedelta(days=1)
# A 404 is cached briefly so a fabricated DOI is not re-queried on every run.
TTL_MISSING = timedelta(days=1)

TIMEOUT = httpx.Timeout(12.0, connect=5.0)
RETRY_DELAY_SECONDS = 0.5
# Per-request concurrency per source; Semantic Scholar's keyless pool allows about 1 rps.
CONCURRENCY: dict[str, int] = {
    "openalex": 4,
    "semantic_scholar": 1,
    "crossref": 3,
    "orcid": 3,
    "nsf": 3,
    "nih": 3,
}
_UNKEYED_PARAMS = frozenset({"api_key", "mailto"})

# Tests install an httpx.MockTransport here; production leaves it None (real network).
transport: httpx.AsyncBaseTransport | None = None


def user_agent() -> str:
    mailto = get_settings().crossref_mailto
    return f"PathwisePrep/1.0 (+https://pathwiseprep.com; mailto:{mailto})"


class SourceUnavailableError(Exception):
    def __init__(self, source: str, reason: str) -> None:
        super().__init__(f"{source}: {reason}")
        self.source = source
        self.reason = reason


def normalized_url(url: str, params: Mapping[str, Any] | None = None, body: Any = None) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query)]
    query += [(k, str(v)) for k, v in (params or {}).items() if v is not None]
    kept = sorted((k, v) for k, v in query if k not in _UNKEYED_PARAMS)
    out = urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(kept), ""))
    if body is not None:
        out += "#" + json.dumps(body, sort_keys=True, separators=(",", ":"))
    return out


def cache_key(source: str, normalized: str) -> str:
    return hashlib.sha256(f"{source}\n{normalized}".encode()).hexdigest()


class ScholarFetcher:
    """One per request: a shared httpx client, cache I/O serialized on the request's session
    (one AsyncSession cannot run concurrent statements), and the sources that were down."""

    def __init__(self, db: AsyncSession | None) -> None:
        self.db = db
        self.unavailable: dict[str, str] = {}
        self._db_lock = asyncio.Lock()
        self._limits = {name: asyncio.Semaphore(n) for name, n in CONCURRENCY.items()}
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> ScholarFetcher:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def notes(self) -> list[dict[str, str]]:
        return [{"source": s, "reason": r} for s, r in sorted(self.unavailable.items())]

    async def attempt(self, call: Awaitable[T], default: T) -> T:
        try:
            return await call
        except SourceUnavailableError:
            return default

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=TIMEOUT,
                headers={"User-Agent": user_agent(), "Accept": "application/json"},
                transport=transport,
                follow_redirects=False,
            )
        return self._client

    async def get_json(
        self,
        source: str,
        url: str,
        *,
        ttl: timedelta,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        json_body: Any = None,
        shape: Callable[[Any], Any] | None = None,
    ) -> Any | None:
        """The JSON body, or None when the record does not exist (HTTP 404).

        ``shape`` trims a response to the fields the client reads before it is cached, so
        incidental personal data in a payload (contact details) is never stored.
        Raises SourceUnavailableError (and records it) when the source failed and nothing is
        cached.
        """
        normalized = normalized_url(url, params, json_body)
        key = cache_key(source, normalized)
        cached = await self._cache_get(key)
        if cached is not None and cached[2] > datetime.now(UTC):
            return cached[1] if cached[0] < 400 else None
        try:
            status, body = await self._request(source, url, params, headers, json_body)
        except SourceUnavailableError as exc:
            if cached is not None and cached[0] < 400:
                return cached[1]
            self.unavailable.setdefault(source, exc.reason)
            raise
        if shape is not None and body is not None:
            body = shape(body)
        await self._cache_put(
            key, source, normalized, status, body, TTL_MISSING if status == 404 else ttl
        )
        return body

    async def _request(
        self,
        source: str,
        url: str,
        params: Mapping[str, Any] | None,
        headers: Mapping[str, str] | None,
        json_body: Any,
    ) -> tuple[int, Any]:
        reason = "no response"
        method = "POST" if json_body is not None else "GET"
        limit = self._limits.setdefault(source, asyncio.Semaphore(2))
        for attempt in range(2):
            async with limit:
                try:
                    resp = await self._http().request(
                        method, url, params=params, headers=headers, json=json_body
                    )
                except httpx.TimeoutException:
                    reason = "timeout"
                except httpx.HTTPError as exc:
                    reason = type(exc).__name__
                else:
                    if resp.status_code == 404:
                        return 404, None
                    if 200 <= resp.status_code < 300:
                        try:
                            return resp.status_code, resp.json()
                        except ValueError as exc:
                            raise SourceUnavailableError(source, "invalid response") from exc
                    reason = (
                        "rate limited" if resp.status_code == 429 else f"HTTP {resp.status_code}"
                    )
                    if resp.status_code < 500:
                        break
            if attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
        logger.info("scholar source %s unavailable: %s", source, reason)
        raise SourceUnavailableError(source, reason)

    async def _cache_get(self, key: str) -> tuple[int, Any, datetime] | None:
        if self.db is None:
            return None
        async with self._db_lock:
            try:
                row = (
                    await self.db.execute(
                        select(
                            ExternalApiCache.status,
                            ExternalApiCache.body,
                            ExternalApiCache.expires_at,
                        ).where(ExternalApiCache.key == key)
                    )
                ).first()
            except Exception:
                logger.warning("external_api_cache read failed", exc_info=True)
                await self.db.rollback()
                return None
        return (int(row[0]), row[1], row[2]) if row is not None else None

    async def _cache_put(
        self, key: str, source: str, url: str, status: int, body: Any, ttl: timedelta
    ) -> None:
        if self.db is None:
            return
        now = datetime.now(UTC)
        stmt = insert(ExternalApiCache).values(
            key=key,
            source=source,
            url=url,
            status=status,
            body=body,
            fetched_at=now,
            expires_at=now + ttl,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[ExternalApiCache.key],
            set_={
                "url": stmt.excluded.url,
                "status": stmt.excluded.status,
                "body": stmt.excluded.body,
                "fetched_at": stmt.excluded.fetched_at,
                "expires_at": stmt.excluded.expires_at,
            },
        )
        async with self._db_lock:
            try:
                await self.db.execute(stmt)
                await self.db.commit()
            except Exception:
                logger.warning("external_api_cache write failed", exc_info=True)
                await self.db.rollback()
