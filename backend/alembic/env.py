"""
Alembic migration environment. psycopg2 (sync) by default; an asyncpg URL runs async.

Uses DATABASE_URL_DIRECT (Session pooler, port 5432) so DDL runs in a persistent
session. The FastAPI app uses asyncpg against the Transaction pooler (port 6543).
"""

import asyncio
import logging
from logging.config import fileConfig

from sqlalchemy import Connection, engine_from_config, pool
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import all models so Base.metadata is fully populated before autogenerate
import app.models  # noqa: F401
from alembic import context
from app.config import get_settings
from app.database import Base
from app.database_ssl import ssl_connect_args

config = context.config
settings = get_settings()

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

logger = logging.getLogger("alembic.env")
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Generate SQL script without a live DB connection."""
    context.configure(
        url=settings.database_url_direct,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations(configuration: dict, connect_args: dict) -> None:
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations against the live DB."""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = settings.database_url_direct

    connect_args = ssl_connect_args(
        settings.database_url_direct, settings.database_ssl, settings.database_ssl_root_cert
    )

    # asyncpg cannot run under a sync engine, so an asyncpg URL takes the async path.
    if make_url(settings.database_url_direct).get_driver_name() == "asyncpg":
        asyncio.run(run_async_migrations(configuration, connect_args))
        return

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )

    with connectable.connect() as connection:
        do_run_migrations(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
