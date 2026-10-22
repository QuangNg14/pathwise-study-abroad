import pytest

from app.config import Settings

REQUIRED = {
    "DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/db",
    "DATABASE_URL_DIRECT": "postgresql://u:p@localhost:5432/db",
    "CLERK_PUBLISHABLE_KEY": "pk_test_x",
    "CLERK_SECRET_KEY": "sk_test_x",
    "CLERK_JWKS_URL": "https://example.clerk.accounts.dev/.well-known/jwks.json",
    "ANTHROPIC_API_KEY": "x",
    "OPENAI_API_KEY": "x",
}


def _settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for key, value in {**REQUIRED, **env}.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_missing_environment_defaults_to_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    settings = _settings(monkeypatch)
    assert settings.environment == "production"
    assert settings.is_development is False


def test_development_must_be_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(monkeypatch, ENVIRONMENT="development")
    assert settings.is_development is True
