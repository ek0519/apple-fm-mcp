"""Vision REST API endpoints (OCR, barcode detection, background removal)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile

from apple_fm_gateway.backends import AsyncSubprocessRunner
from apple_fm_gateway.services.swift_cli import (
    BarcodeResponse,
    DocumentExtractResponse,
    DocumentResponse,
    OCRResponse,
    PDFMode,
    PDFResponse,
    SwiftCLIError,
    SwiftCLIService,
)

router = APIRouter(tags=["Vision"])


def get_swift_cli_service(request: Request) -> SwiftCLIService:
    """FastAPI dependency returning the configured ``SwiftCLIService``."""
    service = getattr(request.app.state, "swift_cli_service", None)
    if isinstance(service, SwiftCLIService):
        return service
    runner = getattr(request.app.state, "subprocess_runner", None) or AsyncSubprocessRunner()
    return SwiftCLIService(subprocess_runner=runner)


@asynccontextmanager
async def _uploaded_temp_file(upload: UploadFile) -> AsyncIterator[Path]:
    """Persist an uploaded file to a temporary path and always delete it afterwards."""
    suffix = Path(upload.filename).suffix if upload.filename else ""
    tmp_path: Path | None = None
    try:
        fd, raw_path = tempfile.mkstemp(prefix="apple_fm_vision_", suffix=suffix)
        tmp_path = Path(raw_path)
        with os.fdopen(fd, "wb") as handle:
            while chunk := await upload.read(1024 * 1024):
                handle.write(chunk)
        yield tmp_path
    finally:
        await upload.close()
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _parse_langs(langs: str | None) -> list[str] | None:
    if not langs:
        return None
    parsed = [item.strip() for item in langs.split(",") if item.strip()]
    return parsed or None


def _raise_http_error(exc: SwiftCLIError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.post("/v1/vision/ocr", response_model=OCRResponse)
async def vision_ocr(
    file: UploadFile = File(...),
    langs: str | None = Form(default=None),
    service: SwiftCLIService = Depends(get_swift_cli_service),
) -> OCRResponse:
    """Extract text, lines, bounding boxes, and confidence scores from an uploaded image."""
    parsed_langs = _parse_langs(langs)
    async with _uploaded_temp_file(file) as tmp_path:
        try:
            return await service.ocr(tmp_path, langs=parsed_langs)
        except SwiftCLIError as exc:
            raise _raise_http_error(exc) from exc


@router.post("/v1/vision/barcode", response_model=BarcodeResponse)
async def vision_barcode(
    file: UploadFile = File(...),
    service: SwiftCLIService = Depends(get_swift_cli_service),
) -> BarcodeResponse:
    """Detect barcodes and QR codes in an uploaded image."""
    async with _uploaded_temp_file(file) as tmp_path:
        try:
            return await service.barcode(tmp_path)
        except SwiftCLIError as exc:
            raise _raise_http_error(exc) from exc


@router.post(
    "/v1/vision/remove-bg",
    responses={
        200: {
            "content": {"image/png": {}},
            "description": "Transparent PNG image with background removed.",
        }
    },
)
async def vision_remove_bg(
    file: UploadFile = File(...),
    service: SwiftCLIService = Depends(get_swift_cli_service),
) -> Response:
    """Remove the background from an uploaded image and return a transparent PNG."""
    async with _uploaded_temp_file(file) as input_path:
        fd, raw_output_path = tempfile.mkstemp(prefix="apple_fm_nobg_", suffix=".png")
        os.close(fd)
        output_path = Path(raw_output_path)
        try:
            await service.remove_bg(input_path, output_path)
            if not output_path.is_file():
                raise HTTPException(
                    status_code=500,
                    detail={
                        "code": "OUTPUT_MISSING",
                        "message": "Background removal did not produce an output PNG",
                    },
                )
            png_bytes = output_path.read_bytes()
            return Response(content=png_bytes, media_type="image/png")
        except SwiftCLIError as exc:
            raise _raise_http_error(exc) from exc
        finally:
            output_path.unlink(missing_ok=True)


@router.post("/v1/vision/document", response_model=DocumentResponse)
async def vision_document(
    file: UploadFile = File(...),
    service: SwiftCLIService = Depends(get_swift_cli_service),
) -> DocumentResponse:
    """Parse paragraphs, tables, and lists from an uploaded document image."""
    async with _uploaded_temp_file(file) as tmp_path:
        try:
            return await service.parse_document(tmp_path)
        except SwiftCLIError as exc:
            raise _raise_http_error(exc) from exc


@router.post("/v1/documents/pdf", response_model=PDFResponse, tags=["Documents"])
async def documents_pdf(
    file: UploadFile = File(...),
    pages: str | None = Form(default=None),
    ocr_fallback: bool = Form(default=False),
    langs: str | None = Form(default=None),
    mode: PDFMode | None = Form(default=None),
    min_digital_chars: int = Form(default=20, ge=0),
    service: SwiftCLIService = Depends(get_swift_cli_service),
) -> PDFResponse:
    """Extract text, page count, and metadata from an uploaded PDF file."""
    parsed_langs = _parse_langs(langs)
    async with _uploaded_temp_file(file) as tmp_path:
        try:
            return await service.extract_pdf(
                tmp_path,
                pages=pages,
                ocr_fallback=ocr_fallback,
                langs=parsed_langs,
                mode=mode,
                min_digital_chars=min_digital_chars,
            )
        except SwiftCLIError as exc:
            raise _raise_http_error(exc) from exc


@router.post(
    "/v1/documents/extract",
    response_model=DocumentExtractResponse,
    tags=["Documents"],
)
async def documents_extract(
    file: UploadFile = File(...),
    mode: PDFMode = Form(default="auto"),
    pages: str | None = Form(default=None),
    langs: str | None = Form(default=None),
    min_digital_chars: int = Form(default=20, ge=0),
    service: SwiftCLIService = Depends(get_swift_cli_service),
) -> DocumentExtractResponse:
    """Extract text and metadata from an uploaded PDF or image."""
    parsed_langs = _parse_langs(langs)
    async with _uploaded_temp_file(file) as tmp_path:
        try:
            return await service.extract_document(
                tmp_path,
                mode=mode,
                pages=pages,
                langs=parsed_langs,
                min_digital_chars=min_digital_chars,
                content_type=file.content_type,
            )
        except SwiftCLIError as exc:
            raise _raise_http_error(exc) from exc
