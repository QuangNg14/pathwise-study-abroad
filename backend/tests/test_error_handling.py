"""Unhandled errors: generic 500 body, request id, and CORS headers on the error response."""

from app.config import get_settings
from app.database import get_db
from app.main import app

from .conftest import make_user

_SECRET = 'relation "users" does not exist: SELECT password FROM users'


def _boom():
    raise RuntimeError(_SECRET)


async def test_unhandled_error_is_generic_and_keeps_cors(client, override_user) -> None:
    override_user(make_user())
    app.dependency_overrides[get_db] = _boom
    origin = get_settings().allowed_origins[0]

    resp = await client.get("/profile", headers={"Origin": origin})

    assert resp.status_code == 500
    body = resp.json()
    assert body["detail"] == "Internal server error"
    assert body["request_id"] and resp.headers["x-request-id"] == body["request_id"]
    assert "users" not in resp.text and "SELECT" not in resp.text
    assert resp.headers["access-control-allow-origin"] == origin


async def test_unhandled_error_does_not_allow_unknown_origin(client, override_user) -> None:
    override_user(make_user())
    app.dependency_overrides[get_db] = _boom

    resp = await client.get("/profile", headers={"Origin": "https://evil.example"})

    assert resp.status_code == 500
    assert "access-control-allow-origin" not in resp.headers
