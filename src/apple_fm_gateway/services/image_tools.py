"""Image resize, crop, and conversion service wrapping macOS ``sips``."""

from __future__ import annotations

import tempfile
from pathlib import Path

from pydantic import BaseModel

from apple_fm_gateway.services.macos_common import (
    MacOSCommandError,
    MacOSServiceBase,
    MacOSValidationError,
)

SUPPORTED_IMAGE_FORMATS: frozenset[str] = frozenset(
    {"jpeg", "jpg", "png", "tiff", "gif", "bmp", "heic", "pdf", "jp2"}
)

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


class ProcessImageResult(BaseModel):
    """Structured result for local image processing."""

    input_path: str
    output_path: str
    output_format: str | None = None
    size_bytes: int


def _normalize_image_format(fmt: str) -> tuple[str, str]:
    """Return ``(sips_format, file_extension)`` for an image format."""
    normalized = fmt.strip().lower().lstrip(".")
    if normalized not in SUPPORTED_IMAGE_FORMATS:
        raise MacOSValidationError(
            f"Unsupported image format '{fmt}'. "
            f"Supported formats: {sorted(SUPPORTED_IMAGE_FORMATS)}."
        )
    sips_fmt = "jpeg" if normalized == "jpg" else normalized
    return sips_fmt, normalized


class ImageToolsService(MacOSServiceBase):
    """Resize, crop, or convert images via macOS ``sips``."""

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
                "At least one of width, height, max_size, crop_width/crop_height, "
                "or output_format must be provided."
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
