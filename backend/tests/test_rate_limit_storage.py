"""Rate limits must survive a Redis outage without failing requests."""

import time

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from limits import RateLimitItemPerMinute
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.rate_limit import FallbackLimiter, create_limiter

# Port 1 refuses connections, like a Redis that is down.
DEAD_REDIS = "redis://127.0.0.1:1/0"


@pytest.mark.parametrize("uri", ["memory://", DEAD_REDIS])
def test_fallback_limiter_still_limits(uri: str) -> None:
    limiter = FallbackLimiter(uri)
    item = RateLimitItemPerMinute(2)
    assert limiter.hit(item, "t", "a") is None
    assert limiter.hit(item, "t", "a") is None
    reset_at = limiter.hit(item, "t", "a")
    assert reset_at is not None and reset_at > time.time()
    assert limiter.hit(item, "t", "b") is None


def test_dead_storage_is_not_retried_on_every_request(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = FallbackLimiter(DEAD_REDIS)
    calls: list[int] = []

    def fail(*_: object) -> bool:
        calls.append(1)
        raise ConnectionError

    monkeypatch.setattr(limiter._primary, "hit", fail)
    for _ in range(5):
        limiter.hit(RateLimitItemPerMinute(100), "t", "a")
    assert len(calls) == 1


async def test_route_limits_fall_back_when_redis_is_down() -> None:
    app = FastAPI()
    app.state.limiter = limiter = create_limiter(DEAD_REDIS)
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    @app.get("/x")
    @limiter.limit("2/minute")
    async def route(request: Request) -> dict[str, bool]:
        return {"ok": True}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        codes = [(await client.get("/x")).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
