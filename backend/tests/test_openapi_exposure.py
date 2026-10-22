"""The OpenAPI schema is served only in development; offline generation still works."""

from app.main import app


async def test_openapi_schema_not_served_outside_development(client) -> None:
    assert (await client.get("/openapi.json")).status_code == 404
    assert (await client.get("/docs")).status_code == 404


def test_openapi_schema_still_generates_offline() -> None:
    schema = app.openapi()
    assert "/health" in schema["paths"]
