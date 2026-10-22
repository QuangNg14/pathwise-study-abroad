"""Integration tests against a real Postgres migrated to the Alembic head.

They run only when INTEGRATION_DATABASE_URL (an asyncpg URL) points at a local, disposable
database; scripts/verify starts one and sets it. Each test runs inside one outer transaction
that is rolled back, so the app's commits become savepoints and nothing persists.
"""

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.database import get_db
from app.main import app

URL = os.environ.get("INTEGRATION_DATABASE_URL", "")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}
HERE = Path(__file__).resolve().parent


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip = pytest.mark.skip(reason="INTEGRATION_DATABASE_URL is not set (see docs/TESTING.md)")
    for item in items:
        if HERE in Path(item.path).resolve().parents:
            item.add_marker(pytest.mark.integration)
            if not URL:
                item.add_marker(skip)


@pytest_asyncio.fixture
async def db() -> AsyncIterator[AsyncSession]:
    host = make_url(URL).host or ""
    if host not in LOCAL_HOSTS:
        pytest.fail(f"INTEGRATION_DATABASE_URL must point at a local database, not {host!r}")
    engine = create_async_engine(URL, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            outer = await conn.begin()
            session = AsyncSession(
                bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            )
            try:
                yield session
            finally:
                await session.close()
                await outer.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
def api_db(db: AsyncSession) -> Iterator[AsyncSession]:
    """Route the app's get_db to the test transaction."""
    app.dependency_overrides[get_db] = lambda: db
    yield db
    app.dependency_overrides.pop(get_db, None)
