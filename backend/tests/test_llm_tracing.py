"""Langfuse tracing: off without keys, one trace + generation per call, no content by default."""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import llm_client, llm_tracing


@pytest.fixture
def sent(monkeypatch) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []

    async def fake_send(batch: list[dict[str, Any]]) -> None:
        batches.append(batch)

    monkeypatch.setattr(llm_tracing, "_send", fake_send)
    return batches


@pytest.fixture
def keys(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "langfuse_public_key", "pk-lf-test")
    monkeypatch.setattr(settings, "langfuse_secret_key", "sk-lf-test")
    monkeypatch.setattr(settings, "langfuse_capture_content", False)


def _message(text: str = "answer") -> SimpleNamespace:
    return SimpleNamespace(
        model="deepseek-chat",
        content=[SimpleNamespace(text=text)],
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
        stop_reason="end_turn",
    )


class FakeMessages:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.result, self.error = result, error

    async def create(self, **kwargs: Any) -> Any:
        if self.error:
            raise self.error
        return self.result

    def stream(self, **kwargs: Any) -> "FakeStreamManager":
        return FakeStreamManager(self.result)


class FakeStreamManager:
    def __init__(self, snapshot: Any) -> None:
        self.stream = SimpleNamespace(current_message_snapshot=snapshot)
        self.exited = False

    async def __aenter__(self) -> Any:
        return self.stream

    async def __aexit__(self, *exc: Any) -> None:
        self.exited = True


def test_disabled_without_keys_returns_untraced_client(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "langfuse_public_key", "")
    client = llm_client.anthropic_client()
    assert not isinstance(client, llm_tracing.TracedAnthropic)
    assert client.base_url


def test_enabled_wraps_client(keys) -> None:
    client = llm_client.anthropic_client()
    assert isinstance(client, llm_tracing.TracedAnthropic)
    assert client.base_url == llm_client.anthropic_client().base_url


async def test_create_sends_usage_without_content(keys, sent) -> None:
    llm_tracing.set_user("user-1")
    traced = llm_tracing.TracedAnthropic(SimpleNamespace(messages=FakeMessages(_message())))
    kwargs = {"model": "m", "max_tokens": 10, "messages": [{"role": "user", "content": "resume"}]}

    result = await traced.messages.create(**kwargs)
    await asyncio.sleep(0)

    assert result.model == "deepseek-chat"
    (batch,) = sent
    trace, generation = batch[0]["body"], batch[1]["body"]
    assert [e["type"] for e in batch] == ["trace-create", "generation-create"]
    assert generation["traceId"] == trace["id"]
    assert trace["userId"] == llm_tracing.hash_user_id("user-1") != "user-1"
    assert generation["usageDetails"] == {"input": 120, "output": 30}
    assert generation["costDetails"]["total"] > 0
    assert generation["model"] == "deepseek-chat"
    assert "input" not in generation and "output" not in generation
    assert generation["metadata"]["input_chars"] == len("resume")
    assert generation["metadata"]["output_chars"] == len("answer")


async def test_capture_content_opt_in(keys, sent, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "langfuse_capture_content", True)
    traced = llm_tracing.TracedAnthropic(SimpleNamespace(messages=FakeMessages(_message("hi"))))
    await traced.messages.create(model="m", messages=[{"role": "user", "content": "q"}])
    await asyncio.sleep(0)
    generation = sent[0][1]["body"]
    assert generation["output"] == "hi"
    assert generation["input"]["messages"][0]["content"] == "q"


async def test_errors_are_traced_and_reraised(keys, sent) -> None:
    traced = llm_tracing.TracedAnthropic(
        SimpleNamespace(messages=FakeMessages(error=RuntimeError("boom")))
    )
    with pytest.raises(RuntimeError):
        await traced.messages.create(model="m", messages=[])
    await asyncio.sleep(0)
    generation = sent[0][1]["body"]
    assert generation["level"] == "ERROR" and generation["statusMessage"] == "RuntimeError"
    assert generation["model"] == "m"


async def test_stream_traces_snapshot_on_exit(keys, sent) -> None:
    messages = FakeMessages(_message("streamed"))
    traced = llm_tracing.TracedAnthropic(SimpleNamespace(messages=messages))
    manager = traced.messages.stream(model="m", messages=[])
    async with manager as stream:
        assert stream.current_message_snapshot.content[0].text == "streamed"
    await asyncio.sleep(0)
    assert manager._manager.exited
    generation = sent[0][1]["body"]
    assert generation["metadata"]["call"] == "stream"
    assert generation["usageDetails"] == {"input": 120, "output": 30}


async def test_disabled_records_nothing(sent, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "langfuse_public_key", "")
    traced = llm_tracing.TracedAnthropic(SimpleNamespace(messages=FakeMessages(_message())))
    await traced.messages.create(model="m", messages=[])
    await asyncio.sleep(0)
    assert sent == []


async def test_send_failure_is_swallowed(keys, monkeypatch) -> None:
    class Boom:
        async def __aenter__(self):
            raise OSError("down")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(llm_tracing.httpx, "AsyncClient", lambda **_: Boom())
    await llm_tracing._send([])


def test_middleware_exposes_route_template() -> None:
    app = FastAPI()
    app.add_middleware(llm_tracing.TraceContextMiddleware)

    @app.get("/resumes/{resume_id}/score")
    async def score(resume_id: str) -> dict[str, str | None]:
        return {"route": llm_tracing.current_route()}

    route = TestClient(app).get("/resumes/abc/score").json()["route"]
    assert route == "GET /resumes/{resume_id}/score"


def test_route_falls_back_to_normalized_path() -> None:
    token = llm_tracing._scope.set(
        {"path": "/x/123/y/0f8fad5b-d9cb-469f-a165-70867728950e", "method": "POST"}
    )
    try:
        assert llm_tracing.current_route() == "/x/:id/y/:id"
    finally:
        llm_tracing._scope.reset(token)
