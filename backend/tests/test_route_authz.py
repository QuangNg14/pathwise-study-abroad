"""Route-level authz regression.

Every APIRoute must reject anonymous callers unless it is listed in PUBLIC_ROUTES with
a reason. A new endpoint that forgets its auth dependency fails here until it is either
protected or consciously added to the allowlist.
"""

import pytest
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from app.auth.clerk import get_current_user, require_admin, require_pro
from app.main import app

from .conftest import make_user

DUMMY_ID = "00000000-0000-0000-0000-000000000000"

PUBLIC_ROUTES: dict[tuple[str, str], str] = {
    ("GET", "/health"): "liveness probe used by Docker and Container Apps",
    ("GET", "/billing/plans"): "pricing page before sign-in",
    ("GET", "/billing/tiers"): "pricing page before sign-in",
    ("GET", "/billing/market"): "pricing page market and currency before sign-in",
    ("GET", "/billing/costs"): "pricing page lists AI credit costs before sign-in",
    ("GET", "/billing/sepay/plans"): "pricing page before sign-in",
    ("GET", "/billing/payos/plans"): "pricing page before sign-in",
    ("GET", "/billing/dodo/plans"): "pricing page before sign-in",
    ("POST", "/billing/webhook"): "Stripe webhook, authenticated by signature",
    ("POST", "/billing/sepay/webhook"): "SePay webhook, authenticated by HMAC",
    ("POST", "/billing/payos/webhook"): "PayOS webhook, authenticated by checksum",
    ("POST", "/billing/dodo/webhook"): "Dodo webhook, authenticated by Standard Webhooks signature",
    ("GET", "/mock-interview/tracks"): "public mock-interview catalog",
    ("GET", "/mock-interview/tracks/{slug}/problems"): "public mock-interview catalog",
    ("GET", "/mock-interview/tracks/{slug}/phases"): "public mock-interview catalog",
    ("POST", "/newsletter/subscribe"): "anonymous signup, double opt-in",
    ("GET", "/newsletter/confirm"): "mail-client link, token in query",
    ("GET", "/newsletter/unsubscribe"): "mail-client link, token in query",
    ("POST", "/newsletter/unsubscribe"): "RFC 8058 one-click unsubscribe",
    ("GET", "/me/entitlements"): "reports anonymous teaser limits, optional auth",
    ("GET", "/app-config"): "native client bootstrap: version gate, flags and links, no user data",
    ("POST", "/feedback"): "anonymous feedback form, rate limited, honeypot",
    ("POST", "/csp-report"): "browser CSP violation reports, rate limited, log only",
    ("GET", "/points/bounties"): "public list of companies needing questions",
    ("GET", "/pillars"): "public pillar hub index, entry counts only",
    ("GET", "/pillars/{slug}"): "public pillar hub, teaser for anonymous, optional auth",
    ("GET", "/journey/features"): "study-abroad pillar flags for the caller, optional auth",
    ("POST", "/journey/waitlist"): "Phase 0 waitlist, rate limited, honeypot, no enumeration",
    ("GET", "/catalog/scholarships"): "public verified scholarship catalog, rate limited",
    ("GET", "/catalog/programs"): "public verified program catalog, rate limited",
    ("GET", "/catalog/institutions"): "public verified institution search, rate limited",
    ("GET", "/catalog/calendar"): "public verified deadline calendar, rate limited",
    ("GET", "/catalog/calendar.ics"): "public .ics feed; private feed authorised by a hashed token",
}

# Reachable anonymously today but should not be. Not requested here because the handler
# would run (DB plus a paid LLM call); tracked so the gap stays visible until fixed.
KNOWN_UNPROTECTED: dict[tuple[str, str], str] = {}

_AUTH_DEPENDENCIES = {get_current_user, require_admin, require_pro}


def _api_routes() -> list[tuple[str, str]]:
    return sorted(
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if isinstance(route.original_route, APIRoute)
        for method in route.methods
    )


def _route(method: str, path: str) -> RouteContext:
    for route in iter_route_contexts(app.routes):
        if (
            isinstance(route.original_route, APIRoute)
            and route.path == path
            and method in route.methods
        ):
            return route
    raise LookupError(f"{method} {path}")


def _dependency_calls(dependant) -> set:
    calls = set()
    for sub in dependant.dependencies:
        calls.add(sub.call)
        calls |= _dependency_calls(sub)
    return calls


def _fill_path(path: str) -> str:
    out, i = [], 0
    while i < len(path):
        if path[i] == "{":
            i = path.index("}", i) + 1
            out.append(DUMMY_ID)
        else:
            out.append(path[i])
            i += 1
    return "".join(out)


PROTECTED_ROUTES = [
    r for r in _api_routes() if r not in PUBLIC_ROUTES and r not in KNOWN_UNPROTECTED
]


def test_allowlists_reference_existing_routes() -> None:
    routes = set(_api_routes())
    stale = (set(PUBLIC_ROUTES) | set(KNOWN_UNPROTECTED)) - routes
    assert not stale, f"allowlist entries for routes that no longer exist: {sorted(stale)}"


def test_retired_salary_and_stories_routes_stay_removed() -> None:
    # Their tables only exist as _legacy_* in production, so any route here would 500.
    retired = [p for _, p in _api_routes() if p.startswith(("/salary", "/stories"))]
    assert not retired


@pytest.mark.parametrize(("method", "path"), PROTECTED_ROUTES, ids=lambda v: v)
async def test_route_rejects_anonymous(client, method, path) -> None:
    resp = await client.request(method, _fill_path(path))
    assert resp.status_code in (401, 403), (
        f"{method} {path} returned {resp.status_code} without credentials"
    )


@pytest.mark.parametrize(("method", "path"), sorted(KNOWN_UNPROTECTED))
def test_known_unprotected_routes_still_lack_auth(method, path) -> None:
    calls = _dependency_calls(_route(method, path).dependant)
    if calls & _AUTH_DEPENDENCIES:
        pytest.skip(f"{method} {path} is now protected; remove it from KNOWN_UNPROTECTED")


# ── /health/detailed ─────────────────────────────────────────────────────────


async def test_health_stays_public(client) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200


async def test_health_detailed_rejects_anonymous(client) -> None:
    resp = await client.get("/health/detailed")
    assert resp.status_code in (401, 403)


async def test_health_detailed_rejects_non_admin(client, override_user) -> None:
    override_user(make_user(is_admin=False))
    resp = await client.get("/health/detailed")
    assert resp.status_code == 403


async def test_health_detailed_admits_admin(client, override_user) -> None:
    override_user(make_user(is_admin=True))
    resp = await client.get("/health/detailed")
    assert resp.status_code == 200
    assert "database" in resp.json()["checks"]


# ── Admin routes are role-gated ──────────────────────────────────────────────

ADMIN_ONLY_ROUTES = [
    ("GET", "/admin/usage"),
    ("GET", "/admin/usage/daily"),
    ("GET", "/admin/invite-codes"),
    ("POST", "/admin/invite-codes"),
    ("PATCH", "/admin/invite-codes/{code_id}/deactivate"),
    ("POST", "/admin/users/grant-credits"),
    ("GET", "/admin/users"),
    ("POST", "/admin/users/{user_id}/roles"),
    ("DELETE", "/admin/users/{user_id}/roles/{role}"),
    ("GET", "/admin/abuse/bans"),
    ("POST", "/admin/abuse/bans"),
    ("DELETE", "/admin/abuse/bans/{ban_id}"),
]
MODERATOR_ROUTES = [
    ("GET", "/admin/contributions"),
    ("POST", "/admin/contributions/{contribution_id}/review"),
    ("GET", "/admin/feedback"),
    ("POST", "/admin/feedback/{feedback_id}/status"),
    ("GET", "/review/accuracy"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY_ROUTES + MODERATOR_ROUTES)
def test_admin_routes_depend_on_session_auth(method, path) -> None:
    assert get_current_user in _dependency_calls(_route(method, path).dependant)


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY_ROUTES)
async def test_admin_routes_reject_moderator(client, override_user, method, path) -> None:
    from app.models.user_role import UserRole

    user = make_user()
    user.roles = [UserRole(role="content_moderator", scope="")]
    override_user(user)
    target = _fill_path(path).replace(f"/roles/{DUMMY_ID}", "/roles/admin")
    resp = await client.request(method, target, params={"email": "ab"}, json={"role": "admin"})
    assert resp.status_code == 403


@pytest.mark.parametrize(("method", "path"), MODERATOR_ROUTES)
async def test_moderator_routes_reject_regular_user(client, override_user, method, path) -> None:
    override_user(make_user())
    resp = await client.request(method, _fill_path(path), json={"status": "resolved"})
    assert resp.status_code == 403
