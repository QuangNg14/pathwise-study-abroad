"""The one place Anthropic-SDK clients are built.

The provider behind the Anthropic-compatible API is a disclosed data recipient, so the
base URL is always passed explicitly from settings rather than left to the SDK's
ANTHROPIC_BASE_URL environment fallback.
"""

import os
from typing import Any, cast

import anthropic

from app.config import get_settings
from app.services import llm_tracing


def anthropic_api_key() -> str:
    """Configured key: ANTHROPIC_AUTH_TOKEN or ANTHROPIC_API_KEY (settings, then raw env)."""
    return (
        get_settings().anthropic_api_key
        or os.environ.get("ANTHROPIC_API_KEY")
        or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        or ""
    )


class _ThinkingOffMessages:
    """Defaults ``thinking`` to disabled. DeepSeek enables it unless told otherwise, and its
    thinking tokens count against ``max_tokens`` while callers read only the text, so long
    JSON replies (ATS scores, interview grades) came back truncated."""

    def __init__(self, messages: Any) -> None:
        self._messages = messages

    def create(self, **kwargs: Any) -> Any:
        kwargs.setdefault("thinking", {"type": "disabled"})
        return self._messages.create(**kwargs)

    def stream(self, **kwargs: Any) -> Any:
        kwargs.setdefault("thinking", {"type": "disabled"})
        return self._messages.stream(**kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._messages, name)


class _ThinkingOffClient:
    def __init__(self, client: Any) -> None:
        self._client = client
        self.messages = _ThinkingOffMessages(client.messages)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def anthropic_client() -> anthropic.AsyncAnthropic:
    client: Any = _ThinkingOffClient(
        anthropic.AsyncAnthropic(
            api_key=anthropic_api_key(), base_url=get_settings().anthropic_base_url
        )
    )
    if llm_tracing.enabled():
        client = llm_tracing.TracedAnthropic(client)
    return cast(anthropic.AsyncAnthropic, client)
