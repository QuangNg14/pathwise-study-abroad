"""Offline stand-ins for the scholarly APIs: recorded JSON fixtures behind httpx.MockTransport."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx

HERE = Path(__file__).parent

Reply = Any  # dict/list body, an int status, or a callable(request) -> httpx.Response


def load(name: str) -> Any:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


class Router:
    """Routes requests by host and path prefix; unmatched requests get ``default`` (404)."""

    def __init__(self, default: int = 404) -> None:
        self.default = default
        self.routes: list[tuple[str, str, Callable[[httpx.Request], bool] | None, Reply]] = []
        self.calls: list[httpx.Request] = []

    def add(
        self,
        host: str,
        path: str,
        reply: Reply,
        when: Callable[[httpx.Request], bool] | None = None,
    ) -> Router:
        self.routes.append((host, path, when, reply))
        return self

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        for host, path, when, reply in self.routes:
            if request.url.host != host or not request.url.path.startswith(path):
                continue
            if when is not None and not when(request):
                continue
            if callable(reply):
                return reply(request)
            if isinstance(reply, int):
                return httpx.Response(reply, json={"error": reply})
            return httpx.Response(200, json=reply)
        return httpx.Response(self.default, json={"error": "not found"})

    def hosts(self) -> set[str]:
        return {r.url.host for r in self.calls}


def param(request: httpx.Request, name: str) -> str:
    return request.url.params.get(name, "")


def install(monkeypatch: Any, router: Router) -> Router:
    from app.services.scholar import http

    monkeypatch.setattr(http, "transport", httpx.MockTransport(router))
    monkeypatch.setattr(http, "RETRY_DELAY_SECONDS", 0)
    return router


def cache_db(cached: tuple[int, Any, Any] | None = None) -> MagicMock:
    """An AsyncSession stand-in for the external_api_cache path: reads return ``cached``."""
    db = MagicMock()
    result = MagicMock()
    result.first.return_value = cached
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    return db
