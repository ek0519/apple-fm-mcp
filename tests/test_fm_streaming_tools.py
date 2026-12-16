"""Tests for Ticket 03: SSE streaming, structured response_format, and tool calling."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx
from fastapi import FastAPI

from apple_fm_gateway.backends import (
    FMAvailability,
    FMBackend,
    FMChatMessage,
    FMChatResult,
    FMContextLengthExceededError,
    FMModelInfo,
    FMTokenUsage,
    FMToolCall,
    FMToolDefinition,
)
from apple_fm_gateway.routers.fm import router as fm_router
from apple_fm_gateway.services.fm import FMService


class FakeAdvancedFMBackend:
    """Fake ``FMBackend`` supporting streaming, schemas, and tool calls."""

    def __init__(
        self,
        *,
        stream_chunks: Sequence[str] = ("Hello", ", ", "world!"),
        reply_text: str = '{"answer": 42}',
        tool_calls_to_return: Sequence[FMToolCall] = (),
        stream_error: Exception | None = None,
    ) -> None:
        self.stream_chunks = list(stream_chunks)
        self.reply_text = reply_text
        self.tool_calls_to_return = tuple(tool_calls_to_return)
        self.stream_error = stream_error
        self.recorded_calls: list[dict[str, Any]] = []

    async def check_availability(self) -> FMAvailability:
        return FMAvailability(available=True, sdk_installed=True, reason=None)

    async def get_model_info(self) -> FMModelInfo:
        return FMModelInfo(
            model_id="apple-on-device",
            variant="system",
            context_size=4096,
        )

    async def count_tokens(self, text: str) -> int:
        return len(text.split())

    async def generate_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[FMToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> FMChatResult:
        self.recorded_calls.append(
            {
                "messages": list(messages),
                "temperature": temperature,
                "max_tokens": max_tokens,
                "response_format": response_format,
                "tools": list(tools) if tools else None,
                "tool_choice": tool_choice,
            }
        )
        if self.tool_calls_to_return and tool_choice != "none":
            return FMChatResult(
                text=None,
                model="apple-on-device",
                usage=FMTokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                finish_reason="tool_calls",
                tool_calls=self.tool_calls_to_return,
            )
        return FMChatResult(
            text=self.reply_text,
            model="apple-on-device",
            usage=FMTokenUsage(prompt_tokens=10, completion_tokens=4, total_tokens=14),
            finish_reason="stop",
        )

    async def stream_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[FMToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        self.recorded_calls.append(
            {
                "stream": True,
                "messages": list(messages),
                "response_format": response_format,
                "tools": list(tools) if tools else None,
                "tool_choice": tool_choice,
            }
        )
        for idx, chunk in enumerate(self.stream_chunks):
            if self.stream_error is not None and idx == 1:
                raise self.stream_error
            yield chunk


def _make_app(backend: FMBackend) -> FastAPI:
    app = FastAPI()
    app.state.fm_backend = backend
    app.state.fm_service = FMService(fm_backend=backend, max_concurrency=1)
    app.include_router(fm_router)
    return app


def _parse_sse_events(raw_text: str) -> list[str]:
    events: list[str] = []
    for block in raw_text.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: "):
                events.append(line[len("data: ") :])
    return events


async def test_chat_completions_sse_streaming() -> None:
    backend = FakeAdvancedFMBackend(stream_chunks=("Hello", " ", "Apple FM"))
    app = _make_app(backend)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/chat/completions",
            json={
                "model": "apple-on-device",
                "messages": [{"role": "user", "content": "Say hi"}],
                "stream": True,
            },
        )

    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse_events(res.text)
    assert events[-1] == "[DONE]"

    chunks = [json.loads(e) for e in events[:-1]]
    assert len(chunks) == 5  # role delta + 3 text chunks + stop chunk
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)
    assert len({c["id"] for c in chunks}) == 1
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant", "content": ""}
    assert "".join(c["choices"][0]["delta"].get("content", "") for c in chunks[1:-1]) == (
        "Hello Apple FM"
    )
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"


async def test_chat_completions_sse_midstream_error() -> None:
    backend = FakeAdvancedFMBackend(
        stream_chunks=("part1", "part2"),
        stream_error=FMContextLengthExceededError("Too long"),
    )
    app = _make_app(backend)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "Say hi"}],
                "stream": True,
            },
        )

    assert res.status_code == 200
    events = _parse_sse_events(res.text)
    assert events[-1] == "[DONE]"
    error_event = json.loads(events[-2])
    assert error_event["error"]["code"] == "context_length_exceeded"


async def test_response_format_simple_json_schema_and_json_object() -> None:
    backend = FakeAdvancedFMBackend(reply_text='{"city": "Tokyo", "temp_c": 22}')
    app = _make_app(backend)

    simple_schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "weather_report",
            "schema": {
                "type": "object",
                "properties": {
                    "city": {"type": "string"},
                    "temp_c": {"type": "integer"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["city", "temp_c"],
                "additionalProperties": False,
            },
        },
    }

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res_schema = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "Tokyo weather"}],
                "response_format": simple_schema,
            },
        )
        res_obj = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "Tokyo weather"}],
                "response_format": {"type": "json_object"},
            },
        )

    assert res_schema.status_code == 200
    assert res_schema.json()["choices"][0]["message"]["content"] == (
        '{"city": "Tokyo", "temp_c": 22}'
    )
    assert backend.recorded_calls[0]["response_format"] == simple_schema
    assert res_obj.status_code == 200


async def test_response_format_rejects_unsupported_schemas_with_400() -> None:
    backend = FakeAdvancedFMBackend()
    app = _make_app(backend)

    bad_schemas = [
        {
            "type": "json_schema",
            "json_schema": {
                "name": "union_schema",
                "schema": {
                    "type": "object",
                    "properties": {"val": {"anyOf": [{"type": "string"}, {"type": "integer"}]}},
                },
            },
        },
        {
            "type": "json_schema",
            "json_schema": {
                "name": "one_of_schema",
                "schema": {"oneOf": [{"type": "string"}, {"type": "number"}]},
            },
        },
        {
            "type": "json_schema",
            "json_schema": {
                "name": "all_of_schema",
                "schema": {"allOf": [{"type": "object"}]},
            },
        },
        {
            "type": "json_schema",
            "json_schema": {
                "name": "additional_props",
                "schema": {
                    "type": "object",
                    "properties": {"a": {"type": "string"}},
                    "additionalProperties": True,
                },
            },
        },
        {
            "type": "json_schema",
            "json_schema": {
                "name": "too_deep",
                "schema": {
                    "type": "object",
                    "properties": {
                        "l1": {
                            "type": "object",
                            "properties": {
                                "l2": {
                                    "type": "object",
                                    "properties": {
                                        "l3": {
                                            "type": "object",
                                            "properties": {"l4": {"type": "string"}},
                                        }
                                    },
                                }
                            },
                        }
                    },
                },
            },
        },
    ]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        for bad in bad_schemas:
            res = await client.post(
                "/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": "hi"}],
                    "response_format": bad,
                    "stream": True,
                },
            )
            assert res.status_code == 400
            err = res.json()["error"]
            assert err["code"] == "unsupported_schema"
            assert err["type"] == "invalid_request_error"

    assert len(backend.recorded_calls) == 0


async def test_tools_and_tool_choice_return_openai_tool_calls() -> None:
    backend = FakeAdvancedFMBackend(
        tool_calls_to_return=(
            FMToolCall(
                id="call_abc123",
                name="get_weather",
                arguments='{"location": "Tokyo"}',
            ),
        )
    )
    app = _make_app(backend)

    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "Get current weather for a city.",
                "parameters": {
                    "type": "object",
                    "properties": {"location": {"type": "string"}},
                    "required": ["location"],
                },
            },
        }
    ]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "Weather in Tokyo?"}],
                "tools": tools,
                "tool_choice": "auto",
            },
        )
        assert res.status_code == 200
        body = res.json()
        choice = body["choices"][0]
        assert choice["finish_reason"] == "tool_calls"
        assert choice["message"]["role"] == "assistant"
        assert choice["message"].get("content") is None
        assert choice["message"]["tool_calls"] == [
            {
                "id": "call_abc123",
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "arguments": '{"location": "Tokyo"}',
                },
            }
        ]

        # Follow-up turn with tool result and tool_choice="none"
        res_followup = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [
                    {"role": "user", "content": "Weather in Tokyo?"},
                    choice["message"],
                    {
                        "role": "tool",
                        "tool_call_id": "call_abc123",
                        "name": "get_weather",
                        "content": '{"temp_c": 22}',
                    },
                ],
                "tools": tools,
                "tool_choice": "none",
            },
        )
        assert res_followup.status_code == 200
        assert res_followup.json()["choices"][0]["finish_reason"] == "stop"
        assert res_followup.json()["choices"][0]["message"]["content"] == '{"answer": 42}'
