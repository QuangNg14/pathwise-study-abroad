"""Shared test fixtures for integration + security tests.

These tests are deliberately DB-free: models use pgvector, so a SQLite test DB is not
viable, and we must never write to the production Supabase instance from a test run.
We therefore exercise the auth/tenant-isolation surface via FastAPI dependency
overrides and the HTTPBearer rejection path, which both run before any DB access.
"""

import os
import uuid

# Before app.main is imported: keeps anti-scraping protection (inactive in test) out of the
# way of other tests; tests that exercise it enable it explicitly.
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.main import app  # noqa: E402
from app.models.user import User, UserTier  # noqa: E402


def make_user(
    *,
    tier: UserTier = UserTier.free,
    is_admin: bool = False,
    email: str = "user@test.local",
) -> User:
    """Build an in-memory User for gate logic (no DB session required)."""
    return User(
        id=uuid.uuid4(),
        clerk_id=f"test_{uuid.uuid4().hex[:8]}",
        email=email,
        tier=tier,
        is_admin=is_admin,
        credits_remaining=10,
    )


@pytest_asyncio.fixture
async def client() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture(autouse=True)
def _fresh_query_cache():
    """Each test sees its own fake rows, never another test's cached counts."""
    from app.services import query_cache

    query_cache.clear()
    yield
    query_cache.clear()


@pytest.fixture(autouse=True)
def _signup_consents_granted(monkeypatch):
    """Most tests are about other gates; the signup consent gate is exercised in
    test_signup_consent_gate.py, which restores the real check."""

    async def _none_missing(db, user_id):
        return []

    monkeypatch.setattr("app.services.consents.missing_signup_consents", _none_missing)


@pytest.fixture(autouse=True)
def _study_abroad_collection_allowed():
    """Most tests are about other gates; the /apply and /research age gate is exercised in
    test_study_abroad_collection_gate.py, which removes this override."""
    from app.services.guardian import collection_gate

    app.dependency_overrides[collection_gate] = lambda: None
    yield
    app.dependency_overrides.pop(collection_gate, None)


@pytest.fixture
def override_user():
    """Override get_current_user with a fabricated user; cleans up afterward."""
    from app.auth.clerk import get_current_user

    def _apply(user: User) -> None:
        app.dependency_overrides[get_current_user] = lambda: user

    yield _apply
    app.dependency_overrides.clear()
