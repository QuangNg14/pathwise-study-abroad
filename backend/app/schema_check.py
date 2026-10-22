"""Compare the database's Alembic revision with the migrations shipped in this image.

Migrations are applied by the deploy pipeline (.github/workflows/migrate.yml), not at startup.
This check only reports drift so a deploy that skipped or failed a migration is visible.
"""

import asyncio
import logging
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

logger = logging.getLogger(__name__)

_BACKEND_DIR = Path(__file__).resolve().parent.parent


def code_heads() -> set[str]:
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return set(ScriptDirectory.from_config(cfg).get_heads())


async def schema_status() -> dict:
    from app import database

    database._get_engine()
    assert database._AsyncSessionLocal is not None
    async with database._AsyncSessionLocal() as db:
        result = await db.execute(text("SELECT version_num FROM alembic_version"))
        db_revs = {row[0] for row in result}
    heads = await asyncio.to_thread(code_heads)
    return {
        "db_revision": ",".join(sorted(db_revs)) or "none",
        "code_head": ",".join(sorted(heads)),
        "db_schema_ok": db_revs == heads,
    }


async def log_schema_drift() -> None:
    """Log an ERROR (forwarded to Sentry when configured) if the schema is not at head."""
    try:
        status = await schema_status()
    except Exception:
        logger.exception("Could not read the database schema revision")
        return
    if status["db_schema_ok"]:
        logger.info("Database schema at Alembic head %s", status["code_head"])
    else:
        logger.error(
            "Database schema revision %s does not match code head %s; "
            "run the 'Migrate database' workflow",
            status["db_revision"],
            status["code_head"],
        )
