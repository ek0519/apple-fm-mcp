"""FastMCP tools for macOS file, image, and desktop automation."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.services.macos_tools import MacOSToolsError, MacOSToolsService


def register_macos_tools(mcp: FastMCP, service: MacOSToolsService) -> None:
    """Register macOS Spotlight, document, image, screenshot, shortcut, and clipboard tools."""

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
                service.validate_allowed_path(scope)
            if path is not None:
                service.validate_allowed_path(path)
            result = await service.spotlight_search(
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

    @mcp.tool()
    async def convert_document(
        input_path: str,
        output_format: str,
        output_path: str | None = None,
    ) -> dict[str, Any]:
        """Convert a local document between docx, rtf, html, and txt using textutil."""
        try:
            resolved_input = service.validate_allowed_path(input_path)
            resolved_output = (
                service.validate_allowed_path(output_path)
                if output_path is not None
                else None
            )
            result = await service.convert_document(
                resolved_input,
                output_format,
                output_path=resolved_output,
            )
            return {"ok": True, **result.model_dump()}
        except MacOSToolsError as exc:
            return {"ok": False, "error": exc.to_dict()}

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
            resolved_input = service.validate_allowed_path(input_path)
            resolved_output = (
                service.validate_allowed_path(output_path)
                if output_path is not None
                else None
            )
            result = await service.process_image(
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

    @mcp.tool()
    async def take_screenshot(
        output_path: str | None = None,
        region: str | None = None,
        window_id: int | None = None,
        display: int | None = None,
        capture_cursor: bool = False,
        silent: bool = True,
    ) -> dict[str, Any]:
        """Capture a macOS screenshot using screencapture."""
        try:
            resolved_output = (
                service.validate_allowed_path(output_path)
                if output_path is not None
                else None
            )
            result = await service.take_screenshot(
                output_path=resolved_output,
                region=region,
                window_id=window_id,
                display=display,
                capture_cursor=capture_cursor,
                silent=silent,
            )
            return {"ok": True, **result.model_dump()}
        except MacOSToolsError as exc:
            return {"ok": False, "error": exc.to_dict()}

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
                service.validate_allowed_path(input_path)
                if input_path is not None
                else None
            )
            resolved_output = (
                service.validate_allowed_path(output_path)
                if output_path is not None
                else None
            )
            result = await service.run_shortcut(
                name,
                input_text=input_text,
                input_path=resolved_input,
                output_path=resolved_output,
            )
            return {"ok": True, **result.model_dump()}
        except MacOSToolsError as exc:
            return {"ok": False, "error": exc.to_dict()}

    @mcp.tool()
    async def clipboard_read() -> dict[str, Any]:
        """Read text from the macOS clipboard via pbpaste."""
        try:
            result = await service.clipboard_read()
            return {"ok": True, **result.model_dump()}
        except MacOSToolsError as exc:
            return {"ok": False, "error": exc.to_dict()}

    @mcp.tool()
    async def clipboard_write(content: str) -> dict[str, Any]:
        """Write text to the macOS clipboard via pbcopy."""
        try:
            result = await service.clipboard_write(content)
            return {"ok": True, **result.model_dump()}
        except MacOSToolsError as exc:
            return {"ok": False, "error": exc.to_dict()}
