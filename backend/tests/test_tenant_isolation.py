"""Tenant-isolation + rate-limit structural tests.

The strongest cheap guard against cross-user data leaks is to assert that every
user-scoped route authenticates the caller. If someone later adds a route that reads
or writes per-user data without an auth dependency, this test fails before it ships.

We walk each route's dependency tree and require that user-private endpoints depend on
``get_current_user`` (directly or transitively via ``require_pro`` / ``require_admin``).
"""

import pytest
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from app.auth.clerk import get_current_user, require_admin, require_pro
from app.main import app
from app.rate_limit import limiter

# Endpoints that serve or mutate a single user's private data. Each MUST authenticate.
MUST_AUTHENTICATE = {
    ("GET", "/profile"),
    ("PATCH", "/profile"),
    ("GET", "/billing/balance"),
    ("POST", "/billing/checkout"),
    ("GET", "/learning/progress"),
    ("POST", "/learning/lessons/{slug}/complete"),
    ("GET", "/practice/submissions"),
    ("POST", "/practice/problems/{problem_id}/submit"),
    ("GET", "/mock-interview/sessions"),
    ("POST", "/mock-interview/sessions"),
}


def _dependency_calls(route: RouteContext) -> set:
    calls = set()
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if dep.call is not None:
            calls.add(dep.call)
        stack.extend(dep.dependencies)
    return calls


def _route_index() -> dict:
    index = {}
    for route in iter_route_contexts(app.routes):
        if not isinstance(route.original_route, APIRoute):
            continue
        for method in route.methods:
            if method == "HEAD":
                continue
            index[(method, route.path)] = route
    return index


@pytest.mark.parametrize("method,path", sorted(MUST_AUTHENTICATE))
def test_user_scoped_endpoint_requires_auth(method, path) -> None:
    index = _route_index()
    route = index.get((method, path))
    assert route is not None, f"{method} {path} not found in app routes"
    calls = _dependency_calls(route)
    assert calls & {get_current_user, require_pro, require_admin}, (
        f"{method} {path} does not authenticate the caller — tenant-isolation risk"
    )


def test_no_user_data_router_is_globally_open() -> None:
    """Sanity: the resumes/profile/ai routers never expose an unauthenticated route."""
    index = _route_index()
    private_prefixes = ("/resumes", "/profile", "/ai/")
    for (method, path), route in index.items():
        if not path.startswith(private_prefixes):
            continue
        calls = _dependency_calls(route)
        assert calls & {get_current_user, require_pro, require_admin}, (
            f"{method} {path} under a private router is missing auth"
        )


# ── Rate limiting ────────────────────────────────────────────────────────────


async def test_rate_limiter_enforces_429() -> None:
    """End-to-end: the shared limiter returns 429 once a route's limit is exceeded."""
    from fastapi import FastAPI, Request
    from httpx import ASGITransport, AsyncClient
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded
    from slowapi.middleware import SlowAPIMiddleware

    limiter.reset()
    probe = FastAPI()
    probe.state.limiter = limiter
    probe.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    probe.add_middleware(SlowAPIMiddleware)

    @probe.get("/probe")
    @limiter.limit("3/minute")
    async def _probe(request: Request) -> dict:
        return {"ok": True}

    transport = ASGITransport(app=probe)
    headers = {"authorization": "Bearer ratelimitprobe"}
    async with AsyncClient(transport=transport, base_url="http://rl-test") as ac:
        codes = [(await ac.get("/probe", headers=headers)).status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200], codes
    assert codes[3] == 429, codes
    limiter.reset()
