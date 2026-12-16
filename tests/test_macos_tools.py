"""Contract tests for Tickets 07 & 08: macOS file, image, and desktop automation tools."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastmcp import Client, FastMCP

from apple_fm_gateway.app import create_app
from apple_fm_gateway.backends import SubprocessResult
from apple_fm_gateway.mcp_tools.macos import register_macos_tools
from apple_fm_gateway.routers.system import router as system_router
from apple_fm_gateway.services.macos_tools import MacOSToolsService
from tests.conftest import FakeFMBackend, FakeSubprocessRunner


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
) -> tuple[FastAPI, MacOSToolsService]:
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=runner,
    )
    service = MacOSToolsService(
        subprocess_runner=runner,
        allowed_paths=allowed_paths,
    )
    app.state.macos_tools_service = service
    app.include_router(system_router)
    return app, service


def _make_test_mcp(
    runner: StubMacOSRunner,
    *,
    allowed_paths: Sequence[str | Path] | None = None,
) -> FastMCP:
    mcp = FastMCP(name="test-macos-tools")
    service = MacOSToolsService(
        subprocess_runner=runner,
        allowed_paths=allowed_paths,
    )
    register_macos_tools(mcp, service)
    return mcp


# ---------------------------------------------------------------------------
# Ticket 07: REST API tests
# ---------------------------------------------------------------------------


async def test_rest_spotlight_search_and_metadata() -> None:
    mdls_sample = (
        'kMDItemFSName = "notes.txt"\n'
        "kMDItemFSSize = 1024\n"
        "kMDItemAuthors = (\n"
        '    "Alice",\n'
        '    "Bob"\n'
        ")\n"
        "kMDItemUnused = (null)\n"
    ).encode("utf-8")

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
    app, _ = _make_test_app(runner)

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
    app, _ = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post("/v1/system/spotlight", json={})

    assert res.status_code == 400
    assert res.json()["detail"]["error"]["code"] == "validation_error"


async def test_rest_convert_doc_and_temp_cleanup() -> None:
    seen_paths: list[Path] = []

    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        out_idx = args.index("-output") + 1
        out_path = Path(args[out_idx])
        in_path = Path(args[-1])
        seen_paths.extend([in_path, out_path])
        assert in_path.exists()
        out_path.write_bytes(b"converted plain text")
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    runner = StubMacOSRunner(handler)
    app, _ = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/system/convert-doc",
            files={"file": ("report.docx", b"fake-docx-bytes", "application/octet-stream")},
            data={"output_format": "txt"},
        )

    assert res.status_code == 200
    assert res.content == b"converted plain text"
    assert "text/plain" in res.headers["content-type"]
    assert 'filename="report.txt"' in res.headers["content-disposition"]
    assert runner.calls[0][:3] == ["textutil", "-convert", "txt"]
    assert len(seen_paths) == 2
    assert not seen_paths[0].exists()
    assert not seen_paths[1].exists()
    assert not seen_paths[0].parent.exists()


async def test_rest_convert_doc_cleans_temp_on_failure() -> None:
    seen_dirs: list[Path] = []

    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        in_path = Path(args[-1])
        seen_dirs.append(in_path.parent)
        return SubprocessResult(returncode=1, stdout=b"", stderr=b"textutil error")

    runner = StubMacOSRunner(handler)
    app, _ = _make_test_app(runner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/system/convert-doc",
            files={"file": ("bad.rtf", b"corrupt", "application/rtf")},
            data={"output_format": "html"},
        )

    assert res.status_code == 500
    assert res.json()["detail"]["error"]["code"] == "command_failed"
    assert len(seen_dirs) == 1
    assert not seen_dirs[0].exists()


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
    app, _ = _make_test_app(runner)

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


# ---------------------------------------------------------------------------
# Tickets 07 & 08: MCP Tools & Whitelist & TCC Error Translation
# ---------------------------------------------------------------------------


async def test_mcp_registers_all_seven_tools() -> None:
    mcp = _make_test_mcp(StubMacOSRunner())
    async with Client(mcp) as client:
        tools = await client.list_tools()
        names = {t.name for t in tools}

    assert {
        "spotlight_search",
        "convert_document",
        "process_image",
        "take_screenshot",
        "run_shortcut",
        "clipboard_read",
        "clipboard_write",
    }.issubset(names)


async def test_mcp_path_whitelist_enforced_and_allows_whitelisted(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()

    src_doc = allowed_dir / "doc.txt"
    src_doc.write_text("hello", encoding="utf-8")
    outside_doc = outside_dir / "secret.txt"
    outside_doc.write_text("secret", encoding="utf-8")

    def handler(args: Sequence[str], _input: bytes | None) -> SubprocessResult:
        if args[0] == "textutil":
            out_path = Path(args[args.index("-output") + 1])
            out_path.write_text("<p>hello</p>", encoding="utf-8")
        elif args[0] == "sips":
            out_path = Path(args[args.index("--out") + 1])
            out_path.write_bytes(b"img")
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    # 1. No allowed_paths configured -> explicitly denied
    mcp_unconfigured = _make_test_mcp(StubMacOSRunner(handler), allowed_paths=None)
    async with Client(mcp_unconfigured) as client:
        res = await client.call_tool(
            "convert_document",
            {"input_path": str(src_doc), "output_format": "html"},
        )
        payload = json.loads(res.content[0].text)
        assert payload["ok"] is False
        assert payload["error"]["code"] == "path_access_denied"

    # 2. Configured whitelist -> outside denied, inside allowed
    mcp_configured = _make_test_mcp(StubMacOSRunner(handler), allowed_paths=[allowed_dir])
    async with Client(mcp_configured) as client:
        denied_res = await client.call_tool(
            "convert_document",
            {"input_path": str(outside_doc), "output_format": "html"},
        )
        denied_payload = json.loads(denied_res.content[0].text)
        assert denied_payload["ok"] is False
        assert denied_payload["error"]["code"] == "path_access_denied"

        ok_res = await client.call_tool(
            "convert_document",
            {"input_path": str(src_doc), "output_format": "html"},
        )
        ok_payload = json.loads(ok_res.content[0].text)
        assert ok_payload["ok"] is True
        assert ok_payload["output_format"] == "html"
        assert ok_payload["output_path"] == str(allowed_dir / "doc.html")

        img_in = allowed_dir / "pic.png"
        img_in.write_bytes(b"png")
        img_res = await client.call_tool(
            "process_image",
            {"input_path": str(img_in), "max_size": 512, "output_format": "png"},
        )
        img_payload = json.loads(img_res.content[0].text)
        assert img_payload["ok"] is True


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


async def test_mcp_screenshot_and_shortcuts_tcc_errors_and_isolation(tmp_path: Path) -> None:
    def handler(args: Sequence[str], input_data: bytes | None) -> SubprocessResult:
        if args[0] == "screencapture":
            return SubprocessResult(
                returncode=1,
                stdout=b"",
                stderr=b"could not create image from display (Screen Recording permission denied)",
            )
        if args[0] == "shortcuts":
            return SubprocessResult(
                returncode=1,
                stdout=b"",
                stderr=b"Error: Not authorized to send Apple events to Shortcuts (-1743).",
            )
        if args[0] == "pbpaste":
            return SubprocessResult(returncode=0, stdout=b"clipboard text", stderr=b"")
        if args[0] == "pbcopy":
            assert input_data == b"new text"
            return SubprocessResult(returncode=0, stdout=b"", stderr=b"")
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    runner = StubMacOSRunner(handler)
    mcp = _make_test_mcp(runner, allowed_paths=[tmp_path])

    async with Client(mcp) as client:
        shot_res = await client.call_tool(
            "take_screenshot",
            {"output_path": str(tmp_path / "shot.png")},
        )
        shot_payload = json.loads(shot_res.content[0].text)
        assert shot_payload["ok"] is False
        assert shot_payload["error"]["code"] == "permission_denied"
        assert shot_payload["error"]["permission_type"] == "Screen Recording"
        assert "Screen & System Audio Recording" in shot_payload["error"]["system_settings_path"]
        assert len(shot_payload["error"]["instructions"]) >= 3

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

        # Other tools remain completely unaffected
        read_res = await client.call_tool("clipboard_read", {})
        read_payload = json.loads(read_res.content[0].text)
        assert read_payload == {"ok": True, "content": "clipboard text"}

        write_res = await client.call_tool("clipboard_write", {"content": "new text"})
        write_payload = json.loads(write_res.content[0].text)
        assert write_payload == {"ok": True, "bytes_written": 8}


async def test_mcp_screenshot_and_shortcut_success(tmp_path: Path) -> None:
    def handler(args: Sequence[str], input_data: bytes | None) -> SubprocessResult:
        if args[0] == "screencapture":
            out_path = Path(args[-1])
            out_path.write_bytes(b"png-bytes")
            return SubprocessResult(returncode=0, stdout=b"", stderr=b"")
        if args[0] == "shortcuts":
            assert input_data == b"ping"
            return SubprocessResult(returncode=0, stdout=b"pong\n", stderr=b"")
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    runner = StubMacOSRunner(handler)
    mcp = _make_test_mcp(runner, allowed_paths=[tmp_path])

    async with Client(mcp) as client:
        shot_res = await client.call_tool(
            "take_screenshot",
            {"output_path": str(tmp_path / "ok.png"), "region": "0,0,100,100"},
        )
        shot_payload = json.loads(shot_res.content[0].text)
        assert shot_payload["ok"] is True
        assert shot_payload["size_bytes"] == 9
        assert "-R" in runner.calls[0]

        sc_res = await client.call_tool(
            "run_shortcut",
            {"name": "Echo", "input_text": "ping"},
        )
        sc_payload = json.loads(sc_res.content[0].text)
        assert sc_payload["ok"] is True
        assert sc_payload["stdout"] == "pong\n"
