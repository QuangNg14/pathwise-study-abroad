"""The LLM provider is pinned: every Anthropic-SDK client goes through one factory that
passes the configured base URL and key (B1.4)."""

import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from app.config import Settings, get_settings
from app.services import llm_client

APP_DIR = Path(__file__).resolve().parent.parent / "app"


def test_provider_defaults_name_deepseek() -> None:
    fields = Settings.model_fields
    assert fields["ai_provider"].default == "deepseek"
    assert fields["anthropic_base_url"].default == "https://api.deepseek.com/anthropic"


def test_factory_passes_base_url_and_key(monkeypatch) -> None:
    sdk = MagicMock()
    monkeypatch.setattr("anthropic.AsyncAnthropic", sdk)
    llm_client.anthropic_client()
    settings = get_settings()
    sdk.assert_called_once_with(
        api_key=llm_client.anthropic_api_key(), base_url=settings.anthropic_base_url
    )
    assert settings.anthropic_base_url


def test_api_key_falls_back_to_auth_token_env(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token-from-env")
    assert llm_client.anthropic_api_key() == "token-from-env"


async def test_factory_defaults_thinking_off_but_allows_override(monkeypatch) -> None:
    sdk = MagicMock()
    sdk.return_value.messages.create = AsyncMock()
    inner = sdk.return_value.messages
    monkeypatch.setattr("anthropic.AsyncAnthropic", sdk)
    monkeypatch.setattr(llm_client.llm_tracing, "enabled", lambda: False)
    client = llm_client.anthropic_client()
    enabled = {"type": "enabled", "budget_tokens": 1024}

    await client.messages.create(model="m", max_tokens=10, messages=[])
    await client.messages.create(model="m", max_tokens=10, messages=[], thinking=enabled)
    client.messages.stream(model="m", max_tokens=10, messages=[])

    first, second = inner.create.await_args_list
    assert first.kwargs["thinking"] == {"type": "disabled"}
    assert second.kwargs["thinking"] == enabled
    assert inner.stream.call_args.kwargs["thinking"] == {"type": "disabled"}


def test_no_client_is_built_outside_the_factory() -> None:
    pattern = re.compile(r"\b(Async)?Anthropic\(")
    offenders = [
        f"{path.relative_to(APP_DIR)}:{lineno}"
        for path in APP_DIR.rglob("*.py")
        if path.name != "llm_client.py"
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, f"build Anthropic clients via llm_client.anthropic_client(): {offenders}"


def test_every_ai_module_uses_the_factory() -> None:
    users = {
        path.relative_to(APP_DIR).as_posix()
        for path in APP_DIR.rglob("*.py")
        if "anthropic_client()" in path.read_text(encoding="utf-8")
    }
    assert {
        "services/ai_service.py",
        "services/interview_service.py",
        "services/profile_service.py",
    } <= users
