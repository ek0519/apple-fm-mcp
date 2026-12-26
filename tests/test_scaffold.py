"""Tests for service scaffold, /docs (Scalar), /health, /mcp, and backend seams."""

from __future__ import annotations

import httpx
from fastmcp import Client
from tests.conftest import FakeFMBackend, FakeSubprocessRunner

from apple_fm_gateway.app import create_app, get_health_service
from apple_fm_gateway.backends import AppleFMBackend, FMBackend, SubprocessRunner
from apple_fm_gateway.services.health import HealthService


def test_fake_backends_satisfy_protocols() -> None:
    assert isinstance(FakeFMBackend(), FMBackend)
    assert isinstance(FakeSubprocessRunner(), SubprocessRunner)


async def test_scalar_docs_and_openapi_routes() -> None:
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=FakeSubprocessRunner(),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        docs_res = await client.get("/docs")
        assert docs_res.status_code == 200
        assert "text/html" in docs_res.headers["content-type"]
        assert "@scalar/api-reference" in docs_res.text

        redoc_res = await client.get("/redoc")
        assert redoc_res.status_code == 404

        openapi_res = await client.get("/openapi.json")
        assert openapi_res.status_code == 200
        schema = openapi_res.json()
        assert "/health" in schema["paths"]


async def test_health_ok_with_fake_backends() -> None:
    cli_path = "/usr/local/bin/apple-cli"
    fm_backend = FakeFMBackend(available=True, sdk_installed=True, reason=None)
    runner = FakeSubprocessRunner(
        which_map={"apple-cli": cli_path},
        executables={cli_path: True},
    )
    app = create_app(fm_backend=fm_backend, subprocess_runner=runner)

    assert app.state.fm_backend is fm_backend
    assert app.state.subprocess_runner is runner

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/health")

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert isinstance(body["macos"]["system"], str)
    assert body["apple_fm_sdk"] == {
        "available": True,
        "sdk_installed": True,
        "reason": None,
    }
    assert body["apple_cli"] == {
        "available": True,
        "executable": True,
        "path": cli_path,
    }


async def test_health_degraded_when_sdk_and_cli_missing() -> None:
    app = create_app(
        fm_backend=FakeFMBackend(
            available=False,
            sdk_installed=False,
            reason="apple-fm-sdk is not installed",
        ),
        subprocess_runner=FakeSubprocessRunner(),
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/health")

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "degraded"
    assert body["apple_fm_sdk"]["available"] is False
    assert body["apple_fm_sdk"]["sdk_installed"] is False
    assert body["apple_fm_sdk"]["reason"] == "apple-fm-sdk is not installed"
    assert body["apple_cli"] == {
        "available": False,
        "executable": False,
        "path": None,
    }


async def test_fastapi_dependency_override_hook() -> None:
    app = create_app(
        fm_backend=FakeFMBackend(available=False, sdk_installed=False),
        subprocess_runner=FakeSubprocessRunner(),
    )
    override_service = HealthService(
        fm_backend=FakeFMBackend(available=True, sdk_installed=True),
        subprocess_runner=FakeSubprocessRunner(
            which_map={"apple-cli": "/opt/bin/apple-cli"},
            executables={"/opt/bin/apple-cli": True},
        ),
    )
    app.dependency_overrides[get_health_service] = lambda: override_service

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/health")

    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.json()["apple_cli"]["path"] == "/opt/bin/apple-cli"


async def test_apple_fm_backend_handles_missing_sdk_lazily() -> None:
    backend = AppleFMBackend()
    avail = await backend.check_availability()
    assert isinstance(avail.available, bool)
    assert isinstance(avail.sdk_installed, bool)


async def test_fastmcp_in_memory_client_shares_service_layer() -> None:
    cli_path = "/usr/local/bin/apple-cli"
    app = create_app(
        fm_backend=FakeFMBackend(available=True, sdk_installed=True),
        subprocess_runner=FakeSubprocessRunner(
            which_map={"apple-cli": cli_path},
            executables={cli_path: True},
        ),
    )

    async with Client(app.state.mcp) as mcp_client:
        tools = await mcp_client.list_tools()
        tool_names = {t.name for t in tools}
        assert "chat" in tool_names
        assert "health_check" not in tool_names

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/health")
        assert res.status_code == 200
        payload = res.json()
        assert payload["status"] == "ok"
        assert payload["apple_cli"]["path"] == cli_path
        assert payload["apple_fm_sdk"]["available"] is True


async def test_mcp_mount_endpoint_responds_with_lifespan() -> None:
    app = create_app(
        fm_backend=FakeFMBackend(),
        subprocess_runner=FakeSubprocessRunner(),
    )
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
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
                    "clientInfo": {"name": "test-client", "version": "0.1.0"},
                },
            },
        )
    assert res.status_code == 200
