"""Tests for Ticket 02: FM models, token counting, basic chat, concurrency, and MCP tools."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence

import httpx
import pytest
from fastapi import FastAPI
from fastmcp import Client, FastMCP

from apple_fm_gateway.backends import (
    AppleFMBackend,
    FMAvailability,
    FMBackend,
    FMChatMessage,
    FMChatResult,
    FMContextLengthExceededError,
    FMGuardrailViolationError,
    FMModelInfo,
    FMTokenUsage,
    FMUnavailableError,
)
from apple_fm_gateway.mcp_tools.fm import register_fm_tools
from apple_fm_gateway.routers.fm import router as fm_router
from apple_fm_gateway.services.fm import ChatMessage, FMService


class FakeChatFMBackend:
    """In-memory fake ``FMBackend`` for deterministic Ticket 02 tests."""

    def __init__(
        self,
        *,
        model_id: str = "apple-on-device",
        variant: str = "system",
        context_size: int = 4096,
        reply_text: str = "Hello from Apple FM!",
        error_to_raise: Exception | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self.model_id = model_id
        self.variant = variant
        self.context_size = context_size
        self.reply_text = reply_text
        self.error_to_raise = error_to_raise
        self.delay_seconds = delay_seconds

        self.active_calls = 0
        self.max_observed_concurrency = 0
        self.recorded_calls: list[dict[str, object]] = []

    async def check_availability(self) -> FMAvailability:
        return FMAvailability(available=True, sdk_installed=True, reason=None)

    async def get_model_info(self) -> FMModelInfo:
        if isinstance(self.error_to_raise, FMUnavailableError):
            raise self.error_to_raise
        return FMModelInfo(
            model_id=self.model_id,
            variant=self.variant,
            context_size=self.context_size,
        )

    async def count_tokens(self, text: str) -> int:
        if isinstance(self.error_to_raise, FMUnavailableError):
            raise self.error_to_raise
        return len(text.split())

    async def generate_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, object] | None = None,
        tools: Sequence[object] | None = None,
        tool_choice: str | dict[str, object] | None = None,
    ) -> FMChatResult:
        self.active_calls += 1
        self.max_observed_concurrency = max(
            self.max_observed_concurrency, self.active_calls
        )
        try:
            if self.delay_seconds > 0:
                await asyncio.sleep(self.delay_seconds)
            if self.error_to_raise is not None:
                raise self.error_to_raise

            self.recorded_calls.append(
                {
                    "messages": list(messages),
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
            )
            prompt_tokens = sum(len(m.content.split()) for m in messages)
            completion_tokens = len(self.reply_text.split())
            return FMChatResult(
                text=self.reply_text,
                model=self.model_id,
                usage=FMTokenUsage(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=prompt_tokens + completion_tokens,
                ),
            )
        finally:
            self.active_calls -= 1

    async def stream_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, object] | None = None,
        tools: Sequence[object] | None = None,
        tool_choice: str | dict[str, object] | None = None,
    ) -> AsyncIterator[str]:
        if self.error_to_raise is not None:
            raise self.error_to_raise
        yield self.reply_text


def _make_test_app(backend: FMBackend, *, max_concurrency: int = 1) -> FastAPI:
    app = FastAPI()
    app.state.fm_backend = backend
    app.state.fm_service = FMService(fm_backend=backend, max_concurrency=max_concurrency)
    app.include_router(fm_router)
    return app


def test_fake_chat_backend_satisfies_protocol() -> None:
    assert isinstance(FakeChatFMBackend(), FMBackend)


async def test_get_models_returns_openai_list_with_apple_metadata() -> None:
    backend = FakeChatFMBackend(
        model_id="apple-on-device",
        variant="general",
        context_size=4096,
    )
    app = _make_test_app(backend)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/v1/models")

    assert res.status_code == 200
    body = res.json()
    assert body["object"] == "list"
    assert len(body["data"]) == 1
    model = body["data"][0]
    assert model["id"] == "apple-on-device"
    assert model["object"] == "model"
    assert model["owned_by"] == "apple"
    assert model["variant"] == "general"
    assert model["context_size"] == 4096


async def test_count_tokens_returns_usage_and_remaining_space() -> None:
    backend = FakeChatFMBackend(context_size=100)
    app = _make_test_app(backend)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post("/v1/tokens/count", json={"text": "one two three four"})

    assert res.status_code == 200
    assert res.json() == {
        "token_count": 4,
        "context_size": 100,
        "remaining_tokens": 96,
    }


async def test_chat_completions_multi_turn_and_parameters() -> None:
    backend = FakeChatFMBackend(reply_text="Paris is the capital.")
    app = _make_test_app(backend)

    payload = {
        "model": "apple-on-device",
        "messages": [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello!"},
            {"role": "user", "content": "Capital of France?"},
        ],
        "temperature": 0.2,
        "max_tokens": 64,
        "stream": False,
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post("/v1/chat/completions", json=payload)

    assert res.status_code == 200
    body = res.json()
    assert body["object"] == "chat.completion"
    assert body["id"].startswith("chatcmpl-")
    assert body["model"] == "apple-on-device"
    assert len(body["choices"]) == 1
    assert body["choices"][0]["index"] == 0
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["choices"][0]["message"] == {
        "role": "assistant",
        "content": "Paris is the capital.",
    }
    assert body["usage"] == {
        "prompt_tokens": 7,
        "completion_tokens": 4,
        "total_tokens": 11,
    }

    assert len(backend.recorded_calls) == 1
    recorded = backend.recorded_calls[0]
    assert recorded["temperature"] == 0.2
    assert recorded["max_tokens"] == 64
    assert len(recorded["messages"]) == 4  # type: ignore[arg-type]


async def test_chat_completions_context_length_exceeded_returns_400() -> None:
    backend = FakeChatFMBackend(
        error_to_raise=FMContextLengthExceededError("Prompt exceeds 4096 tokens")
    )
    app = _make_test_app(backend)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "too long"}]},
        )

    assert res.status_code == 400
    err = res.json()["error"]
    assert err["code"] == "context_length_exceeded"
    assert err["type"] == "invalid_request_error"
    assert "4096" in err["message"]


async def test_chat_completions_guardrail_rejected_returns_400() -> None:
    backend = FakeChatFMBackend(
        error_to_raise=FMGuardrailViolationError("Unsafe content blocked")
    )
    app = _make_test_app(backend)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "blocked"}]},
        )

    assert res.status_code == 400
    err = res.json()["error"]
    assert err["code"] == "guardrail_rejected"
    assert err["type"] == "invalid_request_error"
    assert "Unsafe content" in err["message"]


async def test_chat_completions_unavailable_and_validation_errors() -> None:
    unavailable_app = _make_test_app(
        FakeChatFMBackend(error_to_raise=FMUnavailableError("SDK missing"))
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=unavailable_app),
        base_url="http://testserver",
    ) as client:
        res_unavail = await client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
    assert res_unavail.status_code == 503
    assert res_unavail.json()["error"]["code"] == "model_unavailable"

    ok_app = _make_test_app(FakeChatFMBackend())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=ok_app),
        base_url="http://testserver",
    ) as client:
        res_empty = await client.post(
            "/v1/chat/completions",
            json={"messages": []},
        )
    assert res_empty.status_code == 400
    assert res_empty.json()["error"]["code"] == "invalid_request_error"


async def test_fm_service_semaphore_queues_concurrent_inference() -> None:
    backend = FakeChatFMBackend(delay_seconds=0.03)
    service = FMService(fm_backend=backend, max_concurrency=1)

    results = await asyncio.gather(
        service.chat([ChatMessage(role="user", content="first")]),
        service.chat([ChatMessage(role="user", content="second")]),
        service.chat([ChatMessage(role="user", content="third")]),
    )

    assert len(results) == 3
    assert backend.max_observed_concurrency == 1
    assert len(backend.recorded_calls) == 3


async def test_mcp_tools_share_fm_service() -> None:
    backend = FakeChatFMBackend(
        model_id="apple-on-device",
        variant="system",
        context_size=4096,
        reply_text="MCP reply",
    )
    service = FMService(fm_backend=backend)
    mcp = FastMCP(name="test-fm-mcp")
    register_fm_tools(mcp, service)

    async with Client(mcp) as mcp_client:
        tools = await mcp_client.list_tools()
        assert {"get_model_info", "count_tokens", "chat"}.issubset(
            {t.name for t in tools}
        )

        info_res = await mcp_client.call_tool("get_model_info", {})
        info_payload = json.loads(info_res.content[0].text)
        assert info_payload["id"] == "apple-on-device"
        assert info_payload["context_size"] == 4096

        count_res = await mcp_client.call_tool(
            "count_tokens", {"text": "alpha beta gamma"}
        )
        count_payload = json.loads(count_res.content[0].text)
        assert count_payload == {
            "token_count": 3,
            "context_size": 4096,
            "remaining_tokens": 4093,
        }

        chat_res = await mcp_client.call_tool(
            "chat",
            {
                "messages": [{"role": "user", "content": "Hello MCP"}],
                "temperature": 0.5,
                "max_tokens": 32,
            },
        )
        chat_payload = json.loads(chat_res.content[0].text)
        assert chat_payload["choices"][0]["message"]["content"] == "MCP reply"
        assert chat_payload["usage"]["prompt_tokens"] == 2


async def test_apple_fm_backend_methods_fail_lazily_without_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "apple_fm_sdk", None)
    backend = AppleFMBackend()
    with pytest.raises(FMUnavailableError):
        await backend.get_model_info()
    with pytest.raises(FMUnavailableError):
        await backend.count_tokens("hello")
    with pytest.raises(FMUnavailableError):
        await backend.generate_chat([FMChatMessage(role="user", content="hello")])
