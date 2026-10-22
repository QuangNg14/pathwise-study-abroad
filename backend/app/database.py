from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


_engine = None
_AsyncSessionLocal = None


def _get_engine():
    """Lazy-init the async engine so Alembic imports don't require a valid DATABASE_URL."""
    global _engine, _AsyncSessionLocal
    if _engine is not None and _AsyncSessionLocal is not None:
        return _engine

    from app.config import get_settings
    from app.database_ssl import ssl_connect_args

    settings = get_settings()

    connect_args: dict = ssl_connect_args(
        settings.database_url, settings.database_ssl, settings.database_ssl_root_cert
    )

    # Supabase hands out connections through PgBouncer in transaction mode, and
    # transaction mode does not keep a client pinned to one server connection.
    # asyncpg prepares its statements on the server, so a cached prepared
    # statement can be replayed on a backend that never saw the PREPARE, which
    # Postgres reports as "prepared statement __asyncpg_stmt_1__ already exists".
    # It is intermittent by nature: it needs two connections to interleave, so
    # it was invisible while one script ran alone and appeared the moment the
    # API served requests concurrently. Both layers are disabled because both
    # name statements: asyncpg's own cache via connect_args, and the SQLAlchemy
    # dialect's above it via prepared_statement_cache_size.
    connect_args["statement_cache_size"] = 0
    connect_args["prepared_statement_cache_size"] = 0

    _engine = create_async_engine(
        settings.database_url,
        echo=settings.is_development,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    _AsyncSessionLocal = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    return _engine


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    _get_engine()
    assert _AsyncSessionLocal is not None, "Engine not initialized"
    async with _AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
