"""End-to-end application wiring tests for REST routes, MCP tools, and apple-cli discovery."""

from __future__ import annotations

import httpx
from fastmcp import Client
from tests.conftest import FakeFMBackend, FakeSubprocessRunner

from apple_fm_gateway.app import (
    create_app,
    get_fm_service,
    get_image_tools_service,
    get_spotlight_service,
    get_swift_cli_service,
    get_tts_service,
)
from apple_fm_gateway.backends import discover_apple_cli_path
from apple_fm_gateway.services.health import HealthService
from apple_fm_gateway.services.swift_cli import SwiftCLIService

EXPECTED_REST_PATHS = {
    "/health",
    "/v1/models",
    "/v1/tokens/count",
    "/v1/chat/completions",
    "/v1/audio/speech",
    "/v1/vision/ocr",
    "/v1/vision/barcode",
    "/v1/vision/remove-bg",
    "/v1/vision/document",
    "/v1/documents/extract",
    "/v1/system/spotlight",
    "/v1/system/resize-image",
}

REMOVED_REST_PATHS = {
    "/v1/documents/pdf",
    "/v1/system/convert-doc",
}

EXPECTED_MCP_TOOLS = {
    "chat",
    "text_to_speech",
    "ocr_image",
    "detect_barcodes",
    "remove_background",
    "parse_document",
    "extract_document",
    "spotlight_search",
    "process_image",
    "run_shortcut",
}

REMOVED_MCP_TOOLS = {
    "health_check",
    "get_model_info",
    "count_tokens",
    "extract_pdf",
    "convert_document",
    "take_screenshot",
    "clipboard_read",
    "clipboard_write",
}


async def test_create_app_wires_all_rest_routes_in_openapi() -> None:
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=FakeSubprocessRunner(),
    )

    assert app.state.fm_service is not None
    assert app.state.tts_service is not None
    assert app.state.swift_cli_service is not None
    assert app.state.spotlight_service is not None
    assert app.state.image_tools_service is not None
    assert app.state.shortcuts_service is not None
    assert callable(get_fm_service)
    assert callable(get_tts_service)
    assert callable(get_swift_cli_service)
    assert callable(get_spotlight_service)
    assert callable(get_image_tools_service)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/openapi.json")

    assert res.status_code == 200
    paths = set(res.json()["paths"].keys())
    assert EXPECTED_REST_PATHS.issubset(paths)
    assert paths.isdisjoint(REMOVED_REST_PATHS)


async def test_create_app_wires_all_mcp_tools_and_mount() -> None:
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=FakeSubprocessRunner(),
    )

    async with Client(app.state.mcp) as mcp_client:
        tools = await mcp_client.list_tools()
        tool_names = {t.name for t in tools}
        assert tool_names == EXPECTED_MCP_TOOLS
        assert tool_names.isdisjoint(REMOVED_MCP_TOOLS)

    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        init_res = await client.post(
            "/mcp/",
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "wiring-test", "version": "0.1.0"},
                },
            },
        )
        assert init_res.status_code == 200
        session_id = init_res.headers.get("mcp-session-id")
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if session_id:
            headers["mcp-session-id"] = session_id

        list_res = await client.post(
            "/mcp/",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert list_res.status_code == 200
        assert "chat" in list_res.text
        assert "spotlight_search" in list_res.text
        assert "ocr_image" in list_res.text
        assert "health_check" not in list_res.text


async def test_apple_cli_auto_discovery_precedence(monkeypatch) -> None:
    monkeypatch.delenv("APPLE_CLI_PATH", raising=False)

    release_candidate = "swift/apple-cli/.build/release/apple-cli"
    debug_candidate = "swift/apple-cli/.build/debug/apple-cli"

    # 1. PATH fallback when no build artifact exists
    runner_path = FakeSubprocessRunner(
        which_map={"apple-cli": "/usr/local/bin/apple-cli"},
        executables={"/usr/local/bin/apple-cli": True},
    )
    assert discover_apple_cli_path(None, runner_path) == "/usr/local/bin/apple-cli"

    # 2. Debug build preferred over PATH
    runner_debug = FakeSubprocessRunner(
        which_map={"apple-cli": "/usr/local/bin/apple-cli"},
        executables={
            debug_candidate: True,
            "/usr/local/bin/apple-cli": True,
        },
    )
    assert discover_apple_cli_path(None, runner_debug) == debug_candidate

    # 3. Release build preferred over debug build and PATH
    runner_release = FakeSubprocessRunner(
        which_map={"apple-cli": "/usr/local/bin/apple-cli"},
        executables={
            release_candidate: True,
            debug_candidate: True,
            "/usr/local/bin/apple-cli": True,
        },
    )
    assert discover_apple_cli_path(None, runner_release) == release_candidate

    # 4. APPLE_CLI_PATH env overrides build artifacts
    monkeypatch.setenv("APPLE_CLI_PATH", "/custom/env/apple-cli")
    assert discover_apple_cli_path(None, runner_release) == "/custom/env/apple-cli"

    # 5. Explicit arg overrides APPLE_CLI_PATH env
    assert discover_apple_cli_path("/explicit/apple-cli", runner_release) == "/explicit/apple-cli"

    # Verify HealthService and SwiftCLIService both use this resolution
    monkeypatch.delenv("APPLE_CLI_PATH", raising=False)
    health_svc = HealthService(
        fm_backend=FakeFMBackend(),
        subprocess_runner=runner_release,
    )
    health_res = await health_svc.check()
    assert health_res.apple_cli.available is True
    assert health_res.apple_cli.path == release_candidate

    cli_svc = SwiftCLIService(subprocess_runner=runner_release)
    assert cli_svc._resolve_cli_path() == release_candidate
