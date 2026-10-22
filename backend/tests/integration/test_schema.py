"""The migrated schema matches the Alembic head and the ORM models."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.database import Base

BACKEND = Path(__file__).resolve().parents[2]


async def test_database_is_at_the_single_alembic_head(db: AsyncSession) -> None:
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    heads = script.get_heads()
    assert len(heads) == 1, heads
    current = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
    assert current == heads


async def test_every_model_column_exists_in_the_migrated_schema(db: AsyncSession) -> None:
    rows = await db.execute(
        text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public'"
        )
    )
    actual = {(table, column) for table, column in rows}
    expected = {
        (table.name, column.name)
        for table in Base.metadata.sorted_tables
        if table.schema in (None, "public")
        for column in table.columns
    }
    assert sorted(expected - actual) == []
