"""Optional Langfuse tracing for Anthropic-SDK calls.

Enabled only when both LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set; otherwise
``trace_client`` returns the client untouched. Each messages.create / messages.stream call is
sent as one trace plus one generation through the Langfuse ingestion API, from a background
task so a slow or failing Langfuse never delays or breaks the AI call.

What is sent: route template, hashed user id, model, token usage, estimated cost, latency and
errors. Prompt and completion text are sent only when LANGFUSE_CAPTURE_CONTENT is true (they can
hold resume text); otherwise only their character counts are.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import get_settings
from app.models.platform_usage import estimate_anthropic_cost

logger = logging.getLogger(__name__)

_user: ContextVar[str | None] = ContextVar("llm_trace_user", default=None)
_scope: ContextVar[dict[str, Any] | None] = ContextVar("llm_trace_scope", default=None)
_pending: set[asyncio.Task[None]] = set()
_ID_SEGMENT = re.compile(r"/(?:[0-9a-f]{8}-[0-9a-f-]{27}|\d+)(?=/|$)", re.I)


def enabled() -> bool:
    s = get_settings()
    return bool(s.langfuse_public_key and s.langfuse_secret_key)


def hash_user_id(user_id: object) -> str:
    return hashlib.sha256(f"langfuse:{user_id}".encode()).hexdigest()[:16]


def set_user(user_id: object) -> None:
    """Attribute later LLM calls in this request to ``user_id`` (hashed before sending)."""
    _user.set(hash_user_id(user_id))


class TraceContextMiddleware:
    """Exposes the request scope so traces can name the matched route template."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = _scope.set(scope)
        try:
            await self.app(scope, receive, send)
        finally:
            _scope.reset(token)


def current_route() -> str | None:
    scope = _scope.get()
    if scope is None:
        return None
    template = getattr(scope.get("route"), "path", None)
    if template:
        return f"{scope.get('method', '')} {template}".strip()
    return _ID_SEGMENT.sub("/:id", str(scope.get("path", ""))) or None


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _input_chars(kwargs: dict[str, Any]) -> int:
    total = len(str(kwargs.get("system") or ""))
    for message in kwargs.get("messages") or []:
        content = message.get("content") if isinstance(message, dict) else message
        total += len(str(content or ""))
    return total


def _output_text(message: Any) -> str:
    return "".join(getattr(block, "text", "") or "" for block in getattr(message, "content", []))


def record_generation(
    kwargs: dict[str, Any],
    message: Any,
    started: float,
    start_time: str,
    error: BaseException | None = None,
    kind: str = "create",
) -> None:
    """Queue one trace + generation for a finished (or failed) provider call."""
    if not enabled():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    settings = get_settings()
    usage = getattr(message, "usage", None)
    tokens_in = int(getattr(usage, "input_tokens", 0) or 0)
    tokens_out = int(getattr(usage, "output_tokens", 0) or 0)
    output = _output_text(message) if message is not None else ""
    route = current_route()
    name = route or "anthropic"
    trace_id = str(uuid.uuid4())
    metadata = {
        "route": route,
        "call": kind,
        "latency_ms": round((time.monotonic() - started) * 1000),
        "input_chars": _input_chars(kwargs),
        "output_chars": len(output),
        "stop_reason": getattr(message, "stop_reason", None),
    }
    generation: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "traceId": trace_id,
        "name": name,
        "startTime": start_time,
        "endTime": _now(),
        "model": getattr(message, "model", None) or kwargs.get("model"),
        "modelParameters": {"max_tokens": kwargs.get("max_tokens")},
        "usageDetails": {"input": tokens_in, "output": tokens_out},
        "costDetails": {"total": estimate_anthropic_cost(tokens_in, tokens_out)},
        "metadata": metadata,
    }
    if settings.langfuse_capture_content:
        generation["input"] = {"system": kwargs.get("system"), "messages": kwargs.get("messages")}
        generation["output"] = output
    if error is not None:
        generation["level"] = "ERROR"
        generation["statusMessage"] = type(error).__name__
    trace = {
        "id": trace_id,
        "name": name,
        "userId": _user.get(),
        "timestamp": start_time,
        "tags": [settings.environment],
        "metadata": {"environment": settings.environment},
    }
    batch = [
        {"id": str(uuid.uuid4()), "timestamp": start_time, "type": "trace-create", "body": trace},
        {
            "id": str(uuid.uuid4()),
            "timestamp": start_time,
            "type": "generation-create",
            "body": generation,
        },
    ]
    task = loop.create_task(_send(batch))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def _send(batch: list[dict[str, Any]]) -> None:
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(
                f"{s.langfuse_host.rstrip('/')}/api/public/ingestion",
                json={"batch": batch},
                auth=(s.langfuse_public_key, s.langfuse_secret_key),
            )
        if resp.status_code >= 300:
            logger.warning("Langfuse ingestion returned HTTP %s", resp.status_code)
        elif resp.status_code == 207 and resp.json().get("errors"):
            logger.warning("Langfuse rejected %d events", len(resp.json()["errors"]))
    except Exception as exc:
        logger.warning("Langfuse ingestion failed: %s", type(exc).__name__)


async def flush(timeout: float = 5.0) -> None:
    """Wait briefly for queued traces, e.g. on shutdown."""
    if _pending:
        await asyncio.wait(set(_pending), timeout=timeout)


class _TracedStream:
    def __init__(self, manager: Any, kwargs: dict[str, Any]) -> None:
        self._manager = manager
        self._kwargs = kwargs
        self._stream: Any = None

    async def __aenter__(self) -> Any:
        self._started, self._start_time = time.monotonic(), _now()
        self._stream = await self._manager.__aenter__()
        return self._stream

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        try:
            snapshot = self._stream.current_message_snapshot if self._stream else None
        except Exception:
            snapshot = None
        record_generation(self._kwargs, snapshot, self._started, self._start_time, exc, "stream")
        return await self._manager.__aexit__(exc_type, exc, tb)


class _TracedMessages:
    def __init__(self, messages: Any) -> None:
        self._messages = messages

    async def create(self, **kwargs: Any) -> Any:
        if kwargs.get("stream"):
            return await self._messages.create(**kwargs)
        started, start_time = time.monotonic(), _now()
        try:
            message = await self._messages.create(**kwargs)
        except Exception as exc:
            record_generation(kwargs, None, started, start_time, exc)
            raise
        record_generation(kwargs, message, started, start_time)
        return message

    def stream(self, **kwargs: Any) -> _TracedStream:
        return _TracedStream(self._messages.stream(**kwargs), kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._messages, name)


class TracedAnthropic:
    """Drop-in proxy for AsyncAnthropic whose ``messages`` calls are traced."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self.messages = _TracedMessages(client.messages)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)
