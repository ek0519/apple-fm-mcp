"""Tests for TTSService, POST /v1/audio/speech, and MCP text_to_speech."""

from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from pathlib import Path

import httpx
import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from apple_fm_gateway.app import create_app
from apple_fm_gateway.backends import SubprocessResult
from apple_fm_gateway.mcp_tools.audio import register_audio_tools
from apple_fm_gateway.routers.audio import router as audio_router
from apple_fm_gateway.services.tts import TTSService
from tests.conftest import FakeFMBackend, FakeSubprocessRunner


class RecordingTTSRunner(FakeSubprocessRunner):
    """FakeSubprocessRunner that writes deterministic audio bytes to temp output paths."""

    def __init__(
        self,
        *,
        fail_cmd: str | None = None,
        raise_on_cmd: str | None = None,
    ) -> None:
        super().__init__()
        self.fail_cmd = fail_cmd
        self.raise_on_cmd = raise_on_cmd
        self.created_paths: list[Path] = []

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        await super().run(args, timeout=timeout, input_data=input_data, cwd=cwd)
        cmd = args[0]

        if self.raise_on_cmd == cmd:
            raise RuntimeError(f"simulated crash in {cmd}")

        if self.fail_cmd == cmd:
            return SubprocessResult(returncode=1, stdout=b"", stderr=f"{cmd} failed".encode())

        if cmd == "say":
            out_idx = list(args).index("-o") + 1
            out_path = Path(args[out_idx])
            out_path.write_bytes(b"FAKE-AIFF-DATA")
            self.created_paths.append(out_path)
        elif cmd == "afconvert":
            out_path = Path(args[-1])
            fmt = args[args.index("-f") + 1]
            out_path.write_bytes(f"FAKE-{fmt}-DATA".encode())
            self.created_paths.append(out_path)

        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")


def _make_test_app(runner: FakeSubprocessRunner):
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=runner,
    )
    app.include_router(audio_router)
    return app


async def test_speech_wav_default_and_cleanup() -> None:
    runner = RecordingTTSRunner()
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/audio/speech",
            json={"model": "tts-1", "input": "Hello world"},
        )

    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    assert res.content == b"FAKE-WAVE-DATA"

    assert len(runner.calls) == 2
    assert runner.calls[0][0] == "say"
    assert runner.calls[0][-1] == "Hello world"
    assert runner.calls[1][:5] == ["afconvert", "-f", "WAVE", "-d", "LEI16"]

    assert len(runner.created_paths) == 2
    for path in runner.created_paths:
        assert not path.exists()
        assert not path.parent.exists()


async def test_speech_m4a_with_voice_and_speed() -> None:
    runner = RecordingTTSRunner()
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/audio/speech",
            json={
                "model": "tts-1",
                "input": "Testing voice and speed",
                "voice": "Samantha",
                "response_format": "m4a",
                "speed": 2.0,
            },
        )

    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/mp4"
    assert res.content == b"FAKE-m4af-DATA"

    say_call = runner.calls[0]
    assert "-v" in say_call
    assert say_call[say_call.index("-v") + 1] == "Samantha"
    assert "-r" in say_call
    assert say_call[say_call.index("-r") + 1] == "350"
    assert runner.calls[1][:5] == ["afconvert", "-f", "m4af", "-d", "aac"]

    for path in runner.created_paths:
        assert not path.exists()


async def test_speech_aiff_skips_afconvert() -> None:
    runner = RecordingTTSRunner()
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/audio/speech",
            json={"input": "Direct AIFF", "response_format": "aiff"},
        )

    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/aiff"
    assert res.content == b"FAKE-AIFF-DATA"
    assert len(runner.calls) == 1
    assert runner.calls[0][0] == "say"

    for path in runner.created_paths:
        assert not path.exists()


@pytest.mark.parametrize(
    "payload",
    [
        {"input": "Hello", "response_format": "mp3"},
        {"input": "Hello", "response_format": "flac"},
        {"input": "   ", "response_format": "wav"},
        {"input": "Hello", "response_format": "wav", "speed": 0.1},
        {"input": "Hello", "response_format": "wav", "speed": 5.0},
    ],
)
async def test_speech_validation_errors_return_400(payload: dict) -> None:
    runner = RecordingTTSRunner()
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post("/v1/audio/speech", json=payload)

    assert res.status_code == 400
    body = res.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert runner.calls == []


async def test_speech_cleans_up_temp_files_on_afconvert_failure() -> None:
    runner = RecordingTTSRunner(fail_cmd="afconvert")
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/audio/speech",
            json={"input": "Will fail on convert", "response_format": "wav"},
        )

    assert res.status_code == 500
    assert res.json()["error"]["code"] == "tts_failed"
    # say created speech.aiff before afconvert failed; it must be cleaned up.
    assert len(runner.created_paths) == 1
    aiff_path = runner.created_paths[0]
    assert not aiff_path.exists()
    assert not aiff_path.parent.exists()


async def test_tts_service_cleans_up_on_exception() -> None:
    runner = RecordingTTSRunner(raise_on_cmd="afconvert")
    service = TTSService(subprocess_runner=runner)

    with pytest.raises(RuntimeError, match="simulated crash in afconvert"):
        await service.synthesize(input="Crash test", response_format="wav")

    assert len(runner.created_paths) == 1
    assert not runner.created_paths[0].exists()
    assert not runner.created_paths[0].parent.exists()


async def test_mcp_text_to_speech_tool() -> None:
    runner = RecordingTTSRunner()
    service = TTSService(subprocess_runner=runner)
    mcp = FastMCP(name="test-tts-mcp")
    register_audio_tools(mcp, service)

    async with Client(mcp) as mcp_client:
        tools = await mcp_client.list_tools()
        assert "text_to_speech" in {t.name for t in tools}

        result = await mcp_client.call_tool(
            "text_to_speech",
            {
                "input": "Hello from MCP",
                "voice": "Alex",
                "response_format": "m4a",
                "speed": 1.2,
            },
        )
        payload = json.loads(result.content[0].text)
        assert payload["content_type"] == "audio/mp4"
        assert payload["format"] == "m4a"
        assert base64.b64decode(payload["audio_base64"]) == b"FAKE-m4af-DATA"
        assert payload["byte_length"] == len(b"FAKE-m4af-DATA")

        with pytest.raises(ToolError):
            await mcp_client.call_tool(
                "text_to_speech",
                {"input": "Bad format", "response_format": "ogg"},
            )

    for path in runner.created_paths:
        assert not path.exists()
