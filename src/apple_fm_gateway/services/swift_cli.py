"""Service layer wrapping the native ``apple-cli`` Swift binary."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from apple_fm_gateway.backends import SubprocessRunner, discover_apple_cli_path


class BoundingBox(BaseModel):
    """Normalized Vision bounding box (origin at bottom-left, 0..1)."""

    x: float
    y: float
    width: float
    height: float


class OCRLine(BaseModel):
    """A single recognized line of text with confidence and bounding box."""

    text: str
    confidence: float
    bounding_box: BoundingBox


class OCRResponse(BaseModel):
    """Structured OCR result returned by ``apple-cli ocr``."""

    text: str
    lines: list[OCRLine] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)


class BarcodeItem(BaseModel):
    """A detected barcode or QR code."""

    payload: str
    symbology: str
    bounding_box: BoundingBox


class BarcodeResponse(BaseModel):
    """Structured barcode detection result returned by ``apple-cli barcode``."""

    barcodes: list[BarcodeItem] = Field(default_factory=list)


class RemoveBgResponse(BaseModel):
    """Metadata returned by ``apple-cli remove-bg``."""

    output_path: str
    width: int
    height: int


class DocumentParagraph(BaseModel):
    """A recognized paragraph block in a document image."""

    text: str
    bounding_box: BoundingBox


class DocumentTableCell(BaseModel):
    """A single cell inside a recognized document table."""

    text: str
    row: int
    column: int


class DocumentTable(BaseModel):
    """A recognized table with rows of cells."""

    rows: list[list[DocumentTableCell]] = Field(default_factory=list)
    bounding_box: BoundingBox


class DocumentListItem(BaseModel):
    """A single item inside a recognized document list."""

    marker: str
    text: str


class DocumentList(BaseModel):
    """A recognized list of items."""

    items: list[DocumentListItem] = Field(default_factory=list)
    bounding_box: BoundingBox


class DocumentResponse(BaseModel):
    """Structured document analysis returned by ``apple-cli document``."""

    text: str
    paragraphs: list[DocumentParagraph] = Field(default_factory=list)
    tables: list[DocumentTable] = Field(default_factory=list)
    lists: list[DocumentList] = Field(default_factory=list)


class PDFPageResult(BaseModel):
    """Extracted text for a single PDF page."""

    page_number: int
    text: str
    used_ocr: bool = False
    detected_type: str = "digital"
    extraction_method: str = "digital"


class PDFMetadata(BaseModel):
    """PDF document metadata fields."""

    title: str | None = None
    author: str | None = None
    subject: str | None = None
    creator: str | None = None
    producer: str | None = None


class PDFResponse(BaseModel):
    """Structured PDF extraction result returned by ``apple-cli pdf``."""

    page_count: int
    text: str
    pages: list[PDFPageResult] = Field(default_factory=list)
    metadata: PDFMetadata = Field(default_factory=PDFMetadata)
    detected_type: str = "digital"
    extraction_method: str = "digital"


class DocumentExtractResponse(BaseModel):
    """Unified extraction result for PDFs and images."""

    file_type: Literal["pdf", "image"]
    requested_mode: PDFMode
    detected_type: Literal["digital", "scanned", "mixed", "image"]
    extraction_method: Literal["digital", "ocr", "mixed"]
    text: str
    page_count: int
    pages: list[PDFPageResult] = Field(default_factory=list)
    metadata: PDFMetadata | None = None
    ocr_lines: list[OCRLine] | None = None


PDFMode = Literal["auto", "digital", "ocr"]
_VALID_PDF_MODES = frozenset({"auto", "digital", "ocr"})
DEFAULT_APPLE_CLI_TIMEOUT = 120.0


class SwiftCLIError(Exception):
    """Base error raised when ``apple-cli`` fails or cannot be invoked."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 500,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class SwiftCLINotAvailableError(SwiftCLIError):
    """Raised when the ``apple-cli`` executable cannot be found or executed."""

    def __init__(self, message: str = "apple-cli executable is not available") -> None:
        super().__init__("APPLE_CLI_UNAVAILABLE", message, status_code=503)


class SwiftCLITimeoutError(SwiftCLIError):
    """Raised when an ``apple-cli`` invocation exceeds the configured timeout."""

    def __init__(self, timeout: float) -> None:
        super().__init__(
            "TIMEOUT",
            f"apple-cli command timed out after {timeout:.1f}s",
            status_code=504,
        )


class SwiftCLIPermissionError(SwiftCLIError):
    """Raised when a local file path violates the configured whitelist."""

    def __init__(self, message: str) -> None:
        super().__init__("PATH_NOT_ALLOWED", message, status_code=403)


_ERROR_STATUS_MAP: dict[str, int] = {
    "INVALID_ARGUMENTS": 400,
    "INVALID_PDF": 400,
    "NO_FOREGROUND_FOUND": 400,
    "UNSUPPORTED_FILE_TYPE": 400,
    "FILE_NOT_FOUND": 404,
    "UNKNOWN_SUBCOMMAND": 400,
    "UNSUPPORTED_OS": 501,
}

_IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp", ".webp", ".heic", ".heif"}
)
_HEIF_BRANDS = frozenset({b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"})


def _validate_pdf_options(mode: PDFMode | None, min_digital_chars: int) -> None:
    if mode is not None and mode not in _VALID_PDF_MODES:
        raise SwiftCLIError(
            "INVALID_ARGUMENTS",
            f"Invalid PDF mode '{mode}'. Expected one of: auto, digital, ocr",
            status_code=400,
        )
    if min_digital_chars < 0:
        raise SwiftCLIError(
            "INVALID_ARGUMENTS",
            f"min_digital_chars must be >= 0, got {min_digital_chars}",
            status_code=400,
        )


def _detect_document_file_type(
    file_path: Path,
    *,
    content_type: str | None = None,
) -> Literal["pdf", "image"]:
    """Detect whether ``file_path`` is a PDF or image, preferring magic bytes."""
    header = b""
    if file_path.is_file():
        with file_path.open("rb") as handle:
            header = handle.read(16)

    if header.startswith(b"%PDF-"):
        return "pdf"
    if (
        header.startswith(
            (
                b"\x89PNG\r\n\x1a\n",
                b"\xff\xd8\xff",
                b"GIF87a",
                b"GIF89a",
                b"II*\x00",
                b"MM\x00*",
                b"BM",
            )
        )
        or (len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP")
        or (len(header) >= 12 and header[4:8] == b"ftyp" and header[8:12] in _HEIF_BRANDS)
    ):
        return "image"

    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix in _IMAGE_EXTENSIONS:
        return "image"

    if content_type:
        mime = content_type.split(";", 1)[0].strip().lower()
        if mime == "application/pdf":
            return "pdf"
        if mime.startswith("image/"):
            return "image"

    raise SwiftCLIError(
        "UNSUPPORTED_FILE_TYPE",
        f"Unsupported file type for '{file_path.name}'; expected a PDF or image file",
        status_code=400,
    )


def _parse_allowed_paths(
    allowed_paths: Sequence[str | Path] | None,
) -> tuple[Path, ...]:
    if allowed_paths is not None:
        return tuple(Path(p).expanduser().resolve() for p in allowed_paths)
    env_val = os.environ.get("APPLE_FM_ALLOWED_PATHS", "").strip()
    if not env_val:
        return ()
    return tuple(
        Path(part).expanduser().resolve()
        for part in env_val.split(os.pathsep)
        if part.strip()
    )


def _resolve_timeout(timeout: float | None) -> float:
    if timeout is not None:
        return float(timeout)
    env_val = os.environ.get("APPLE_CLI_TIMEOUT", "").strip()
    if env_val:
        parsed = float(env_val)
        if parsed <= 0:
            raise ValueError("APPLE_CLI_TIMEOUT must be a positive number")
        return parsed
    return DEFAULT_APPLE_CLI_TIMEOUT


class SwiftCLIService:
    """Async service managing ``apple-cli`` subprocess calls, timeouts, and path checks."""

    def __init__(
        self,
        subprocess_runner: SubprocessRunner,
        *,
        cli_path: str | None = None,
        timeout: float | None = None,
        allowed_paths: Sequence[str | Path] | None = None,
    ) -> None:
        self._subprocess_runner = subprocess_runner
        self._cli_path = cli_path or os.environ.get("APPLE_CLI_PATH")
        self._timeout = _resolve_timeout(timeout)
        self._allowed_paths: tuple[Path, ...] = _parse_allowed_paths(allowed_paths)

    @property
    def timeout(self) -> float:
        """Configured subprocess timeout in seconds."""
        return self._timeout

    @property
    def allowed_paths(self) -> tuple[Path, ...]:
        """Configured whitelist of allowed local directories."""
        return self._allowed_paths

    def validate_allowed_path(
        self,
        path: str | Path,
        *,
        must_exist: bool = True,
    ) -> Path:
        """Verify ``path`` is inside ``allowed_paths`` and optionally exists as a file."""
        if not self._allowed_paths:
            raise SwiftCLIPermissionError(
                "No allowed directories configured for local file access"
            )

        resolved = Path(path).expanduser().resolve()
        if not any(resolved.is_relative_to(allowed) for allowed in self._allowed_paths):
            raise SwiftCLIPermissionError(
                f"Path '{path}' is outside the allowed directories"
            )

        if must_exist and not resolved.is_file():
            raise SwiftCLIError(
                "FILE_NOT_FOUND",
                f"File does not exist: {path}",
                status_code=404,
            )

        return resolved

    def _resolve_cli_path(self) -> str:
        cli_path = discover_apple_cli_path(self._cli_path, self._subprocess_runner)
        if not cli_path or not self._subprocess_runner.is_executable(cli_path):
            raise SwiftCLINotAvailableError(
                "apple-cli binary was not found or is not executable"
            )
        return cli_path

    async def _run_json_command(self, args: Sequence[str]) -> dict[str, Any]:
        cli_path = self._resolve_cli_path()
        try:
            result = await self._subprocess_runner.run(
                [cli_path, *args],
                timeout=self._timeout,
            )
        except TimeoutError as exc:
            raise SwiftCLITimeoutError(self._timeout) from exc

        raw_stdout = result.stdout.decode("utf-8", errors="replace").strip()
        if not raw_stdout:
            stderr_text = result.stderr.decode("utf-8", errors="replace").strip()
            raise SwiftCLIError(
                "INVALID_CLI_OUTPUT",
                stderr_text or f"apple-cli exited with code {result.returncode} and empty output",
                status_code=502,
            )

        try:
            envelope = json.loads(raw_stdout)
        except json.JSONDecodeError as exc:
            raise SwiftCLIError(
                "INVALID_CLI_OUTPUT",
                f"Failed to parse apple-cli JSON output: {exc}",
                status_code=502,
            ) from exc

        if not isinstance(envelope, dict):
            raise SwiftCLIError(
                "INVALID_CLI_OUTPUT",
                "apple-cli output must be a JSON object",
                status_code=502,
            )

        if envelope.get("ok") is True:
            data = envelope.get("data")
            if not isinstance(data, dict):
                raise SwiftCLIError(
                    "INVALID_CLI_OUTPUT",
                    "apple-cli success envelope missing 'data' object",
                    status_code=502,
                )
            return data

        error_obj = envelope.get("error")
        if isinstance(error_obj, dict):
            code = str(error_obj.get("code") or "CLI_ERROR")
            message = str(error_obj.get("message") or "apple-cli command failed")
        else:
            code = "CLI_ERROR"
            message = f"apple-cli failed with exit code {result.returncode}"

        status_code = _ERROR_STATUS_MAP.get(code, 500)
        raise SwiftCLIError(code, message, status_code=status_code)

    async def ocr(
        self,
        image_path: str | Path,
        *,
        langs: Sequence[str] | None = None,
    ) -> OCRResponse:
        """Run Vision OCR on ``image_path``."""
        args = ["ocr", str(image_path)]
        if langs:
            cleaned = [lang.strip() for lang in langs if lang.strip()]
            if cleaned:
                args.extend(["--langs", ",".join(cleaned)])
        data = await self._run_json_command(args)
        return OCRResponse.model_validate(data)

    async def barcode(self, image_path: str | Path) -> BarcodeResponse:
        """Detect barcodes and QR codes in ``image_path``."""
        data = await self._run_json_command(["barcode", str(image_path)])
        return BarcodeResponse.model_validate(data)

    async def remove_bg(
        self,
        input_path: str | Path,
        output_path: str | Path,
    ) -> RemoveBgResponse:
        """Remove background from ``input_path`` and write transparent PNG to ``output_path``."""
        data = await self._run_json_command(
            ["remove-bg", str(input_path), "--output", str(output_path)]
        )
        return RemoveBgResponse.model_validate(data)

    async def parse_document(self, image_path: str | Path) -> DocumentResponse:
        """Parse document structure (paragraphs, tables, lists) from ``image_path``."""
        data = await self._run_json_command(["document", str(image_path)])
        return DocumentResponse.model_validate(data)

    async def extract_pdf(
        self,
        pdf_path: str | Path,
        *,
        pages: str | None = None,
        ocr_fallback: bool = False,
        langs: Sequence[str] | None = None,
        mode: PDFMode | None = None,
        min_digital_chars: int = 20,
    ) -> PDFResponse:
        """Extract text, page count, and metadata from ``pdf_path``."""
        _validate_pdf_options(mode, min_digital_chars)

        args = ["pdf", str(pdf_path)]
        if pages and pages.strip():
            args.extend(["--pages", pages.strip()])
        if mode is not None:
            args.extend(["--mode", mode])
        if min_digital_chars != 20:
            args.extend(["--min-digital-chars", str(min_digital_chars)])
        if ocr_fallback:
            args.append("--ocr-fallback")
        if langs:
            cleaned = [lang.strip() for lang in langs if lang.strip()]
            if cleaned:
                args.extend(["--langs", ",".join(cleaned)])
        data = await self._run_json_command(args)
        return PDFResponse.model_validate(data)

    async def extract_document(
        self,
        file_path: str | Path,
        *,
        mode: PDFMode = "auto",
        pages: str | None = None,
        langs: Sequence[str] | None = None,
        min_digital_chars: int = 20,
        content_type: str | None = None,
    ) -> DocumentExtractResponse:
        """Extract text and metadata from a PDF or image file."""
        _validate_pdf_options(mode, min_digital_chars)
        path = Path(file_path)
        file_type = _detect_document_file_type(path, content_type=content_type)
        if file_type == "pdf":
            pdf_res = await self.extract_pdf(
                path,
                pages=pages,
                langs=langs,
                mode=mode,
                min_digital_chars=min_digital_chars,
            )
            return DocumentExtractResponse(
                file_type="pdf",
                requested_mode=mode,
                detected_type=pdf_res.detected_type,  # type: ignore[arg-type]
                extraction_method=pdf_res.extraction_method,  # type: ignore[arg-type]
                text=pdf_res.text,
                page_count=pdf_res.page_count,
                pages=pdf_res.pages,
                metadata=pdf_res.metadata,
                ocr_lines=None,
            )

        ocr_res = await self.ocr(path, langs=langs)
        return DocumentExtractResponse(
            file_type="image",
            requested_mode=mode,
            detected_type="image",
            extraction_method="ocr",
            text=ocr_res.text,
            page_count=1,
            pages=[
                PDFPageResult(
                    page_number=1,
                    text=ocr_res.text,
                    used_ocr=True,
                    detected_type="image",
                    extraction_method="ocr",
                )
            ],
            metadata=None,
            ocr_lines=ocr_res.lines,
        )
