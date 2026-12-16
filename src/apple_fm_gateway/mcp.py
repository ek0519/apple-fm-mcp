"""FastMCP server sharing the gateway service layer."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.mcp_tools.audio import register_audio_tools
from apple_fm_gateway.mcp_tools.fm import register_fm_tools
from apple_fm_gateway.mcp_tools.macos import register_macos_tools
from apple_fm_gateway.mcp_tools.vision import register_vision_tools
from apple_fm_gateway.services.fm import FMService
from apple_fm_gateway.services.health import HealthService
from apple_fm_gateway.services.macos_tools import MacOSToolsService
from apple_fm_gateway.services.swift_cli import SwiftCLIService
from apple_fm_gateway.services.tts import TTSService


def create_mcp_server(
    health_service: HealthService,
    *,
    fm_service: FMService | None = None,
    tts_service: TTSService | None = None,
    swift_cli_service: SwiftCLIService | None = None,
    macos_tools_service: MacOSToolsService | None = None,
) -> FastMCP:
    """Create the FastMCP server wired to shared gateway services."""
    mcp = FastMCP(name="apple-fm-gateway")

    @mcp.tool()
    async def health_check() -> dict[str, Any]:
        """Return macOS version, apple-fm-sdk availability, and apple-cli status."""
        result = await health_service.check()
        return result.model_dump()

    if fm_service is not None:
        register_fm_tools(mcp, fm_service)
    if tts_service is not None:
        register_audio_tools(mcp, tts_service)
    if swift_cli_service is not None:
        register_vision_tools(mcp, swift_cli_service)
    if macos_tools_service is not None:
        register_macos_tools(mcp, macos_tools_service)

    return mcp
