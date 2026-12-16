"""FastAPI application factory, Scalar docs, health endpoint, and MCP mount."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from scalar_fastapi import get_scalar_api_reference

from apple_fm_gateway import __version__
from apple_fm_gateway.backends import (
    AppleFMBackend,
    AsyncSubprocessRunner,
    FMBackend,
    SubprocessRunner,
)
from apple_fm_gateway.mcp import create_mcp_server
from apple_fm_gateway.services.health import HealthResponse, HealthService


def get_fm_backend(request: Request) -> FMBackend:
    """FastAPI dependency returning the configured ``FMBackend``."""
    return request.app.state.fm_backend


def get_subprocess_runner(request: Request) -> SubprocessRunner:
    """FastAPI dependency returning the configured ``SubprocessRunner``."""
    return request.app.state.subprocess_runner


def get_health_service(request: Request) -> HealthService:
    """FastAPI dependency returning the shared ``HealthService``."""
    return request.app.state.health_service


def create_app(
    *,
    fm_backend: FMBackend | None = None,
    subprocess_runner: SubprocessRunner | None = None,
    apple_cli_path: str | None = None,
) -> FastAPI:
    """Create and configure the Apple FM Local Gateway ASGI application."""
    resolved_fm_backend: FMBackend = fm_backend or AppleFMBackend()
    resolved_runner: SubprocessRunner = subprocess_runner or AsyncSubprocessRunner()
    health_service = HealthService(
        fm_backend=resolved_fm_backend,
        subprocess_runner=resolved_runner,
        apple_cli_path=apple_cli_path,
    )
    mcp = create_mcp_server(health_service=health_service)
    mcp_app = mcp.http_app(path="/")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with mcp_app.lifespan(mcp_app):
            yield

    application = FastAPI(
        title="Apple FM Local Gateway",
        version=__version__,
        description=(
            "Local Apple Foundation Models gateway exposing an OpenAI-compatible "
            "REST API, native Apple tools, Scalar API docs, and a FastMCP server."
        ),
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    application.state.fm_backend = resolved_fm_backend
    application.state.subprocess_runner = resolved_runner
    application.state.health_service = health_service
    application.state.mcp = mcp

    @application.get("/docs", include_in_schema=False, response_class=HTMLResponse)
    async def scalar_docs() -> HTMLResponse:
        return get_scalar_api_reference(
            openapi_url=application.openapi_url,
            title=application.title,
        )

    @application.get("/health", response_model=HealthResponse, tags=["System"])
    async def health(
        service: HealthService = Depends(get_health_service),
    ) -> HealthResponse:
        """Check macOS version, ``apple-fm-sdk`` availability, and ``apple-cli`` status."""
        return await service.check()

    application.mount("/mcp", mcp_app)

    return application


app = create_app()
