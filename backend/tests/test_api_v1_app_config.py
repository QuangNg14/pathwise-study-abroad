"""/v1 prefix alias and GET /app-config. DB-free."""

import pytest

from app.api import app_config
from app.main import app
from app.middleware.api_version import ApiVersionPrefixMiddleware
from app.rate_limit import limiter


@pytest.fixture(autouse=True)
def _fresh_state():
    limiter.reset()
    yield
    limiter.reset()
    app.dependency_overrides.clear()


async def test_health_served_at_root_and_v1(client) -> None:
    root = await client.get("/health")
    v1 = await client.get("/v1/health")
    assert root.status_code == v1.status_code == 200
    assert root.json() == v1.json()


async def test_v1_requires_same_auth_as_root(client) -> None:
    assert (await client.get("/billing/balance")).status_code == 401
    assert (await client.get("/v1/billing/balance")).status_code == 401


async def test_prefix_must_be_a_full_segment(client) -> None:
    assert (await client.get("/v1health")).status_code == 404
    assert (await client.get("/v2/health")).status_code == 404


async def test_middleware_rewrites_path_and_raw_path() -> None:
    seen: dict = {}

    async def inner(scope, receive, send):
        seen.update(scope)

    mw = ApiVersionPrefixMiddleware(inner)
    await mw({"type": "http", "path": "/v1/jobs", "raw_path": b"/v1/jobs"}, None, None)
    assert seen["path"] == "/jobs"
    assert seen["raw_path"] == b"/jobs"
    await mw({"type": "http", "path": "/v1", "raw_path": b"/v1"}, None, None)
    assert seen["path"] == "/"
    await mw({"type": "lifespan"}, None, None)
    assert seen["type"] == "lifespan"


async def test_app_config_shape_and_cache(client) -> None:
    resp = await client.get("/v1/app-config")
    assert resp.status_code == 200, resp.text
    assert resp.headers["cache-control"] == "public, max-age=300"
    body = resp.json()
    assert body["api_version"] == "v1"
    assert body["min_app_version"]
    assert set(body["payments"]) == {"vn", "us", "other"}
    assert body["store_billing"] == {
        "in_app_purchases_enabled": False,
        "external_checkout_links_allowed": False,
    }
    assert body["links"]["privacy"].endswith("/privacy")
    assert body["links"]["terms"].endswith("/terms")
    assert (await client.get("/app-config")).json() == body


async def test_app_config_reflects_beta_mode(monkeypatch) -> None:
    monkeypatch.setattr(app_config.settings, "beta_mode", True)
    config = app_config.build_app_config()
    assert config.beta_mode is True
    assert all(not p.checkout_enabled for p in config.payments.values())
    monkeypatch.setattr(app_config.settings, "beta_mode", False)
    monkeypatch.setattr(app_config.settings, "payments_provider", "stripe")
    config = app_config.build_app_config()
    assert all(p.checkout_enabled for p in config.payments.values())


async def test_app_config_without_gateway_disables_checkout(monkeypatch) -> None:
    monkeypatch.setattr(app_config.settings, "beta_mode", False)
    monkeypatch.setattr(app_config.settings, "payments_provider", "sepay")
    monkeypatch.setattr(app_config.settings, "payos_enabled", False)
    monkeypatch.setattr(app_config.settings, "sepay_enabled", False)
    config = app_config.build_app_config()
    assert {(p.gateway, p.checkout_enabled) for p in config.payments.values()} == {("none", False)}
