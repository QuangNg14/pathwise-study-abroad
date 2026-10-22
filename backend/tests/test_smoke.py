"""Smoke tests — verifies the app module is importable and core config loads."""


def test_config_loads() -> None:
    from app.config import get_settings

    settings = get_settings()
    assert settings.environment is not None


def test_database_module_importable() -> None:
    from app import database  # noqa: F401
