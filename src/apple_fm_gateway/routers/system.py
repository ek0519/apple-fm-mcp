"""FastAPI router for macOS Spotlight search and image processing."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from apple_fm_gateway.services.image_tools import ImageToolsService
from apple_fm_gateway.services.macos_common import MacOSToolsError
from apple_fm_gateway.services.spotlight import SpotlightSearchResult, SpotlightService

router = APIRouter(tags=["System"])


def get_spotlight_service(request: Request) -> SpotlightService:
    """FastAPI dependency returning the shared ``SpotlightService``."""
    service = getattr(request.app.state, "spotlight_service", None)
    if service is not None:
        return service
    return SpotlightService(subprocess_runner=request.app.state.subprocess_runner)


def get_image_tools_service(request: Request) -> ImageToolsService:
    """FastAPI dependency returning the shared ``ImageToolsService``."""
    service = getattr(request.app.state, "image_tools_service", None)
    if service is not None:
        return service
    return ImageToolsService(subprocess_runner=request.app.state.subprocess_runner)


class SpotlightRequest(BaseModel):
    """Request payload for ``POST /v1/system/spotlight``."""

    query: str | None = Field(
        default=None,
        description="Spotlight query string passed to mdfind.",
    )
    path: str | None = Field(
        default=None,
        description="Specific file path to inspect with mdls.",
    )
    scope: str | None = Field(
        default=None,
        description="Optional directory scope passed to mdfind -onlyin.",
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=500,
        description="Maximum number of Spotlight matches to return.",
    )
    include_metadata: bool = Field(
        default=False,
        description="Whether to run mdls for each mdfind match.",
    )
    metadata_keys: list[str] | None = Field(
        default=None,
        description="Optional list of mdls metadata keys to fetch.",
    )


@router.post("/v1/system/spotlight", response_model=SpotlightSearchResult)
async def spotlight_search(
    payload: SpotlightRequest,
    service: SpotlightService = Depends(get_spotlight_service),
) -> SpotlightSearchResult:
    """Search files via Spotlight (``mdfind``) and/or query metadata (``mdls``)."""
    try:
        return await service.spotlight_search(
            query=payload.query,
            path=payload.path,
            scope=payload.scope,
            limit=payload.limit,
            include_metadata=payload.include_metadata,
            metadata_keys=payload.metadata_keys,
        )
    except MacOSToolsError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": exc.to_dict()},
        ) from exc


@router.post("/v1/system/resize-image")
async def resize_image(
    file: UploadFile = File(...),
    width: int | None = Form(default=None),
    height: int | None = Form(default=None),
    max_size: int | None = Form(default=None),
    crop_width: int | None = Form(default=None),
    crop_height: int | None = Form(default=None),
    output_format: str | None = Form(default=None),
    service: ImageToolsService = Depends(get_image_tools_service),
) -> Response:
    """Resize, crop, or convert an uploaded image via ``sips``."""
    try:
        data = await file.read()
        processed, out_filename, media_type = await service.process_image_bytes(
            data=data,
            filename=file.filename or "image.png",
            width=width,
            height=height,
            max_size=max_size,
            crop_width=crop_width,
            crop_height=crop_height,
            output_format=output_format,
        )
        return Response(
            content=processed,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{out_filename}"',
            },
        )
    except MacOSToolsError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": exc.to_dict()},
        ) from exc
    finally:
        await file.close()
