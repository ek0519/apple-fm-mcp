"""OpenAI-compatible audio speech REST router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from apple_fm_gateway.backends import AsyncSubprocessRunner, SubprocessRunner
from apple_fm_gateway.services.tts import TTSError, TTSService, TTSValidationError

router = APIRouter(tags=["Audio"])


class SpeechRequest(BaseModel):
    """OpenAI-compatible ``POST /v1/audio/speech`` request payload."""

    model: str = Field(default="tts-1", description="TTS model identifier.")
    input: str = Field(..., description="Text to synthesize into speech.")
    voice: str | None = Field(default=None, description="Optional macOS voice name.")
    response_format: str = Field(
        default="wav",
        description="Output audio format: wav, m4a, or aiff.",
    )
    speed: float = Field(
        default=1.0,
        description="Playback speed multiplier (0.25 to 4.0).",
    )


def get_tts_service(request: Request) -> TTSService:
    """FastAPI dependency returning the shared or default ``TTSService``."""
    existing = getattr(request.app.state, "tts_service", None)
    if isinstance(existing, TTSService):
        return existing
    runner: SubprocessRunner = getattr(
        request.app.state,
        "subprocess_runner",
        AsyncSubprocessRunner(),
    )
    return TTSService(subprocess_runner=runner)


def _error_response(status_code: int, message: str, error_type: str, code: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "param": None,
                "code": code,
            }
        },
    )


@router.post("/v1/audio/speech")
async def create_speech(
    body: SpeechRequest,
    service: TTSService = Depends(get_tts_service),
) -> Response:
    """Synthesize speech from text using macOS ``say`` and ``afconvert``."""
    try:
        result = await service.synthesize(
            input=body.input,
            voice=body.voice,
            response_format=body.response_format,
            speed=body.speed,
        )
    except TTSValidationError as exc:
        return _error_response(
            status_code=400,
            message=str(exc),
            error_type="invalid_request_error",
            code="invalid_request_error",
        )
    except TTSError as exc:
        return _error_response(
            status_code=500,
            message=str(exc),
            error_type="server_error",
            code="tts_failed",
        )

    return Response(
        content=result.audio_bytes,
        media_type=result.content_type,
        headers={
            "Content-Disposition": f'inline; filename="speech.{result.response_format}"',
        },
    )
