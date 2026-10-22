"""Auth-gate tests.

Verify the security invariants that keep one user's data away from another:
  1. Anonymous callers (no bearer token) are rejected on every user-scoped endpoint.
  2. The Pro gate (require_pro) rejects free-tier users with 403 and admits Pro tiers.
  3. The admin gate (require_admin) rejects non-admins with 403 and admits admins.

HTTPBearer rejects missing credentials before any DB access, so the anonymous tests
are safe to run against the real app without a database.
"""

import pytest

from app.auth.clerk import require_admin, require_pro
from app.models.user import UserTier

from .conftest import make_user

# User-scoped endpoints that MUST reject anonymous callers. GET endpoints are used so
# the request is rejected at the auth layer without tripping body validation first.
PROTECTED_GET_ENDPOINTS = [
    "/profile",
    "/billing/balance",
    "/practice/submissions",
    "/learning/progress",
    "/mock-interview/sessions",
]


@pytest.mark.parametrize("path", PROTECTED_GET_ENDPOINTS)
async def test_anonymous_rejected_on_protected_endpoint(client, path) -> None:
    resp = await client.get(path)
    assert resp.status_code in (401, 403), (
        f"{path} returned {resp.status_code}; expected anonymous caller to be rejected"
    )


# ── require_pro gate ─────────────────────────────────────────────────────────


async def test_require_pro_rejects_free_user() -> None:
    free = make_user(tier=UserTier.free)
    with pytest.raises(Exception) as exc:
        await require_pro(user=free)
    assert getattr(exc.value, "status_code", None) == 403


@pytest.mark.parametrize("tier", [UserTier.pathwise, UserTier.pro, UserTier.team, UserTier.max])
async def test_require_pro_admits_pro_tiers(tier) -> None:
    user = make_user(tier=tier)
    result = await require_pro(user=user)
    assert result is user


# ── require_admin gate ───────────────────────────────────────────────────────


async def test_require_admin_rejects_non_admin() -> None:
    user = make_user(is_admin=False)
    with pytest.raises(Exception) as exc:
        await require_admin(user=user)
    assert getattr(exc.value, "status_code", None) == 403


async def test_require_admin_admits_admin() -> None:
    admin = make_user(is_admin=True)
    result = await require_admin(user=admin)
    assert result is admin
