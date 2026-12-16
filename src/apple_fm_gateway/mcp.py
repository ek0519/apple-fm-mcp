"""FastMCP server sharing the gateway service layer."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.services.health import HealthService


def create_mcp_server(health_service: HealthService) -> FastMCP:
    """Create the FastMCP server wired to shared gateway services."""
    mcp = FastMCP(name="apple-fm-gateway")

    @mcp.tool()
    async def health_check() -> dict[str, Any]:
        """Return macOS version, apple-fm-sdk availability, and apple-cli status."""
        result = await health_service.check()
        return result.model_dump()

    return mcp
