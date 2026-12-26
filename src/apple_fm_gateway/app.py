"""FastAPI application factory, Scalar docs, health endpoint, and MCP mount."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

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
from apple_fm_gateway.routers.audio import get_tts_service  # noqa: F401
from apple_fm_gateway.routers.audio import router as audio_router
from apple_fm_gateway.routers.fm import get_fm_service  # noqa: F401
from apple_fm_gateway.routers.fm import router as fm_router
from apple_fm_gateway.routers.system import (  # noqa: F401
    get_image_tools_service,
    get_spotlight_service,
)
from apple_fm_gateway.routers.system import router as system_router
from apple_fm_gateway.routers.vision import get_swift_cli_service  # noqa: F401
from apple_fm_gateway.routers.vision import router as vision_router
from apple_fm_gateway.services.fm import FMService
from apple_fm_gateway.services.health import HealthResponse, HealthService
from apple_fm_gateway.services.image_tools import ImageToolsService
from apple_fm_gateway.services.shortcuts import ShortcutsService
from apple_fm_gateway.services.spotlight import SpotlightService
from apple_fm_gateway.services.swift_cli import SwiftCLIService
from apple_fm_gateway.services.tts import TTSService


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
    allowed_paths: Sequence[str | Path] | None = None,
) -> FastAPI:
    """Create and configure the Apple FM Local Gateway ASGI application."""
    resolved_fm_backend: FMBackend = fm_backend or AppleFMBackend()
    resolved_runner: SubprocessRunner = subprocess_runner or AsyncSubprocessRunner()
    health_service = HealthService(
        fm_backend=resolved_fm_backend,
        subprocess_runner=resolved_runner,
        apple_cli_path=apple_cli_path,
    )
    fm_service = FMService(fm_backend=resolved_fm_backend)
    tts_service = TTSService(subprocess_runner=resolved_runner)
    swift_cli_service = SwiftCLIService(
        subprocess_runner=resolved_runner,
        cli_path=apple_cli_path,
        allowed_paths=allowed_paths,
    )
    spotlight_service = SpotlightService(
        subprocess_runner=resolved_runner,
        allowed_paths=allowed_paths,
    )
    image_tools_service = ImageToolsService(
        subprocess_runner=resolved_runner,
        allowed_paths=allowed_paths,
    )
    shortcuts_service = ShortcutsService(
        subprocess_runner=resolved_runner,
        allowed_paths=allowed_paths,
    )
    mcp = create_mcp_server(
        health_service=health_service,
        fm_service=fm_service,
        tts_service=tts_service,
        swift_cli_service=swift_cli_service,
        spotlight_service=spotlight_service,
        image_tools_service=image_tools_service,
        shortcuts_service=shortcuts_service,
    )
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
    application.state.fm_service = fm_service
    application.state.tts_service = tts_service
    application.state.swift_cli_service = swift_cli_service
    application.state.spotlight_service = spotlight_service
    application.state.image_tools_service = image_tools_service
    application.state.shortcuts_service = shortcuts_service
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

    application.include_router(fm_router)
    application.include_router(audio_router)
    application.include_router(vision_router)
    application.include_router(system_router)
    application.mount("/mcp", mcp_app)

    return application


app = create_app()
