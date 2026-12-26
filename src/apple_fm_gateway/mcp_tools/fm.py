"""FastMCP tool registrations for Apple Foundation Models."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.services.fm import ChatMessage, FMService


def register_fm_tools(mcp: FastMCP, service: FMService) -> None:
    """Register ``chat`` on ``mcp``."""

    @mcp.tool()
    async def chat(
        messages: list[ChatMessage],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Run a non-streaming chat completion against the local Apple FM."""
        result = await service.chat(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return result.model_dump()
