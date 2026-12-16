"""Shared test fakes and fixtures for Apple FM Local Gateway."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any

from apple_fm_gateway.backends import (
    FMAvailability,
    FMChatMessage,
    FMChatResult,
    FMModelInfo,
    FMTokenUsage,
    FMToolDefinition,
    SubprocessResult,
)


class FakeFMBackend:
    """In-memory fake ``FMBackend`` for deterministic tests."""

    def __init__(
        self,
        *,
        available: bool = True,
        sdk_installed: bool = True,
        reason: str | None = None,
    ) -> None:
        self.available = available
        self.sdk_installed = sdk_installed
        self.reason = reason

    async def check_availability(self) -> FMAvailability:
        return FMAvailability(
            available=self.available,
            sdk_installed=self.sdk_installed,
            reason=self.reason,
        )

    async def get_model_info(self) -> FMModelInfo:
        return FMModelInfo(
            id="apple-on-device",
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
        return FMChatResult(
            text="ok",
            model="apple-on-device",
            usage=FMTokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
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
        yield "ok"


class FakeSubprocessRunner:
    """In-memory fake ``SubprocessRunner`` for deterministic tests."""

    def __init__(
        self,
        *,
        which_map: dict[str, str] | None = None,
        executables: dict[str, bool] | None = None,
    ) -> None:
        self.which_map: dict[str, str] = which_map or {}
        self.executables: dict[str, bool] = executables or {}
        self.calls: list[list[str]] = []

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        self.calls.append(list(args))
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    def which(self, binary: str) -> str | None:
        return self.which_map.get(binary)

    def is_executable(self, path: str) -> bool:
        return self.executables.get(path, False)
