"""FastMCP audio tools sharing ``TTSService``."""

from __future__ import annotations

import base64
from typing import Any

from fastmcp import FastMCP

from apple_fm_gateway.services.tts import TTSService


def register_audio_tools(mcp: FastMCP, service: TTSService) -> None:
    """Register audio synthesis tools on the given ``FastMCP`` instance."""

    @mcp.tool()
    async def text_to_speech(
        input: str,
        voice: str | None = None,
        response_format: str = "wav",
        speed: float = 1.0,
    ) -> dict[str, Any]:
        """Synthesize text into audio (wav, m4a, or aiff) and return base64-encoded bytes."""
        result = await service.synthesize(
            input=input,
            voice=voice,
            response_format=response_format,
            speed=speed,
        )
        return {
            "audio_base64": base64.b64encode(result.audio_bytes).decode("ascii"),
            "content_type": result.content_type,
            "format": result.response_format,
            "byte_length": len(result.audio_bytes),
        }
