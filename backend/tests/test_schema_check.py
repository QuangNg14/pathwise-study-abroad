"""Startup schema drift check (DB-free)."""

import logging
from unittest.mock import AsyncMock, patch

from app import schema_check


def test_single_code_head() -> None:
    assert len(schema_check.code_heads()) == 1


async def test_drift_logs_error(caplog) -> None:
    status = {"db_revision": "034", "code_head": "035", "db_schema_ok": False}
    with patch.object(schema_check, "schema_status", AsyncMock(return_value=status)):
        with caplog.at_level(logging.INFO, logger="app.schema_check"):
            await schema_check.log_schema_drift()
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "034" in errors[0].getMessage() and "035" in errors[0].getMessage()


async def test_unreachable_database_does_not_raise(caplog) -> None:
    with patch.object(schema_check, "schema_status", AsyncMock(side_effect=OSError("down"))):
        with caplog.at_level(logging.INFO, logger="app.schema_check"):
            await schema_check.log_schema_drift()
    assert any("Could not read" in r.getMessage() for r in caplog.records)
