"""macOS built-in CLI tools service shared by REST endpoints and MCP tools.

Wraps ``mdfind``, ``mdls``, ``textutil``, ``sips``, ``screencapture``,
``shortcuts``, ``pbpaste``, and ``pbcopy`` through ``SubprocessRunner`` so tests
can inject deterministic fakes without requiring macOS hardware or TCC
permissions.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from apple_fm_gateway.backends import SubprocessResult, SubprocessRunner

SUPPORTED_DOC_FORMATS: frozenset[str] = frozenset({"docx", "rtf", "html", "txt"})
SUPPORTED_IMAGE_FORMATS: frozenset[str] = frozenset(
    {"jpeg", "jpg", "png", "tiff", "gif", "bmp", "heic", "pdf", "jp2"}
)

DOC_MEDIA_TYPES: dict[str, str] = {
    "txt": "text/plain; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "rtf": "application/rtf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

IMAGE_MEDIA_TYPES: dict[str, str] = {
    "jpeg": "image/jpeg",
    "jpg": "image/jpeg",
    "png": "image/png",
    "tiff": "image/tiff",
    "gif": "image/gif",
    "bmp": "image/bmp",
    "heic": "image/heic",
    "pdf": "application/pdf",
    "jp2": "image/jp2",
}

_SCREENCAPTURE_TCC_MARKERS: tuple[str, ...] = (
    "could not create image from display",
    "screen recording",
    "not authorized",
    "permission",
    "tcc",
    "denied",
    "cgwindowlist",
    "cannot capture",
)

_SHORTCUTS_TCC_MARKERS: tuple[str, ...] = (
    "not authorized",
    "permission",
    "tcc",
    "automation",
    "apple events",
    "denied",
    "-1743",
    "access not allowed",
)


class MacOSToolsError(Exception):
    """Base structured error for macOS CLI tool operations."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "macos_tool_error",
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
        }
        if self.details:
            payload.update(self.details)
        return payload


class MacOSValidationError(MacOSToolsError):
    """Raised when tool input parameters or formats are invalid."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="validation_error",
            status_code=400,
            details=details,
        )


class PathAccessDeniedError(MacOSToolsError):
    """Raised when a local file path is outside the configured whitelist."""

    def __init__(self, path: str, allowed_paths: Sequence[Path]) -> None:
        allowed_str = [str(p) for p in allowed_paths]
        msg = (
            f"Access to path '{path}' is denied: "
            + (
                "no allowed directories are configured."
                if not allowed_str
                else f"path is outside allowed directories {allowed_str}."
            )
        )
        super().__init__(
            msg,
            code="path_access_denied",
            status_code=403,
            details={
                "path": path,
                "allowed_paths": allowed_str,
            },
        )


class MacOSPermissionError(MacOSToolsError):
    """Raised when a macOS TCC / privacy permission is missing."""

    def __init__(
        self,
        message: str,
        *,
        tool: str,
        permission_type: str,
        system_settings_path: str,
        instructions: list[str],
        raw_stderr: str = "",
    ) -> None:
        super().__init__(
            message,
            code="permission_denied",
            status_code=403,
            details={
                "tool": tool,
                "permission_type": permission_type,
                "system_settings_path": system_settings_path,
                "instructions": instructions,
                "raw_stderr": raw_stderr,
            },
        )


class MacOSCommandError(MacOSToolsError):
    """Raised when an underlying macOS CLI command fails or times out."""

    def __init__(
        self,
        message: str,
        *,
        command: str,
        returncode: int | None = None,
        stderr: str = "",
        code: str = "command_failed",
        status_code: int = 500,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status_code,
            details={
                "command": command,
                "returncode": returncode,
                "stderr": stderr,
            },
        )


class SpotlightMatch(BaseModel):
    """A single Spotlight search match with optional metadata."""

    path: str
    metadata: dict[str, Any] | None = None


class SpotlightSearchResult(BaseModel):
    """Structured result for Spotlight search and metadata queries."""

    query: str | None = None
    scope: str | None = None
    total: int
    matches: list[SpotlightMatch] = Field(default_factory=list)


class ConvertDocumentResult(BaseModel):
    """Structured result for local document conversion."""

    input_path: str
    output_path: str
    output_format: str
    size_bytes: int


class ProcessImageResult(BaseModel):
    """Structured result for local image processing."""

    input_path: str
    output_path: str
    output_format: str | None = None
    size_bytes: int


class ScreenshotResult(BaseModel):
    """Structured result for screenshot capture."""

    output_path: str
    size_bytes: int


class ShortcutResult(BaseModel):
    """Structured result for running an Apple Shortcut."""

    name: str
    stdout: str
    stderr: str = ""
    output_path: str | None = None


class ClipboardReadResult(BaseModel):
    """Structured result for reading the macOS clipboard."""

    content: str


class ClipboardWriteResult(BaseModel):
    """Structured result for writing to the macOS clipboard."""

    bytes_written: int


def parse_mdls_output(raw: str) -> dict[str, Any]:
    """Parse ``mdls`` key-value output into a Python dictionary."""
    result: dict[str, Any] = {}
    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if "=" not in line:
            i += 1
            continue
        key_part, val_part = line.split("=", 1)
        key = key_part.strip()
        val = val_part.strip()
        if not key:
            i += 1
            continue

        if val == "(":
            items: list[Any] = []
            i += 1
            while i < len(lines):
                item_line = lines[i].strip()
                if item_line == ")":
                    break
                cleaned = item_line.rstrip(",").strip()
                if cleaned:
                    items.append(_coerce_mdls_scalar(cleaned))
                i += 1
            result[key] = items
        else:
            result[key] = _coerce_mdls_scalar(val)
        i += 1
    return result


def _coerce_mdls_scalar(val: str) -> Any:
    if val == "(null)":
        return None
    if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
        return val[1:-1]
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        return val


def _normalize_doc_format(fmt: str) -> str:
    normalized = fmt.strip().lower().lstrip(".")
    if normalized not in SUPPORTED_DOC_FORMATS:
        raise MacOSValidationError(
            f"Unsupported document format '{fmt}'. Supported formats: {sorted(SUPPORTED_DOC_FORMATS)}."
        )
    return normalized


def _normalize_image_format(fmt: str) -> tuple[str, str]:
    """Return ``(sips_format, file_extension)`` for an image format."""
    normalized = fmt.strip().lower().lstrip(".")
    if normalized not in SUPPORTED_IMAGE_FORMATS:
        raise MacOSValidationError(
            f"Unsupported image format '{fmt}'. Supported formats: {sorted(SUPPORTED_IMAGE_FORMATS)}."
        )
    sips_fmt = "jpeg" if normalized == "jpg" else normalized
    return sips_fmt, normalized


def _parse_allowed_paths(allowed_paths: Sequence[str | Path] | None) -> tuple[Path, ...]:
    if allowed_paths is None:
        env_val = os.environ.get("APPLE_FM_ALLOWED_PATHS", "").strip()
        if not env_val:
            return ()
        raw_items: Sequence[str | Path] = [p for p in env_val.split(os.pathsep) if p.strip()]
    else:
        raw_items = allowed_paths
    return tuple(Path(p).expanduser().resolve() for p in raw_items)


class MacOSToolsService:
    """Service wrapping macOS built-in CLI tools via ``SubprocessRunner``."""

    def __init__(
        self,
        subprocess_runner: SubprocessRunner,
        *,
        allowed_paths: Sequence[str | Path] | None = None,
        default_timeout: float = 30.0,
    ) -> None:
        self._runner = subprocess_runner
        self._allowed_paths: tuple[Path, ...] = _parse_allowed_paths(allowed_paths)
        self._default_timeout = default_timeout

    @property
    def allowed_paths(self) -> tuple[Path, ...]:
        """Configured allowed directory prefixes for local file MCP tools."""
        return self._allowed_paths

    def validate_allowed_path(self, path: str | Path) -> Path:
        """Resolve ``path`` and verify it falls inside ``allowed_paths``."""
        resolved = Path(path).expanduser().resolve()
        if not self._allowed_paths:
            raise PathAccessDeniedError(str(path), self._allowed_paths)
        for allowed in self._allowed_paths:
            if resolved == allowed or resolved.is_relative_to(allowed):
                return resolved
        raise PathAccessDeniedError(str(path), self._allowed_paths)

    async def _exec(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
    ) -> SubprocessResult:
        cmd = args[0] if args else ""
        try:
            return await self._runner.run(
                args,
                timeout=timeout or self._default_timeout,
                input_data=input_data,
            )
        except TimeoutError as exc:
            raise MacOSCommandError(
                f"Command '{cmd}' timed out after {timeout or self._default_timeout}s",
                command=cmd,
                code="command_timeout",
                status_code=504,
            ) from exc
        except FileNotFoundError as exc:
            raise MacOSCommandError(
                f"Command '{cmd}' not found on system",
                command=cmd,
                code="command_not_found",
                status_code=500,
            ) from exc

    async def spotlight_search(
        self,
        *,
        query: str | None = None,
        path: str | None = None,
        scope: str | None = None,
        limit: int = 50,
        include_metadata: bool = False,
        metadata_keys: Sequence[str] | None = None,
    ) -> SpotlightSearchResult:
        """Search files using ``mdfind`` and/or inspect metadata with ``mdls``."""
        if not query and not path:
            raise MacOSValidationError("Either 'query' or 'path' must be provided.")
        if limit < 1:
            raise MacOSValidationError("'limit' must be at least 1.")

        if path and not query:
            metadata = await self._get_mdls_metadata(path, metadata_keys=metadata_keys)
            return SpotlightSearchResult(
                query=None,
                scope=scope,
                total=1,
                matches=[SpotlightMatch(path=path, metadata=metadata)],
            )

        assert query is not None
        args: list[str] = ["mdfind"]
        if scope:
            args.extend(["-onlyin", scope])
        args.append(query)

        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"mdfind failed: {stderr or 'unknown error'}",
                command="mdfind",
                returncode=res.returncode,
                stderr=stderr,
            )

        raw_lines = res.stdout.decode("utf-8", errors="replace").splitlines()
        paths = [line.strip() for line in raw_lines if line.strip()][:limit]

        matches: list[SpotlightMatch] = []
        for match_path in paths:
            meta = (
                await self._get_mdls_metadata(match_path, metadata_keys=metadata_keys)
                if include_metadata
                else None
            )
            matches.append(SpotlightMatch(path=match_path, metadata=meta))

        return SpotlightSearchResult(
            query=query,
            scope=scope,
            total=len(matches),
            matches=matches,
        )

    async def _get_mdls_metadata(
        self,
        path: str,
        *,
        metadata_keys: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        args: list[str] = ["mdls"]
        if metadata_keys:
            for key in metadata_keys:
                args.extend(["-name", key])
        args.append(path)

        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"mdls failed for '{path}': {stderr or 'unknown error'}",
                command="mdls",
                returncode=res.returncode,
                stderr=stderr,
            )
        return parse_mdls_output(res.stdout.decode("utf-8", errors="replace"))

    async def convert_document(
        self,
        input_path: str | Path,
        output_format: str,
        *,
        output_path: str | Path | None = None,
    ) -> ConvertDocumentResult:
        """Convert a document between ``docx``, ``rtf``, ``html``, and ``txt`` via ``textutil``."""
        fmt = _normalize_doc_format(output_format)
        src = Path(input_path)
        dst = Path(output_path) if output_path is not None else src.with_suffix(f".{fmt}")

        args = [
            "textutil",
            "-convert",
            fmt,
            "-output",
            str(dst),
            str(src),
        ]
        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"textutil failed: {stderr or 'unknown error'}",
                command="textutil",
                returncode=res.returncode,
                stderr=stderr,
            )

        size_bytes = dst.stat().st_size if dst.exists() else 0
        return ConvertDocumentResult(
            input_path=str(src),
            output_path=str(dst),
            output_format=fmt,
            size_bytes=size_bytes,
        )

    async def convert_document_bytes(
        self,
        data: bytes,
        filename: str,
        output_format: str,
    ) -> tuple[bytes, str, str]:
        """Convert uploaded document bytes in a temporary directory and clean up in ``finally``."""
        fmt = _normalize_doc_format(output_format)
        safe_name = Path(filename or "document").name
        stem = Path(safe_name).stem or "document"
        out_filename = f"{stem}.{fmt}"

        tmp_dir = tempfile.mkdtemp(prefix="apple_fm_doc_")
        try:
            src_path = Path(tmp_dir) / safe_name
            dst_path = Path(tmp_dir) / out_filename
            src_path.write_bytes(data)

            await self.convert_document(src_path, fmt, output_path=dst_path)
            if not dst_path.exists():
                raise MacOSCommandError(
                    "textutil did not produce an output file",
                    command="textutil",
                    returncode=0,
                )
            return dst_path.read_bytes(), out_filename, DOC_MEDIA_TYPES[fmt]
        finally:
            self._cleanup_dir(tmp_dir)

    async def process_image(
        self,
        input_path: str | Path,
        *,
        output_path: str | Path | None = None,
        width: int | None = None,
        height: int | None = None,
        max_size: int | None = None,
        crop_width: int | None = None,
        crop_height: int | None = None,
        output_format: str | None = None,
    ) -> ProcessImageResult:
        """Resize, crop, or convert an image using ``sips``."""
        if all(
            v is None
            for v in (width, height, max_size, crop_width, crop_height, output_format)
        ):
            raise MacOSValidationError(
                "At least one of width, height, max_size, crop_width/crop_height, or output_format must be provided."
            )
        if (crop_width is None) != (crop_height is None):
            raise MacOSValidationError(
                "Both crop_width and crop_height must be provided together."
            )
        for dim_name, dim_val in (
            ("width", width),
            ("height", height),
            ("max_size", max_size),
            ("crop_width", crop_width),
            ("crop_height", crop_height),
        ):
            if dim_val is not None and dim_val <= 0:
                raise MacOSValidationError(f"'{dim_name}' must be a positive integer.")

        sips_fmt: str | None = None
        ext: str | None = None
        if output_format is not None:
            sips_fmt, ext = _normalize_image_format(output_format)

        src = Path(input_path)
        if output_path is not None:
            dst = Path(output_path)
        elif ext is not None:
            dst = src.with_name(f"{src.stem}_processed.{ext}")
        else:
            dst = src.with_name(f"{src.stem}_processed{src.suffix}")

        args: list[str] = ["sips"]
        if max_size is not None:
            args.extend(["-Z", str(max_size)])
        elif width is not None and height is not None:
            args.extend(["-z", str(height), str(width)])
        elif width is not None:
            args.extend(["--resampleWidth", str(width)])
        elif height is not None:
            args.extend(["--resampleHeight", str(height)])

        if crop_width is not None and crop_height is not None:
            args.extend(["-c", str(crop_height), str(crop_width)])

        if sips_fmt is not None:
            args.extend(["-s", "format", sips_fmt])

        args.extend([str(src), "--out", str(dst)])

        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"sips failed: {stderr or 'unknown error'}",
                command="sips",
                returncode=res.returncode,
                stderr=stderr,
            )

        size_bytes = dst.stat().st_size if dst.exists() else 0
        return ProcessImageResult(
            input_path=str(src),
            output_path=str(dst),
            output_format=ext,
            size_bytes=size_bytes,
        )

    async def process_image_bytes(
        self,
        data: bytes,
        filename: str,
        *,
        width: int | None = None,
        height: int | None = None,
        max_size: int | None = None,
        crop_width: int | None = None,
        crop_height: int | None = None,
        output_format: str | None = None,
    ) -> tuple[bytes, str, str]:
        """Process uploaded image bytes in a temporary directory and clean up in ``finally``."""
        safe_name = Path(filename or "image.png").name
        src_ext = Path(safe_name).suffix.lstrip(".").lower() or "png"
        target_ext = output_format.strip().lower().lstrip(".") if output_format else src_ext
        if target_ext not in SUPPORTED_IMAGE_FORMATS:
            # Validate early before writing temp files
            _normalize_image_format(target_ext)

        stem = Path(safe_name).stem or "image"
        out_filename = f"{stem}.{target_ext}"

        tmp_dir = tempfile.mkdtemp(prefix="apple_fm_img_")
        try:
            src_path = Path(tmp_dir) / safe_name
            dst_path = Path(tmp_dir) / out_filename
            src_path.write_bytes(data)

            await self.process_image(
                src_path,
                output_path=dst_path,
                width=width,
                height=height,
                max_size=max_size,
                crop_width=crop_width,
                crop_height=crop_height,
                output_format=output_format,
            )
            if not dst_path.exists():
                raise MacOSCommandError(
                    "sips did not produce an output file",
                    command="sips",
                    returncode=0,
                )
            media_type = IMAGE_MEDIA_TYPES.get(target_ext, "application/octet-stream")
            return dst_path.read_bytes(), out_filename, media_type
        finally:
            self._cleanup_dir(tmp_dir)

    async def take_screenshot(
        self,
        *,
        output_path: str | Path | None = None,
        region: str | None = None,
        window_id: int | None = None,
        display: int | None = None,
        capture_cursor: bool = False,
        silent: bool = True,
    ) -> ScreenshotResult:
        """Capture a screenshot using ``screencapture`` with TCC permission detection."""
        if output_path is not None:
            dst = Path(output_path)
        elif self._allowed_paths:
            dst = self._allowed_paths[0] / f"screenshot_{uuid.uuid4().hex[:8]}.png"
        else:
            dst = Path(tempfile.gettempdir()) / f"screenshot_{uuid.uuid4().hex[:8]}.png"

        args: list[str] = ["screencapture"]
        if silent:
            args.append("-x")
        if capture_cursor:
            args.append("-C")
        if region:
            args.extend(["-R", region])
        if window_id is not None:
            args.extend(["-l", str(window_id)])
        if display is not None:
            args.extend(["-D", str(display)])
        args.append(str(dst))

        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            stdout = res.stdout.decode("utf-8", errors="replace").strip()
            combined = f"{stderr}\n{stdout}".lower()
            if any(marker in combined for marker in _SCREENCAPTURE_TCC_MARKERS):
                raise MacOSPermissionError(
                    "Screen Recording permission is required for screencapture.",
                    tool="screencapture",
                    permission_type="Screen Recording",
                    system_settings_path="System Settings > Privacy & Security > Screen & System Audio Recording",
                    instructions=[
                        "Open System Settings on macOS.",
                        "Go to Privacy & Security > Screen & System Audio Recording.",
                        "Enable access for your terminal, Python runtime, or host application.",
                        "Restart the gateway process and retry take_screenshot.",
                    ],
                    raw_stderr=stderr,
                )
            raise MacOSCommandError(
                f"screencapture failed: {stderr or 'unknown error'}",
                command="screencapture",
                returncode=res.returncode,
                stderr=stderr,
            )

        size_bytes = dst.stat().st_size if dst.exists() else 0
        return ScreenshotResult(output_path=str(dst), size_bytes=size_bytes)

    async def run_shortcut(
        self,
        name: str,
        *,
        input_text: str | None = None,
        input_path: str | Path | None = None,
        output_path: str | Path | None = None,
    ) -> ShortcutResult:
        """Run an Apple Shortcut via ``shortcuts run`` with TCC permission detection."""
        if not name or not name.strip():
            raise MacOSValidationError("Shortcut 'name' must not be empty.")

        args: list[str] = ["shortcuts", "run", name]
        input_data: bytes | None = None
        if input_path is not None:
            args.extend(["-i", str(input_path)])
        elif input_text is not None:
            args.extend(["-i", "-"])
            input_data = input_text.encode("utf-8")

        if output_path is not None:
            args.extend(["-o", str(output_path)])

        res = await self._exec(args, input_data=input_data)
        stdout = res.stdout.decode("utf-8", errors="replace")
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        if res.returncode != 0:
            combined = f"{stderr}\n{stdout}".lower()
            if any(marker in combined for marker in _SHORTCUTS_TCC_MARKERS):
                raise MacOSPermissionError(
                    f"Automation / Shortcuts permission is required to run '{name}'.",
                    tool="shortcuts",
                    permission_type="Automation / Shortcuts",
                    system_settings_path="System Settings > Privacy & Security > Automation",
                    instructions=[
                        "Open System Settings on macOS.",
                        "Go to Privacy & Security > Automation (and Shortcuts permissions if prompted).",
                        "Allow your terminal, Python runtime, or host application to control Shortcuts and target apps.",
                        "Retry run_shortcut after granting permission.",
                    ],
                    raw_stderr=stderr,
                )
            raise MacOSCommandError(
                f"shortcuts run '{name}' failed: {stderr or 'unknown error'}",
                command="shortcuts",
                returncode=res.returncode,
                stderr=stderr,
            )

        return ShortcutResult(
            name=name,
            stdout=stdout,
            stderr=stderr,
            output_path=str(output_path) if output_path is not None else None,
        )

    async def clipboard_read(self) -> ClipboardReadResult:
        """Read text content from the macOS pasteboard using ``pbpaste``."""
        res = await self._exec(["pbpaste"])
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"pbpaste failed: {stderr or 'unknown error'}",
                command="pbpaste",
                returncode=res.returncode,
                stderr=stderr,
            )
        return ClipboardReadResult(content=res.stdout.decode("utf-8", errors="replace"))

    async def clipboard_write(self, content: str) -> ClipboardWriteResult:
        """Write text content to the macOS pasteboard using ``pbcopy``."""
        payload = content.encode("utf-8")
        res = await self._exec(["pbcopy"], input_data=payload)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"pbcopy failed: {stderr or 'unknown error'}",
                command="pbcopy",
                returncode=res.returncode,
                stderr=stderr,
            )
        return ClipboardWriteResult(bytes_written=len(payload))

    @staticmethod
    def _cleanup_dir(path: str) -> None:
        import shutil

        shutil.rmtree(path, ignore_errors=True)
