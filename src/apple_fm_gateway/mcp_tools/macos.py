"""FastMCP tools for Spotlight search, image processing, and Apple Shortcuts."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.services.image_tools import ImageToolsService
from apple_fm_gateway.services.macos_common import MacOSToolsError
from apple_fm_gateway.services.shortcuts import ShortcutsService
from apple_fm_gateway.services.spotlight import SpotlightService


def register_macos_tools(
    mcp: FastMCP,
    *,
    spotlight_service: SpotlightService | None = None,
    image_tools_service: ImageToolsService | None = None,
    shortcuts_service: ShortcutsService | None = None,
) -> None:
    """Register selected macOS tools on ``mcp``."""

    if spotlight_service is not None:

        @mcp.tool()
        async def spotlight_search(
            query: str | None = None,
            path: str | None = None,
            scope: str | None = None,
            limit: int = 50,
            include_metadata: bool = False,
            metadata_keys: list[str] | None = None,
        ) -> dict[str, Any]:
            """Search files with Spotlight (mdfind) or inspect file metadata (mdls)."""
            try:
                if scope is not None:
                    spotlight_service.validate_allowed_path(scope)
                if path is not None:
                    spotlight_service.validate_allowed_path(path)
                result = await spotlight_service.spotlight_search(
                    query=query,
                    path=path,
                    scope=scope,
                    limit=limit,
                    include_metadata=include_metadata,
                    metadata_keys=metadata_keys,
                )
                return {"ok": True, **result.model_dump()}
            except MacOSToolsError as exc:
                return {"ok": False, "error": exc.to_dict()}

    if image_tools_service is not None:

        @mcp.tool()
        async def process_image(
            input_path: str,
            output_path: str | None = None,
            width: int | None = None,
            height: int | None = None,
            max_size: int | None = None,
            crop_width: int | None = None,
            crop_height: int | None = None,
            output_format: str | None = None,
        ) -> dict[str, Any]:
            """Resize, crop, or convert a local image using sips."""
            try:
                resolved_input = image_tools_service.validate_allowed_path(input_path)
                resolved_output = (
                    image_tools_service.validate_allowed_path(output_path)
                    if output_path is not None
                    else None
                )
                result = await image_tools_service.process_image(
                    resolved_input,
                    output_path=resolved_output,
                    width=width,
                    height=height,
                    max_size=max_size,
                    crop_width=crop_width,
                    crop_height=crop_height,
                    output_format=output_format,
                )
                return {"ok": True, **result.model_dump()}
            except MacOSToolsError as exc:
                return {"ok": False, "error": exc.to_dict()}

    if shortcuts_service is not None:

        @mcp.tool()
        async def run_shortcut(
            name: str,
            input_text: str | None = None,
            input_path: str | None = None,
            output_path: str | None = None,
        ) -> dict[str, Any]:
            """Run a macOS Apple Shortcut via shortcuts run."""
            try:
                resolved_input = (
                    shortcuts_service.validate_allowed_path(input_path)
                    if input_path is not None
                    else None
                )
                resolved_output = (
                    shortcuts_service.validate_allowed_path(output_path)
                    if output_path is not None
                    else None
                )
                result = await shortcuts_service.run_shortcut(
                    name,
                    input_text=input_text,
                    input_path=resolved_input,
                    output_path=resolved_output,
                )
                return {"ok": True, **result.model_dump()}
            except MacOSToolsError as exc:
                return {"ok": False, "error": exc.to_dict()}
