"""FastMCP tool registrations for Apple Foundation Models."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.services.fm import ChatMessage, FMService


def register_fm_tools(mcp: FastMCP, service: FMService) -> None:
    """Register ``get_model_info``, ``count_tokens``, and ``chat`` on ``mcp``."""

    @mcp.tool()
    async def get_model_info() -> dict[str, Any]:
        """Return model ID, variant, and context window size for the local Apple FM."""
        info = await service.get_model_info()
        return info.model_dump()

    @mcp.tool()
    async def count_tokens(text: str) -> dict[str, Any]:
        """Count tokens in ``text`` and return remaining context window space."""
        result = await service.count_tokens(text)
        return result.model_dump()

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
