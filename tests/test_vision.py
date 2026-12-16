"""Tests for SwiftCLIService, Vision REST endpoints, temp cleanup, and MCP tools."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from apple_fm_gateway.backends import SubprocessResult
from apple_fm_gateway.mcp_tools.vision import register_vision_tools
from apple_fm_gateway.routers.vision import router as vision_router
from apple_fm_gateway.services.swift_cli import SwiftCLIService
from tests.conftest import FakeSubprocessRunner

CLI_PATH = "/usr/local/bin/apple-cli"
FAKE_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-transparent-png"


class VisionFakeSubprocessRunner(FakeSubprocessRunner):
    """Test ``SubprocessRunner`` that routes ``apple-cli`` subcommands to handlers."""

    def __init__(
        self,
        handler: Callable[[Sequence[str]], SubprocessResult] | None = None,
        *,
        cli_available: bool = True,
        raise_timeout: bool = False,
    ) -> None:
        which_map = {"apple-cli": CLI_PATH} if cli_available else {}
        executables = {CLI_PATH: True} if cli_available else {}
        super().__init__(which_map=which_map, executables=executables)
        self._handler = handler
        self._raise_timeout = raise_timeout
        self.observed_input_exists: list[bool] = []

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        self.calls.append(list(args))
        if len(args) >= 3:
            self.observed_input_exists.append(Path(args[2]).is_file())
        if self._raise_timeout:
            raise TimeoutError("Simulated timeout")
        if self._handler is not None:
            return self._handler(args)
        return SubprocessResult(returncode=0, stdout=b'{"ok":true,"data":{}}', stderr=b"")


def _build_vision_app(service: SwiftCLIService) -> FastAPI:
    app = FastAPI()
    app.state.swift_cli_service = service
    app.include_router(vision_router)
    return app


def _build_vision_mcp(service: SwiftCLIService) -> FastMCP:
    mcp = FastMCP(name="vision-test")
    register_vision_tools(mcp, service)
    return mcp


async def test_rest_vision_ocr_success_and_temp_cleanup() -> None:
    ocr_payload = {
        "ok": True,
        "data": {
            "text": "Hello 世界",
            "lines": [
                {
                    "text": "Hello 世界",
                    "confidence": 0.99,
                    "bounding_box": {"x": 0.1, "y": 0.2, "width": 0.5, "height": 0.08},
                }
            ],
            "languages": ["zh-Hant", "en-US"],
        },
    }
    runner = VisionFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(ocr_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    service = SwiftCLIService(subprocess_runner=runner)
    app = _build_vision_app(service)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/vision/ocr",
            files={"file": ("sample.png", b"fake-image-bytes", "image/png")},
            data={"langs": "zh-Hant, en-US"},
        )

    assert res.status_code == 200
    assert res.json() == ocr_payload["data"]

    assert len(runner.calls) == 1
    cmd = runner.calls[0]
    assert cmd[0] == CLI_PATH
    assert cmd[1] == "ocr"
    assert cmd[2].endswith(".png")
    assert cmd[3:] == ["--langs", "zh-Hant,en-US"]
    assert runner.observed_input_exists == [True]
    assert not Path(cmd[2]).exists()


async def test_rest_vision_barcode_success_and_temp_cleanup() -> None:
    barcode_payload = {
        "ok": True,
        "data": {
            "barcodes": [
                {
                    "payload": "https://example.com/qr",
                    "symbology": "VNBarcodeSymbologyQR",
                    "bounding_box": {"x": 0.2, "y": 0.3, "width": 0.4, "height": 0.4},
                }
            ]
        },
    }
    runner = VisionFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(barcode_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    service = SwiftCLIService(subprocess_runner=runner)
    app = _build_vision_app(service)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/vision/barcode",
            files={"file": ("qr.jpg", b"fake-jpg-bytes", "image/jpeg")},
        )

    assert res.status_code == 200
    assert res.json() == barcode_payload["data"]

    cmd = runner.calls[0]
    assert cmd[:2] == [CLI_PATH, "barcode"]
    assert runner.observed_input_exists == [True]
    assert not Path(cmd[2]).exists()


async def test_rest_vision_remove_bg_returns_png_and_cleans_temp_files() -> None:
    def handle_remove_bg(args: Sequence[str]) -> SubprocessResult:
        out_idx = list(args).index("--output") + 1
        out_path = Path(args[out_idx])
        out_path.write_bytes(FAKE_PNG_BYTES)
        payload = {
            "ok": True,
            "data": {"output_path": str(out_path), "width": 100, "height": 80},
        }
        return SubprocessResult(
            returncode=0,
            stdout=json.dumps(payload).encode("utf-8"),
            stderr=b"",
        )

    runner = VisionFakeSubprocessRunner(handle_remove_bg)
    service = SwiftCLIService(subprocess_runner=runner)
    app = _build_vision_app(service)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/vision/remove-bg",
            files={"file": ("portrait.png", b"fake-portrait", "image/png")},
        )

    assert res.status_code == 200
    assert res.headers["content-type"].startswith("image/png")
    assert res.content == FAKE_PNG_BYTES

    cmd = runner.calls[0]
    input_tmp = Path(cmd[2])
    output_tmp = Path(cmd[4])
    assert cmd[1] == "remove-bg"
    assert cmd[3] == "--output"
    assert runner.observed_input_exists == [True]
    assert not input_tmp.exists()
    assert not output_tmp.exists()


async def test_rest_vision_error_envelope_and_temp_cleanup_on_failure() -> None:
    error_payload = {
        "ok": False,
        "error": {
            "code": "NO_FOREGROUND_FOUND",
            "message": "No foreground subject detected in image",
        },
    }
    runner = VisionFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=1,
            stdout=json.dumps(error_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    service = SwiftCLIService(subprocess_runner=runner)
    app = _build_vision_app(service)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/vision/remove-bg",
            files={"file": ("blank.png", b"blank", "image/png")},
        )

    assert res.status_code == 400
    assert res.json()["detail"] == {
        "code": "NO_FOREGROUND_FOUND",
        "message": "No foreground subject detected in image",
    }

    cmd = runner.calls[0]
    assert not Path(cmd[2]).exists()
    assert not Path(cmd[4]).exists()


async def test_rest_vision_cli_unavailable_timeout_and_invalid_json() -> None:
    # 1. Unavailable CLI
    app_missing = _build_vision_app(
        SwiftCLIService(subprocess_runner=VisionFakeSubprocessRunner(cli_available=False))
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_missing),
        base_url="http://testserver",
    ) as client:
        res_missing = await client.post(
            "/v1/vision/ocr",
            files={"file": ("img.png", b"data", "image/png")},
        )
    assert res_missing.status_code == 503
    assert res_missing.json()["detail"]["code"] == "APPLE_CLI_UNAVAILABLE"

    # 2. Timeout
    app_timeout = _build_vision_app(
        SwiftCLIService(
            subprocess_runner=VisionFakeSubprocessRunner(raise_timeout=True),
            timeout=2.5,
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_timeout),
        base_url="http://testserver",
    ) as client:
        res_timeout = await client.post(
            "/v1/vision/barcode",
            files={"file": ("img.png", b"data", "image/png")},
        )
    assert res_timeout.status_code == 504
    assert res_timeout.json()["detail"]["code"] == "TIMEOUT"

    # 3. Invalid JSON output
    app_bad_json = _build_vision_app(
        SwiftCLIService(
            subprocess_runner=VisionFakeSubprocessRunner(
                lambda _args: SubprocessResult(returncode=0, stdout=b"not-json", stderr=b"")
            )
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_bad_json),
        base_url="http://testserver",
    ) as client:
        res_bad = await client.post(
            "/v1/vision/ocr",
            files={"file": ("img.png", b"data", "image/png")},
        )
    assert res_bad.status_code == 502
    assert res_bad.json()["detail"]["code"] == "INVALID_CLI_OUTPUT"


async def test_mcp_vision_tools_success_with_allowed_path(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    img_file = allowed_dir / "receipt.png"
    img_file.write_bytes(b"fake-image")
    out_file = allowed_dir / "cutout.png"

    def handler(args: Sequence[str]) -> SubprocessResult:
        subcmd = args[1]
        if subcmd == "ocr":
            data = {"text": "Total $10", "lines": [], "languages": ["en-US"]}
        elif subcmd == "barcode":
            data = {"barcodes": [{"payload": "12345", "symbology": "EAN13", "bounding_box": {"x": 0, "y": 0, "width": 1, "height": 1}}]}
        elif subcmd == "remove-bg":
            data = {"output_path": str(out_file), "width": 10, "height": 10}
        else:
            raise AssertionError(f"Unexpected subcommand: {subcmd}")
        return SubprocessResult(
            returncode=0,
            stdout=json.dumps({"ok": True, "data": data}).encode("utf-8"),
            stderr=b"",
        )

    runner = VisionFakeSubprocessRunner(handler)
    service = SwiftCLIService(subprocess_runner=runner, allowed_paths=[allowed_dir])
    mcp = _build_vision_mcp(service)

    async with Client(mcp) as client:
        tools = await client.list_tools()
        assert {"ocr_image", "detect_barcodes", "remove_background"} <= {t.name for t in tools}

        ocr_res = await client.call_tool(
            "ocr_image",
            {"image_path": str(img_file), "langs": ["en-US"]},
        )
        assert json.loads(ocr_res.content[0].text)["text"] == "Total $10"

        barcode_res = await client.call_tool(
            "detect_barcodes",
            {"image_path": str(img_file)},
        )
        assert json.loads(barcode_res.content[0].text)["barcodes"][0]["payload"] == "12345"

        bg_res = await client.call_tool(
            "remove_background",
            {"input_path": str(img_file), "output_path": str(out_file)},
        )
        assert json.loads(bg_res.content[0].text)["output_path"] == str(out_file)

    assert len(runner.calls) == 3


async def test_mcp_vision_tools_reject_paths_outside_whitelist(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    forbidden_dir = tmp_path / "forbidden"
    allowed_dir.mkdir()
    forbidden_dir.mkdir()

    allowed_img = allowed_dir / "ok.png"
    allowed_img.write_bytes(b"ok")
    forbidden_img = forbidden_dir / "secret.png"
    forbidden_img.write_bytes(b"secret")

    # 1. Empty whitelist denies everything
    runner_empty = VisionFakeSubprocessRunner()
    mcp_empty = _build_vision_mcp(SwiftCLIService(subprocess_runner=runner_empty))
    async with Client(mcp_empty) as client:
        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool("ocr_image", {"image_path": str(allowed_img)})
    assert runner_empty.calls == []

    # 2. Outside whitelist (and traversal) denied for all 3 tools
    runner = VisionFakeSubprocessRunner()
    mcp = _build_vision_mcp(
        SwiftCLIService(subprocess_runner=runner, allowed_paths=[allowed_dir])
    )
    traversal_path = str(allowed_dir / ".." / "forbidden" / "secret.png")

    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool("ocr_image", {"image_path": traversal_path})

        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool("detect_barcodes", {"image_path": str(forbidden_img)})

        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool(
                "remove_background",
                {
                    "input_path": str(allowed_img),
                    "output_path": str(forbidden_dir / "out.png"),
                },
            )

    assert runner.calls == []
