"""FastMCP tools for Vision OCR, barcode detection, and background removal."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from apple_fm_gateway.services.swift_cli import PDFMode, SwiftCLIError, SwiftCLIService


def register_vision_tools(mcp: FastMCP, service: SwiftCLIService) -> None:
    """Register Vision MCP tools backed by ``SwiftCLIService``."""

    @mcp.tool()
    async def ocr_image(
        image_path: str,
        langs: list[str] | None = None,
    ) -> dict[str, Any]:
        """Extract text, lines, bounding boxes, and confidence scores from a local image."""
        try:
            safe_path = service.validate_allowed_path(image_path, must_exist=True)
            result = await service.ocr(safe_path, langs=langs)
            return result.model_dump()
        except SwiftCLIError as exc:
            raise ToolError(f"[{exc.code}] {exc.message}") from exc

    @mcp.tool()
    async def detect_barcodes(image_path: str) -> dict[str, Any]:
        """Detect barcodes and QR codes in a local image."""
        try:
            safe_path = service.validate_allowed_path(image_path, must_exist=True)
            result = await service.barcode(safe_path)
            return result.model_dump()
        except SwiftCLIError as exc:
            raise ToolError(f"[{exc.code}] {exc.message}") from exc

    @mcp.tool()
    async def remove_background(
        input_path: str,
        output_path: str,
    ) -> dict[str, Any]:
        """Remove the foreground background from a local image and save a transparent PNG."""
        try:
            safe_input = service.validate_allowed_path(input_path, must_exist=True)
            safe_output = service.validate_allowed_path(output_path, must_exist=False)
            result = await service.remove_bg(safe_input, safe_output)
            return result.model_dump()
        except SwiftCLIError as exc:
            raise ToolError(f"[{exc.code}] {exc.message}") from exc

    @mcp.tool()
    async def parse_document(image_path: str) -> dict[str, Any]:
        """Parse paragraphs, tables, and lists from a local document image."""
        try:
            safe_path = service.validate_allowed_path(image_path, must_exist=True)
            result = await service.parse_document(safe_path)
            return result.model_dump()
        except SwiftCLIError as exc:
            raise ToolError(f"[{exc.code}] {exc.message}") from exc

    @mcp.tool()
    async def extract_pdf(
        pdf_path: str,
        pages: str | None = None,
        ocr_fallback: bool = False,
        langs: list[str] | None = None,
        mode: PDFMode | None = None,
        min_digital_chars: int = 20,
    ) -> dict[str, Any]:
        """Extract text, page count, and metadata from a local PDF file."""
        try:
            safe_path = service.validate_allowed_path(pdf_path, must_exist=True)
            result = await service.extract_pdf(
                safe_path,
                pages=pages,
                ocr_fallback=ocr_fallback,
                langs=langs,
                mode=mode,
                min_digital_chars=min_digital_chars,
            )
            return result.model_dump()
        except SwiftCLIError as exc:
            raise ToolError(f"[{exc.code}] {exc.message}") from exc

    @mcp.tool()
    async def extract_document(
        file_path: str,
        mode: PDFMode = "auto",
        pages: str | None = None,
        langs: list[str] | None = None,
        min_digital_chars: int = 20,
    ) -> dict[str, Any]:
        """Extract text and metadata from a local PDF or image file."""
        try:
            safe_path = service.validate_allowed_path(file_path, must_exist=True)
            result = await service.extract_document(
                safe_path,
                mode=mode,
                pages=pages,
                langs=langs,
                min_digital_chars=min_digital_chars,
            )
            return result.model_dump()
        except SwiftCLIError as exc:
            raise ToolError(f"[{exc.code}] {exc.message}") from exc
