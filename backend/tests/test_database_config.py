"""Database TLS connect args and pool sizing."""

import logging
import ssl

import certifi
import pytest

from app import config, database, database_ssl

ASYNCPG_URL = "postgresql+asyncpg://u:p@db.example.com:6543/postgres"
LIBPQ_URL = "postgresql://u:p@db.example.com:5432/postgres"
CA_FILE = certifi.where()


@pytest.fixture(autouse=True)
def _reset_warning(monkeypatch):
    monkeypatch.setattr(database_ssl, "_warned_unverified", False)


def test_asyncpg_root_cert_builds_verify_full_context() -> None:
    args = database_ssl.ssl_connect_args(ASYNCPG_URL, True, CA_FILE)
    assert set(args) == {"ssl"}
    ctx = args["ssl"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.check_hostname is True
    assert ctx.verify_mode == ssl.CERT_REQUIRED


def test_asyncpg_without_root_cert_is_unverified_and_warns_once(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger=database_ssl.__name__):
        first = database_ssl.ssl_connect_args(ASYNCPG_URL, True, "")
        database_ssl.ssl_connect_args(ASYNCPG_URL, True, "")
    assert first["ssl"].verify_mode == ssl.CERT_NONE
    assert sum("not verified" in r.getMessage() for r in caplog.records) == 1


@pytest.mark.parametrize("root_cert", ["", CA_FILE])
def test_asyncpg_args_never_include_libpq_keys(root_cert) -> None:
    args = database_ssl.ssl_connect_args(ASYNCPG_URL, True, root_cert)
    assert "sslmode" not in args
    assert "sslrootcert" not in args


def test_libpq_root_cert_uses_verify_full() -> None:
    args = database_ssl.ssl_connect_args(LIBPQ_URL, True, CA_FILE)
    assert args == {"sslmode": "verify-full", "sslrootcert": CA_FILE}


def test_libpq_without_root_cert_keeps_require() -> None:
    args = database_ssl.ssl_connect_args(LIBPQ_URL, True, "")
    assert args == {"sslmode": "require"}


@pytest.mark.parametrize("url", [ASYNCPG_URL, LIBPQ_URL])
def test_ssl_disabled_returns_no_args(url) -> None:
    assert database_ssl.ssl_connect_args(url, False, CA_FILE) == {}


def test_engine_uses_pool_and_ssl_settings(monkeypatch) -> None:
    captured: dict = {}

    def fake_create_async_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return object()

    settings = config.get_settings().model_copy(
        update={
            "database_url": ASYNCPG_URL,
            "database_ssl": True,
            "database_ssl_root_cert": CA_FILE,
            "database_pool_size": 3,
            "database_max_overflow": 2,
        }
    )
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setattr(database, "create_async_engine", fake_create_async_engine)
    monkeypatch.setattr(database, "async_sessionmaker", lambda *a, **k: object())
    monkeypatch.setattr(database, "_engine", None)
    monkeypatch.setattr(database, "_AsyncSessionLocal", None)

    database._get_engine()

    assert captured["pool_size"] == 3
    assert captured["max_overflow"] == 2
    assert captured["connect_args"]["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert captured["connect_args"]["statement_cache_size"] == 0


def test_pool_defaults() -> None:
    fields = config.Settings.model_fields
    assert fields["database_pool_size"].default == 3
    assert fields["database_max_overflow"].default == 2


def test_default_workers_stay_within_20_connections_per_replica() -> None:
    from pathlib import Path

    dockerfile = (Path(__file__).parents[1] / "Dockerfile").read_text(encoding="utf-8")
    workers = int(dockerfile.split("${WORKERS:-", 1)[1].split("}", 1)[0])
    fields = config.Settings.model_fields
    per_worker = fields["database_pool_size"].default + fields["database_max_overflow"].default
    assert workers * per_worker <= 20
