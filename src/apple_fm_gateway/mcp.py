"""FastMCP server sharing the gateway service layer."""

from __future__ import annotations

from fastmcp import FastMCP

from apple_fm_gateway.mcp_tools.audio import register_audio_tools
from apple_fm_gateway.mcp_tools.fm import register_fm_tools
from apple_fm_gateway.mcp_tools.macos import register_macos_tools
from apple_fm_gateway.mcp_tools.vision import register_vision_tools
from apple_fm_gateway.services.fm import FMService
from apple_fm_gateway.services.health import HealthService
from apple_fm_gateway.services.image_tools import ImageToolsService
from apple_fm_gateway.services.shortcuts import ShortcutsService
from apple_fm_gateway.services.spotlight import SpotlightService
from apple_fm_gateway.services.swift_cli import SwiftCLIService
from apple_fm_gateway.services.tts import TTSService


def create_mcp_server(
    health_service: HealthService | None = None,
    *,
    fm_service: FMService | None = None,
    tts_service: TTSService | None = None,
    swift_cli_service: SwiftCLIService | None = None,
    spotlight_service: SpotlightService | None = None,
    image_tools_service: ImageToolsService | None = None,
    shortcuts_service: ShortcutsService | None = None,
) -> FastMCP:
    """Create the FastMCP server wired to shared gateway services."""
    del health_service  # Health check is exposed via REST GET /health only.
    mcp = FastMCP(name="apple-fm-gateway")

    if fm_service is not None:
        register_fm_tools(mcp, fm_service)
    if tts_service is not None:
        register_audio_tools(mcp, tts_service)
    if swift_cli_service is not None:
        register_vision_tools(mcp, swift_cli_service)
    if any(s is not None for s in (spotlight_service, image_tools_service, shortcuts_service)):
        register_macos_tools(
            mcp,
            spotlight_service=spotlight_service,
            image_tools_service=image_tools_service,
            shortcuts_service=shortcuts_service,
        )

    return mcp
