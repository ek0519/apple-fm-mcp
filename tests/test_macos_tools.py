"""Contract tests for split macOS services: Spotlight, ImageTools, and Shortcuts."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastmcp import Client, FastMCP
from tests.conftest import FakeFMBackend, FakeSubprocessRunner

from apple_fm_gateway.app import create_app
from apple_fm_gateway.backends import SubprocessResult
from apple_fm_gateway.mcp_tools.macos import register_macos_tools
from apple_fm_gateway.routers.system import router as system_router
from apple_fm_gateway.services.image_tools import ImageToolsService
from apple_fm_gateway.services.shortcuts import ShortcutsService
from apple_fm_gateway.services.spotlight import SpotlightService


class StubMacOSRunner(FakeSubprocessRunner):
    """Test double extending ``FakeSubprocessRunner`` with per-command handlers."""

    def __init__(
        self,
        handler: Callable[[Sequence[str], bytes | None], SubprocessResult] | None = None,
    ) -> None:
        super().__init__()
        self._handler = handler
        self.recorded: list[tuple[list[str], bytes | None]] = []

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        self.calls.append(list(args))
        self.recorded.append((list(args), input_data))
        if self._handler is not None:
            return self._handler(args, input_data)
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")


def _make_test_app(
    runner: StubMacOSRunner,
    *,
    allowed_paths: Sequence[str | Path] | None = None,
) -> FastAPI:
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=runner,
        allowed_paths=allowed_paths,
    )
    app.include_router(system_router)
    return app


def _make_test_mcp(
    runner: StubMacOSRunner,
    *,
    allowed_paths: Sequence[str | Path] | None = None,
) -> FastMCP:
    mcp = FastMCP(name="test-macos-tools")
    register_macos_tools(
        mcp,
        spotlight_service=SpotlightService(subprocess_runner=runner, allowed_paths=allowed_paths),
        image_tools_service=ImageToolsService(subprocess_runner=runner, allowed_paths=allowed_paths),
        shortcuts_service=ShortcutsService(subprocess_runner=runner, allowed_paths=allowed_paths),
    )
    return mcp


async def test_rest_spotlight_search_and_metadata() -> None:
    mdls_sample = (
        b'kMDItemFSName = "notes.txt"\n'
        b"kMDItemFSSize = 1024\n"
        b"kMDItemAuthors = (\n"
        b'    "Alice",\n'
        b'    "Bob"\n'
        b")\n"
        b"kMDItemUnused = (null)\n"
    )

    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        if args[0] == "mdfind":
            return SubprocessResult(
                returncode=0,
                stdout=b"/Users/test/notes.txt\n/Users/test/todo.txt\n",
                stderr=b"",
            )
        if args[0] == "mdls":
            return SubprocessResult(returncode=0, stdout=mdls_sample, stderr=b"")
        return SubprocessResult(returncode=1, stdout=b"", stderr=b"unexpected command")

    runner = StubMacOSRunner(handler)
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/system/spotlight",
            json={
                "query": "kMDItemFSName == '*.txt'",
                "scope": "/Users/test",
                "limit": 1,
                "include_metadata": True,
                "metadata_keys": ["kMDItemFSName", "kMDItemFSSize"],
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 1
    assert body["matches"][0]["path"] == "/Users/test/notes.txt"
    assert body["matches"][0]["metadata"] == {
        "kMDItemFSName": "notes.txt",
        "kMDItemFSSize": 1024,
        "kMDItemAuthors": ["Alice", "Bob"],
        "kMDItemUnused": None,
    }
    assert runner.calls[0] == ["mdfind", "-onlyin", "/Users/test", "kMDItemFSName == '*.txt'"]
    assert runner.calls[1] == [
        "mdls",
        "-name",
        "kMDItemFSName",
        "-name",
        "kMDItemFSSize",
        "/Users/test/notes.txt",
    ]


async def test_rest_spotlight_validation_error() -> None:
    runner = StubMacOSRunner()
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post("/v1/system/spotlight", json={})

    assert res.status_code == 400
    assert res.json()["detail"]["error"]["code"] == "validation_error"


async def test_rest_resize_image_and_temp_cleanup() -> None:
    seen_paths: list[Path] = []

    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        out_idx = args.index("--out") + 1
        out_path = Path(args[out_idx])
        in_path = Path(args[out_idx - 2])
        seen_paths.extend([in_path, out_path])
        assert in_path.exists()
        out_path.write_bytes(b"fake-jpeg-bytes")
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    runner = StubMacOSRunner(handler)
    app = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/system/resize-image",
            files={"file": ("photo.png", b"fake-png", "image/png")},
            data={
                "width": "800",
                "height": "600",
                "crop_width": "400",
                "crop_height": "300",
                "output_format": "jpg",
            },
        )

    assert res.status_code == 200
    assert res.content == b"fake-jpeg-bytes"
    assert res.headers["content-type"] == "image/jpeg"
    assert 'filename="photo.jpg"' in res.headers["content-disposition"]
    assert runner.calls[0][:9] == [
        "sips",
        "-z",
        "600",
        "800",
        "-c",
        "300",
        "400",
        "-s",
        "format",
    ]
    assert runner.calls[0][9] == "jpeg"
    assert not seen_paths[0].exists()
    assert not seen_paths[1].exists()
    assert not seen_paths[0].parent.exists()


async def test_mcp_registers_only_kept_macos_tools() -> None:
    mcp = _make_test_mcp(StubMacOSRunner())
    async with Client(mcp) as client:
        tools = await client.list_tools()
        names = {t.name for t in tools}

    assert names == {"spotlight_search", "process_image", "run_shortcut"}


async def test_mcp_path_whitelist_enforced_and_allows_whitelisted(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()

    img_in = allowed_dir / "pic.png"
    img_in.write_bytes(b"png")
    outside_img = outside_dir / "secret.png"
    outside_img.write_bytes(b"png")

    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        if args[0] == "sips":
            out_path = Path(args[args.index("--out") + 1])
            out_path.write_bytes(b"img")
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    mcp_unconfigured = _make_test_mcp(StubMacOSRunner(handler), allowed_paths=None)
    async with Client(mcp_unconfigured) as client:
        res = await client.call_tool(
            "process_image",
            {"input_path": str(img_in), "max_size": 512},
        )
        payload = json.loads(res.content[0].text)
        assert payload["ok"] is False
        assert payload["error"]["code"] == "path_access_denied"

    mcp_configured = _make_test_mcp(StubMacOSRunner(handler), allowed_paths=[allowed_dir])
    async with Client(mcp_configured) as client:
        denied_res = await client.call_tool(
            "process_image",
            {"input_path": str(outside_img), "max_size": 512},
        )
        denied_payload = json.loads(denied_res.content[0].text)
        assert denied_payload["ok"] is False
        assert denied_payload["error"]["code"] == "path_access_denied"

        ok_res = await client.call_tool(
            "process_image",
            {"input_path": str(img_in), "max_size": 512, "output_format": "png"},
        )
        ok_payload = json.loads(ok_res.content[0].text)
        assert ok_payload["ok"] is True


async def test_mcp_spotlight_search_tool() -> None:
    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        return SubprocessResult(
            returncode=0,
            stdout=b"/Applications/Safari.app\n",
            stderr=b"",
        )

    mcp = _make_test_mcp(StubMacOSRunner(handler))
    async with Client(mcp) as client:
        res = await client.call_tool(
            "spotlight_search",
            {"query": "kMDItemFSName == 'Safari.app'"},
        )
    payload = json.loads(res.content[0].text)
    assert payload["ok"] is True
    assert payload["total"] == 1
    assert payload["matches"][0]["path"] == "/Applications/Safari.app"


async def test_mcp_shortcut_tcc_error_and_success(tmp_path: Path) -> None:
    def fail_handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        return SubprocessResult(
            returncode=1,
            stdout=b"",
            stderr=b"Error: Not authorized to send Apple events to Shortcuts (-1743).",
        )

    mcp_fail = _make_test_mcp(StubMacOSRunner(fail_handler), allowed_paths=[tmp_path])
    async with Client(mcp_fail) as client:
        shortcut_res = await client.call_tool(
            "run_shortcut",
            {"name": "Daily Summary", "input_text": "hello"},
        )
        shortcut_payload = json.loads(shortcut_res.content[0].text)
        assert shortcut_payload["ok"] is False
        assert shortcut_payload["error"]["code"] == "permission_denied"
        assert shortcut_payload["error"]["permission_type"] == "Automation / Shortcuts"
        assert "Automation" in shortcut_payload["error"]["system_settings_path"]
        assert len(shortcut_payload["error"]["instructions"]) >= 3

    def ok_handler(args: Sequence[str], input_data: bytes | None) -> SubprocessResult:
        assert input_data == b"ping"
        return SubprocessResult(returncode=0, stdout=b"pong\n", stderr=b"")

    runner = StubMacOSRunner(ok_handler)
    mcp_ok = _make_test_mcp(runner, allowed_paths=[tmp_path])
    async with Client(mcp_ok) as client:
        sc_res = await client.call_tool(
            "run_shortcut",
            {"name": "Echo", "input_text": "ping"},
        )
        sc_payload = json.loads(sc_res.content[0].text)
        assert sc_payload["ok"] is True
        assert sc_payload["stdout"] == "pong\n"
