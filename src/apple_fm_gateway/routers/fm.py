"""OpenAI-compatible REST endpoints for Apple Foundation Models."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from apple_fm_gateway.backends import (
    FMBackendError,
    FMContextLengthExceededError,
    FMGuardrailViolationError,
    FMUnavailableError,
    FMUnsupportedSchemaError,
)
from apple_fm_gateway.services.fm import (
    ChatCompletionResponse,
    ChatMessage,
    FMService,
    ModelListResponse,
    TokenCountResult,
    ToolDefinition,
)

router = APIRouter(tags=["Foundation Models"])


class TokenCountRequest(BaseModel):
    """Request body for ``POST /v1/tokens/count``."""

    text: str


class ChatCompletionRequest(BaseModel):
    """Request body for ``POST /v1/chat/completions``."""

    model: str | None = None
    messages: list[ChatMessage]
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, gt=0)
    stream: bool = False
    response_format: dict[str, Any] | None = None
    tools: list[ToolDefinition] | None = None
    tool_choice: Literal["none", "auto", "required"] | dict[str, Any] | None = None


def get_fm_service(request: Request) -> FMService:
    """Resolve ``FMService`` from ``app.state`` or build one from ``app.state.fm_backend``."""
    service = getattr(request.app.state, "fm_service", None)
    if service is not None:
        return service

    backend = getattr(request.app.state, "fm_backend", None)
    if backend is None:
        raise HTTPException(status_code=500, detail="FMBackend is not configured")

    service = FMService(fm_backend=backend)
    request.app.state.fm_service = service
    return service


def _error_payload(
    *,
    message: str,
    error_type: str,
    code: str,
    param: str | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "message": message,
            "type": error_type,
            "param": param,
            "code": code,
        }
    }


def _openai_error(
    status_code: int,
    *,
    message: str,
    error_type: str,
    code: str,
    param: str | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=_error_payload(
            message=message,
            error_type=error_type,
            code=code,
            param=param,
        ),
    )


def _map_backend_error(exc: FMBackendError) -> JSONResponse:
    if isinstance(exc, FMContextLengthExceededError):
        return _openai_error(
            400,
            message=exc.message,
            error_type="invalid_request_error",
            code="context_length_exceeded",
            param="messages",
        )
    if isinstance(exc, FMGuardrailViolationError):
        return _openai_error(
            400,
            message=exc.message,
            error_type="invalid_request_error",
            code="guardrail_rejected",
            param="messages",
        )
    if isinstance(exc, FMUnsupportedSchemaError):
        return _openai_error(
            400,
            message=exc.message,
            error_type="invalid_request_error",
            code="unsupported_schema",
            param="response_format",
        )
    if isinstance(exc, FMUnavailableError):
        return _openai_error(
            503,
            message=exc.message,
            error_type="service_unavailable_error",
            code="model_unavailable",
        )
    return _openai_error(
        500,
        message=exc.message,
        error_type="server_error",
        code=exc.code,
    )


@router.get("/v1/models", response_model=ModelListResponse)
async def list_models(
    service: FMService = Depends(get_fm_service),
) -> ModelListResponse | JSONResponse:
    """List available local Apple Foundation Models in OpenAI format."""
    try:
        return await service.list_models()
    except FMBackendError as exc:
        return _map_backend_error(exc)


@router.post("/v1/tokens/count", response_model=TokenCountResult)
async def count_tokens(
    body: TokenCountRequest,
    service: FMService = Depends(get_fm_service),
) -> TokenCountResult | JSONResponse:
    """Count tokens in ``text`` and return remaining context window space."""
    try:
        return await service.count_tokens(body.text)
    except FMBackendError as exc:
        return _map_backend_error(exc)


@router.post(
    "/v1/chat/completions",
    response_model=ChatCompletionResponse,
    response_model_exclude_none=True,
)
async def chat_completions(
    body: ChatCompletionRequest,
    service: FMService = Depends(get_fm_service),
) -> ChatCompletionResponse | StreamingResponse | JSONResponse:
    """Create a non-streaming or SSE-streaming OpenAI-compatible chat completion."""
    if not body.messages:
        return _openai_error(
            400,
            message="messages must not be empty",
            error_type="invalid_request_error",
            code="invalid_request_error",
            param="messages",
        )

    try:
        service.validate_chat_request(
            body.messages,
            response_format=body.response_format,
            tools=body.tools,
        )
    except FMBackendError as exc:
        return _map_backend_error(exc)

    if body.stream:

        async def _sse_events() -> AsyncIterator[str]:
            try:
                async for chunk in service.stream_chat(
                    body.messages,
                    model=body.model,
                    temperature=body.temperature,
                    max_tokens=body.max_tokens,
                    response_format=body.response_format,
                    tools=body.tools,
                    tool_choice=body.tool_choice,
                ):
                    yield f"data: {chunk.model_dump_json(exclude_none=True)}\n\n"
            except FMBackendError as exc:
                err = _error_payload(
                    message=exc.message,
                    error_type="invalid_request_error"
                    if isinstance(
                        exc, (FMContextLengthExceededError, FMGuardrailViolationError)
                    )
                    else "server_error",
                    code=exc.code,
                )
                yield f"data: {json.dumps(err)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_sse_events(), media_type="text/event-stream")

    try:
        return await service.chat(
            body.messages,
            model=body.model,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            response_format=body.response_format,
            tools=body.tools,
            tool_choice=body.tool_choice,
        )
    except FMBackendError as exc:
        return _map_backend_error(exc)
