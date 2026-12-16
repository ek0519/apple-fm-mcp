"""Apple Foundation Models service layer shared by REST routes and MCP tools."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any, Literal

from pydantic import BaseModel

from apple_fm_gateway.backends import (
    FMBackend,
    FMChatMessage,
    FMToolCall,
    FMToolDefinition,
    FMUnsupportedSchemaError,
)

MAX_SCHEMA_DEPTH = 3
_UNSUPPORTED_SCHEMA_KEYWORDS = frozenset(
    {
        "anyOf",
        "oneOf",
        "allOf",
        "not",
        "$ref",
        "$defs",
        "definitions",
        "patternProperties",
        "dependencies",
        "dependentSchemas",
        "if",
        "then",
        "else",
    }
)
_SUPPORTED_SCHEMA_TYPES = frozenset(
    {"object", "array", "string", "integer", "number", "boolean"}
)


def validate_json_schema(schema: dict[str, Any], *, max_depth: int = MAX_SCHEMA_DEPTH) -> None:
    """Validate that ``schema`` uses only the subset supported by Apple FM."""

    def _walk(node: Any, depth: int, path: str) -> None:
        if not isinstance(node, dict):
            raise FMUnsupportedSchemaError(
                f"Schema at '{path}' must be a JSON object."
            )
        if depth > max_depth:
            raise FMUnsupportedSchemaError(
                f"Schema at '{path}' exceeds maximum nesting depth of {max_depth}."
            )

        for keyword in _UNSUPPORTED_SCHEMA_KEYWORDS:
            if keyword in node:
                raise FMUnsupportedSchemaError(
                    f"Unsupported JSON Schema keyword '{keyword}' at '{path}'."
                )

        if "additionalProperties" in node and node["additionalProperties"] is not False:
            raise FMUnsupportedSchemaError(
                f"Unsupported JSON Schema keyword 'additionalProperties' at '{path}'."
            )

        schema_type = node.get("type")
        if schema_type is not None:
            if not isinstance(schema_type, str) or schema_type not in _SUPPORTED_SCHEMA_TYPES:
                raise FMUnsupportedSchemaError(
                    f"Unsupported JSON Schema type {schema_type!r} at '{path}'."
                )

        properties = node.get("properties")
        if properties is not None:
            if not isinstance(properties, dict):
                raise FMUnsupportedSchemaError(
                    f"'properties' at '{path}' must be an object."
                )
            for prop_name, prop_schema in properties.items():
                _walk(prop_schema, depth + 1, f"{path}.{prop_name}")

        if "items" in node:
            _walk(node["items"], depth + 1, f"{path}[]")

    _walk(schema, 0, "$")


def validate_response_format(response_format: dict[str, Any] | None) -> None:
    """Validate OpenAI ``response_format`` and its JSON Schema if present."""
    if response_format is None:
        return
    fmt_type = response_format.get("type")
    if fmt_type in ("text", "json_object"):
        return
    if fmt_type == "json_schema":
        json_schema = response_format.get("json_schema")
        if not isinstance(json_schema, dict) or not isinstance(
            json_schema.get("schema"), dict
        ):
            raise FMUnsupportedSchemaError(
                "response_format.json_schema.schema must be a JSON Schema object."
            )
        validate_json_schema(json_schema["schema"])
        return
    raise FMUnsupportedSchemaError(
        f"Unsupported response_format type: {fmt_type!r}."
    )


class ModelInfo(BaseModel):
    """OpenAI-compatible model object with Apple FM metadata."""

    id: str
    object: Literal["model"] = "model"
    created: int = 0
    owned_by: str = "apple"
    variant: str
    context_size: int


class ModelListResponse(BaseModel):
    """OpenAI-compatible ``GET /v1/models`` response."""

    object: Literal["list"] = "list"
    data: list[ModelInfo]


class TokenCountResult(BaseModel):
    """Token count and remaining context budget for an input string."""

    token_count: int
    context_size: int
    remaining_tokens: int


class ToolCallFunction(BaseModel):
    """Function name and JSON-encoded arguments in an assistant tool call."""

    name: str
    arguments: str


class ToolCall(BaseModel):
    """OpenAI-compatible tool call entry."""

    id: str
    type: Literal["function"] = "function"
    function: ToolCallFunction


class ToolFunctionDefinition(BaseModel):
    """Function schema inside a tool definition."""

    name: str
    description: str | None = None
    parameters: dict[str, Any] | None = None


class ToolDefinition(BaseModel):
    """OpenAI-compatible tool definition."""

    type: Literal["function"] = "function"
    function: ToolFunctionDefinition


class ChatMessage(BaseModel):
    """Single message in an OpenAI-compatible chat conversation."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None


class ChatUsage(BaseModel):
    """Token usage statistics for a chat completion."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatChoice(BaseModel):
    """Single completion choice returned by ``POST /v1/chat/completions``."""

    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible non-streaming chat completion response."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatChoice]
    usage: ChatUsage


class ChatDelta(BaseModel):
    """Incremental delta payload in an SSE ``chat.completion.chunk``."""

    role: Literal["assistant"] | None = None
    content: str | None = None


class ChatChunkChoice(BaseModel):
    """Single choice in an SSE ``chat.completion.chunk``."""

    index: int = 0
    delta: ChatDelta
    finish_reason: str | None = None


class ChatCompletionChunk(BaseModel):
    """OpenAI-compatible SSE streaming chunk."""

    id: str
    object: Literal["chat.completion.chunk"] = "chat.completion.chunk"
    created: int
    model: str
    choices: list[ChatChunkChoice]


def _to_backend_messages(messages: Sequence[ChatMessage]) -> list[FMChatMessage]:
    return [
        FMChatMessage(
            role=m.role,
            content=m.content,
            tool_calls=tuple(
                FMToolCall(id=tc.id, name=tc.function.name, arguments=tc.function.arguments)
                for tc in (m.tool_calls or ())
            ),
            tool_call_id=m.tool_call_id,
            name=m.name,
        )
        for m in messages
    ]


def _to_backend_tools(
    tools: Sequence[ToolDefinition] | None,
) -> list[FMToolDefinition] | None:
    if not tools:
        return None
    converted: list[FMToolDefinition] = []
    for t in tools:
        if t.function.parameters is not None:
            validate_json_schema(t.function.parameters)
        converted.append(
            FMToolDefinition(
                name=t.function.name,
                description=t.function.description,
                parameters=t.function.parameters,
            )
        )
    return converted


class FMService:
    """Service layer wrapping ``FMBackend`` with concurrency queuing."""

    def __init__(
        self,
        fm_backend: FMBackend,
        *,
        max_concurrency: int = 1,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self._backend = fm_backend
        self._max_concurrency = max_concurrency
        self._semaphore = asyncio.Semaphore(max_concurrency)

    @property
    def max_concurrency(self) -> int:
        """Maximum number of concurrent local inference calls allowed."""
        return self._max_concurrency

    async def get_model_info(self) -> ModelInfo:
        """Return metadata for the local Apple Foundation Model."""
        info = await self._backend.get_model_info()
        return ModelInfo(
            id=info.model_id,
            variant=info.variant,
            context_size=info.context_size,
        )

    async def list_models(self) -> ModelListResponse:
        """Return the available local model in OpenAI list format."""
        return ModelListResponse(data=[await self.get_model_info()])

    async def count_tokens(self, text: str) -> TokenCountResult:
        """Count tokens in ``text`` and compute remaining context window budget."""
        info = await self._backend.get_model_info()
        count = await self._backend.count_tokens(text)
        remaining = max(0, info.context_size - count)
        return TokenCountResult(
            token_count=count,
            context_size=info.context_size,
            remaining_tokens=remaining,
        )

    def validate_chat_request(
        self,
        messages: Sequence[ChatMessage],
        *,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> None:
        """Validate messages, ``response_format``, and ``tools`` before execution."""
        if not messages:
            raise ValueError("messages must not be empty")
        validate_response_format(response_format)
        _to_backend_tools(tools)

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[ToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> ChatCompletionResponse:
        """Run a non-streaming chat completion, queued by ``asyncio.Semaphore``."""
        self.validate_chat_request(
            messages, response_format=response_format, tools=tools
        )
        backend_messages = _to_backend_messages(messages)
        backend_tools = _to_backend_tools(tools)

        async with self._semaphore:
            result = await self._backend.generate_chat(
                backend_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
                tools=backend_tools,
                tool_choice=tool_choice,
            )

        api_tool_calls = (
            [
                ToolCall(
                    id=tc.id,
                    function=ToolCallFunction(name=tc.name, arguments=tc.arguments),
                )
                for tc in result.tool_calls
            ]
            if result.tool_calls
            else None
        )
        finish_reason = "tool_calls" if api_tool_calls else result.finish_reason

        return ChatCompletionResponse(
            id=f"chatcmpl-{uuid.uuid4().hex[:24]}",
            created=int(time.time()),
            model=model or result.model,
            choices=[
                ChatChoice(
                    index=0,
                    message=ChatMessage(
                        role="assistant",
                        content=result.text,
                        tool_calls=api_tool_calls,
                    ),
                    finish_reason=finish_reason,
                )
            ],
            usage=ChatUsage(
                prompt_tokens=result.usage.prompt_tokens,
                completion_tokens=result.usage.completion_tokens,
                total_tokens=result.usage.total_tokens,
            ),
        )

    async def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[ToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> AsyncIterator[ChatCompletionChunk]:
        """Stream OpenAI-compatible ``chat.completion.chunk`` objects."""
        self.validate_chat_request(
            messages, response_format=response_format, tools=tools
        )
        backend_messages = _to_backend_messages(messages)
        backend_tools = _to_backend_tools(tools)

        completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
        created = int(time.time())
        resolved_model = model or "apple-on-device"

        async with self._semaphore:
            yield ChatCompletionChunk(
                id=completion_id,
                created=created,
                model=resolved_model,
                choices=[
                    ChatChunkChoice(
                        index=0,
                        delta=ChatDelta(role="assistant", content=""),
                        finish_reason=None,
                    )
                ],
            )
            async for delta_text in self._backend.stream_chat(
                backend_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
                tools=backend_tools,
                tool_choice=tool_choice,
            ):
                if delta_text:
                    yield ChatCompletionChunk(
                        id=completion_id,
                        created=created,
                        model=resolved_model,
                        choices=[
                            ChatChunkChoice(
                                index=0,
                                delta=ChatDelta(content=delta_text),
                                finish_reason=None,
                            )
                        ],
                    )
            yield ChatCompletionChunk(
                id=completion_id,
                created=created,
                model=resolved_model,
                choices=[
                    ChatChunkChoice(
                        index=0,
                        delta=ChatDelta(),
                        finish_reason="stop",
                    )
                ],
            )
