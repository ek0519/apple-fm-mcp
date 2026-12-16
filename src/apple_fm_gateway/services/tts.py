"""Text-to-speech service wrapping macOS ``say`` and ``afconvert``."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from apple_fm_gateway.backends import SubprocessRunner

SUPPORTED_FORMATS: frozenset[str] = frozenset({"wav", "m4a", "aiff"})

CONTENT_TYPES: dict[str, str] = {
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "aiff": "audio/aiff",
}

DEFAULT_SPEECH_RATE_WPM = 175
MIN_SPEED = 0.25
MAX_SPEED = 4.0


class TTSValidationError(ValueError):
    """Raised when TTS request parameters fail validation."""


class TTSError(RuntimeError):
    """Raised when ``say`` or ``afconvert`` fails to synthesize audio."""


@dataclass(frozen=True, slots=True)
class TTSResult:
    """Synthesized audio payload and metadata."""

    audio_bytes: bytes
    content_type: str
    response_format: str


class TTSService:
    """Synthesizes speech via macOS ``say`` and ``afconvert`` using ``SubprocessRunner``."""

    def __init__(
        self,
        subprocess_runner: SubprocessRunner,
        *,
        timeout: float = 60.0,
    ) -> None:
        self._runner = subprocess_runner
        self._timeout = timeout

    async def synthesize(
        self,
        *,
        input: str,
        voice: str | None = None,
        response_format: str = "wav",
        speed: float | None = 1.0,
    ) -> TTSResult:
        """Synthesize ``input`` text into audio bytes in the requested format."""
        if not input or not input.strip():
            raise TTSValidationError("input must not be empty")

        fmt = response_format.lower()
        if fmt not in SUPPORTED_FORMATS:
            supported = ", ".join(sorted(SUPPORTED_FORMATS))
            raise TTSValidationError(
                f"Unsupported response_format {response_format!r}. Supported formats: {supported}."
            )

        if speed is not None and not (MIN_SPEED <= speed <= MAX_SPEED):
            raise TTSValidationError(
                f"speed must be between {MIN_SPEED} and {MAX_SPEED}, got {speed}."
            )

        tmp_dir = tempfile.mkdtemp(prefix="apple-fm-tts-")
        try:
            tmp_path = Path(tmp_dir)
            aiff_path = tmp_path / "speech.aiff"

            say_args: list[str] = ["say", "-o", str(aiff_path)]
            if voice:
                say_args.extend(["-v", voice])
            if speed is not None:
                rate = max(1, round(DEFAULT_SPEECH_RATE_WPM * speed))
                say_args.extend(["-r", str(rate)])
            say_args.append(input)

            say_res = await self._runner.run(say_args, timeout=self._timeout)
            if say_res.returncode != 0:
                stderr_text = say_res.stderr.decode("utf-8", errors="replace").strip()
                raise TTSError(
                    f"say failed with exit code {say_res.returncode}: {stderr_text or 'unknown error'}"
                )

            if fmt == "aiff":
                output_path = aiff_path
            else:
                output_path = tmp_path / f"speech.{fmt}"
                afconvert_args = self._build_afconvert_args(fmt, aiff_path, output_path)
                conv_res = await self._runner.run(afconvert_args, timeout=self._timeout)
                if conv_res.returncode != 0:
                    stderr_text = conv_res.stderr.decode("utf-8", errors="replace").strip()
                    raise TTSError(
                        f"afconvert failed with exit code {conv_res.returncode}: "
                        f"{stderr_text or 'unknown error'}"
                    )

            if not output_path.is_file():
                raise TTSError(f"Expected synthesized audio file was not created: {output_path.name}")

            audio_bytes = output_path.read_bytes()
            return TTSResult(
                audio_bytes=audio_bytes,
                content_type=CONTENT_TYPES[fmt],
                response_format=fmt,
            )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    @staticmethod
    def _build_afconvert_args(
        fmt: str,
        source_aiff: Path,
        dest_path: Path,
    ) -> list[str]:
        if fmt == "wav":
            return ["afconvert", "-f", "WAVE", "-d", "LEI16", str(source_aiff), str(dest_path)]
        if fmt == "m4a":
            return ["afconvert", "-f", "m4af", "-d", "aac", str(source_aiff), str(dest_path)]
        raise TTSValidationError(f"Unsupported conversion format: {fmt!r}")
