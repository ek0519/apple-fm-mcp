"""Tests for document structure parsing and PDF extraction (REST, MCP, temp cleanup)."""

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
from apple_fm_gateway.services.swift_cli import SwiftCLIError, SwiftCLIService
from tests.conftest import FakeSubprocessRunner

CLI_PATH = "/usr/local/bin/apple-cli"


class DocFakeSubprocessRunner(FakeSubprocessRunner):
    """Test ``SubprocessRunner`` recording temp input existence for document/PDF calls."""

    def __init__(
        self,
        handler: Callable[[Sequence[str]], SubprocessResult] | None = None,
    ) -> None:
        super().__init__(
            which_map={"apple-cli": CLI_PATH},
            executables={CLI_PATH: True},
        )
        self._handler = handler
        self.observed_input_exists: list[bool] = []
        self.observed_timeouts: list[float | None] = []

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        self.calls.append(list(args))
        self.observed_timeouts.append(timeout)
        if len(args) >= 3:
            self.observed_input_exists.append(Path(args[2]).is_file())
        if self._handler is not None:
            return self._handler(args)
        return SubprocessResult(returncode=0, stdout=b'{"ok":true,"data":{}}', stderr=b"")


def _build_app(service: SwiftCLIService) -> FastAPI:
    app = FastAPI()
    app.state.swift_cli_service = service
    app.include_router(vision_router)
    return app


def _build_mcp(service: SwiftCLIService) -> FastMCP:
    mcp = FastMCP(name="document-pdf-test")
    register_vision_tools(mcp, service)
    return mcp


async def test_rest_vision_document_success_and_temp_cleanup() -> None:
    doc_payload = {
        "ok": True,
        "data": {
            "text": "Invoice #101\nItem Price\nApple $2\n- Paid",
            "paragraphs": [
                {
                    "text": "Invoice #101",
                    "bounding_box": {"x": 0.1, "y": 0.8, "width": 0.4, "height": 0.05},
                }
            ],
            "tables": [
                {
                    "rows": [
                        [
                            {"text": "Item", "row": 0, "column": 0},
                            {"text": "Price", "row": 0, "column": 1},
                        ],
                        [
                            {"text": "Apple", "row": 1, "column": 0},
                            {"text": "$2", "row": 1, "column": 1},
                        ],
                    ],
                    "bounding_box": {"x": 0.1, "y": 0.4, "width": 0.8, "height": 0.3},
                }
            ],
            "lists": [
                {
                    "items": [{"marker": "-", "text": "Paid"}],
                    "bounding_box": {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.1},
                }
            ],
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(doc_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/vision/document",
            files={"file": ("invoice.png", b"fake-doc-image", "image/png")},
        )

    assert res.status_code == 200
    body = res.json()
    assert len(body["paragraphs"]) == 1
    assert body["tables"][0]["rows"][1][0]["text"] == "Apple"
    assert body["lists"][0]["items"][0] == {"marker": "-", "text": "Paid"}

    cmd = runner.calls[0]
    assert cmd[:2] == [CLI_PATH, "document"]
    assert runner.observed_input_exists == [True]
    assert not Path(cmd[2]).exists()


async def test_rest_documents_pdf_with_pages_and_ocr_fallback() -> None:
    pdf_payload = {
        "ok": True,
        "data": {
            "page_count": 5,
            "text": "Page 1 text\nScanned page 2",
            "pages": [
                {"page_number": 1, "text": "Page 1 text", "used_ocr": False},
                {"page_number": 2, "text": "Scanned page 2", "used_ocr": True},
            ],
            "metadata": {
                "title": "Annual Report",
                "author": "Apple FM",
                "subject": None,
                "creator": "Pages",
                "producer": "macOS Quartz",
            },
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(pdf_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/pdf",
            files={"file": ("report.pdf", b"%PDF-1.4 fake", "application/pdf")},
            data={
                "pages": "1-2",
                "ocr_fallback": "true",
                "langs": "zh-Hant, en-US",
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["page_count"] == 5
    assert body["pages"][1]["used_ocr"] is True
    assert body["metadata"]["title"] == "Annual Report"

    cmd = runner.calls[0]
    assert cmd[:2] == [CLI_PATH, "pdf"]
    assert cmd[2].endswith(".pdf")
    assert cmd[3:] == ["--pages", "1-2", "--ocr-fallback", "--langs", "zh-Hant,en-US"]
    assert runner.observed_input_exists == [True]
    assert not Path(cmd[2]).exists()


async def test_rest_documents_pdf_error_and_temp_cleanup() -> None:
    err_payload = {
        "ok": False,
        "error": {"code": "INVALID_PDF", "message": "Failed to open PDF document"},
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=1,
            stdout=json.dumps(err_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/pdf",
            files={"file": ("corrupt.pdf", b"not-a-pdf", "application/pdf")},
        )

    assert res.status_code == 400
    assert res.json()["detail"]["code"] == "INVALID_PDF"
    assert not Path(runner.calls[0][2]).exists()


async def test_mcp_parse_document_and_extract_pdf_with_whitelist(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "docs"
    forbidden_dir = tmp_path / "private"
    allowed_dir.mkdir()
    forbidden_dir.mkdir()

    doc_img = allowed_dir / "page.png"
    doc_img.write_bytes(b"png")
    pdf_file = allowed_dir / "manual.pdf"
    pdf_file.write_bytes(b"%PDF-1.4")
    secret_pdf = forbidden_dir / "secret.pdf"
    secret_pdf.write_bytes(b"%PDF-1.4")

    def handler(args: Sequence[str]) -> SubprocessResult:
        if args[1] == "document":
            data = {
                "text": "Heading",
                "paragraphs": [{"text": "Heading", "bounding_box": {"x": 0, "y": 0, "width": 1, "height": 1}}],
                "tables": [],
                "lists": [],
            }
        elif args[1] == "pdf":
            data = {
                "page_count": 2,
                "text": "Manual text",
                "pages": [{"page_number": 1, "text": "Manual text", "used_ocr": False}],
                "metadata": {"title": "Manual"},
            }
        else:
            raise AssertionError(f"Unexpected command: {args}")
        return SubprocessResult(
            returncode=0,
            stdout=json.dumps({"ok": True, "data": data}).encode("utf-8"),
            stderr=b"",
        )

    runner = DocFakeSubprocessRunner(handler)
    mcp = _build_mcp(SwiftCLIService(subprocess_runner=runner, allowed_paths=[allowed_dir]))

    async with Client(mcp) as client:
        tools = {t.name for t in await client.list_tools()}
        assert {"parse_document", "extract_pdf"} <= tools

        doc_res = await client.call_tool("parse_document", {"image_path": str(doc_img)})
        assert json.loads(doc_res.content[0].text)["text"] == "Heading"

        pdf_res = await client.call_tool(
            "extract_pdf",
            {"pdf_path": str(pdf_file), "pages": "1", "ocr_fallback": True},
        )
        assert json.loads(pdf_res.content[0].text)["metadata"]["title"] == "Manual"

        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool("extract_pdf", {"pdf_path": str(secret_pdf)})

    assert len(runner.calls) == 2
    assert runner.calls[1][2:] == [str(pdf_file.resolve()), "--pages", "1", "--ocr-fallback"]


@pytest.mark.parametrize("mode", ["auto", "digital", "ocr"])
async def test_rest_documents_pdf_modes_and_min_digital_chars(mode: str) -> None:
    pdf_payload = {
        "ok": True,
        "data": {
            "page_count": 2,
            "text": "Page 1\nPage 2",
            "detected_type": "mixed",
            "extraction_method": "ocr" if mode == "ocr" else "mixed",
            "pages": [
                {
                    "page_number": 1,
                    "text": "Page 1",
                    "used_ocr": mode == "ocr",
                    "detected_type": "digital",
                    "extraction_method": "ocr" if mode == "ocr" else "digital",
                },
                {
                    "page_number": 2,
                    "text": "Page 2",
                    "used_ocr": mode in ("auto", "ocr"),
                    "detected_type": "scanned",
                    "extraction_method": "ocr" if mode in ("auto", "ocr") else "digital",
                },
            ],
            "metadata": {},
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(pdf_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/pdf",
            files={"file": ("doc.pdf", b"%PDF-1.4 fake", "application/pdf")},
            data={"mode": mode, "min_digital_chars": "50"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["detected_type"] == "mixed"
    assert body["pages"][0]["detected_type"] == "digital"
    assert body["pages"][1]["detected_type"] == "scanned"
    assert runner.calls[0][3:] == ["--mode", mode, "--min-digital-chars", "50"]


async def test_rest_documents_pdf_mode_and_ocr_fallback_precedence() -> None:
    pdf_payload = {
        "ok": True,
        "data": {
            "page_count": 1,
            "text": "Embedded",
            "detected_type": "digital",
            "extraction_method": "digital",
            "pages": [
                {
                    "page_number": 1,
                    "text": "Embedded",
                    "used_ocr": False,
                    "detected_type": "digital",
                    "extraction_method": "digital",
                }
            ],
            "metadata": {},
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(pdf_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/pdf",
            files={"file": ("doc.pdf", b"%PDF-1.4", "application/pdf")},
            data={"mode": "digital", "ocr_fallback": "true"},
        )

    assert res.status_code == 200
    assert runner.calls[0][3:] == ["--mode", "digital", "--ocr-fallback"]


async def test_documents_pdf_invalid_mode_and_negative_min_digital_chars() -> None:
    runner = DocFakeSubprocessRunner()
    service = SwiftCLIService(subprocess_runner=runner)
    app = _build_app(service)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        bad_mode = await client.post(
            "/v1/documents/pdf",
            files={"file": ("doc.pdf", b"%PDF-1.4", "application/pdf")},
            data={"mode": "hybrid"},
        )
        bad_chars = await client.post(
            "/v1/documents/pdf",
            files={"file": ("doc.pdf", b"%PDF-1.4", "application/pdf")},
            data={"min_digital_chars": "-1"},
        )

    assert bad_mode.status_code == 422
    assert bad_chars.status_code == 422
    assert runner.calls == []

    with pytest.raises(SwiftCLIError) as exc_mode:
        await service.extract_pdf("/tmp/a.pdf", mode="hybrid")  # type: ignore[arg-type]
    assert exc_mode.value.code == "INVALID_ARGUMENTS"
    assert exc_mode.value.status_code == 400

    with pytest.raises(SwiftCLIError) as exc_chars:
        await service.extract_pdf("/tmp/a.pdf", min_digital_chars=-5)
    assert exc_chars.value.code == "INVALID_ARGUMENTS"
    assert exc_chars.value.status_code == 400


async def test_mcp_extract_pdf_mode_min_digital_chars_and_validation(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "docs"
    forbidden_dir = tmp_path / "private"
    allowed_dir.mkdir()
    forbidden_dir.mkdir()

    pdf_file = allowed_dir / "scan.pdf"
    pdf_file.write_bytes(b"%PDF-1.4")
    secret_pdf = forbidden_dir / "secret.pdf"
    secret_pdf.write_bytes(b"%PDF-1.4")

    pdf_payload = {
        "ok": True,
        "data": {
            "page_count": 1,
            "text": "OCR text",
            "detected_type": "scanned",
            "extraction_method": "ocr",
            "pages": [
                {
                    "page_number": 1,
                    "text": "OCR text",
                    "used_ocr": True,
                    "detected_type": "scanned",
                    "extraction_method": "ocr",
                }
            ],
            "metadata": {},
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(pdf_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    mcp = _build_mcp(SwiftCLIService(subprocess_runner=runner, allowed_paths=[allowed_dir]))

    async with Client(mcp) as client:
        res = await client.call_tool(
            "extract_pdf",
            {"pdf_path": str(pdf_file), "mode": "auto", "min_digital_chars": 10},
        )
        parsed = json.loads(res.content[0].text)
        assert parsed["detected_type"] == "scanned"
        assert parsed["extraction_method"] == "ocr"
        assert parsed["pages"][0]["detected_type"] == "scanned"

        with pytest.raises(ToolError, match="INVALID_ARGUMENTS"):
            await client.call_tool(
                "extract_pdf",
                {"pdf_path": str(pdf_file), "min_digital_chars": -1},
            )

        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool(
                "extract_pdf",
                {"pdf_path": str(secret_pdf), "mode": "ocr"},
            )

    assert len(runner.calls) == 1
    assert runner.calls[0][2:] == [
        str(pdf_file.resolve()),
        "--mode",
        "auto",
        "--min-digital-chars",
        "10",
    ]


async def test_swift_cli_service_timeout_default_and_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APPLE_CLI_TIMEOUT", raising=False)
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps({"ok": True, "data": {"page_count": 1, "text": "", "pages": []}}).encode("utf-8"),
            stderr=b"",
        )
    )
    default_service = SwiftCLIService(subprocess_runner=runner)
    assert default_service.timeout == 120.0
    await default_service.extract_pdf("/tmp/a.pdf")
    assert runner.observed_timeouts[-1] == 120.0

    monkeypatch.setenv("APPLE_CLI_TIMEOUT", "240.5")
    env_service = SwiftCLIService(subprocess_runner=runner)
    assert env_service.timeout == 240.5
    await env_service.extract_pdf("/tmp/a.pdf")
    assert runner.observed_timeouts[-1] == 240.5

    explicit_service = SwiftCLIService(subprocess_runner=runner, timeout=45.0)
    assert explicit_service.timeout == 45.0
    await explicit_service.extract_pdf("/tmp/a.pdf")
    assert runner.observed_timeouts[-1] == 45.0


@pytest.mark.parametrize("mode", ["auto", "digital", "ocr"])
async def test_rest_documents_extract_pdf_modes(mode: str) -> None:
    pdf_payload = {
        "ok": True,
        "data": {
            "page_count": 2,
            "text": "Page 1\nPage 2",
            "detected_type": "mixed",
            "extraction_method": "ocr" if mode == "ocr" else "mixed",
            "pages": [
                {
                    "page_number": 1,
                    "text": "Page 1",
                    "used_ocr": mode == "ocr",
                    "detected_type": "digital",
                    "extraction_method": "ocr" if mode == "ocr" else "digital",
                },
                {
                    "page_number": 2,
                    "text": "Page 2",
                    "used_ocr": mode in ("auto", "ocr"),
                    "detected_type": "scanned",
                    "extraction_method": "ocr" if mode in ("auto", "ocr") else "digital",
                },
            ],
            "metadata": {"title": "Unified PDF"},
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(pdf_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/extract",
            files={"file": ("report.pdf", b"%PDF-1.4 fake", "application/pdf")},
            data={"mode": mode, "pages": "1-2", "min_digital_chars": "30"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["file_type"] == "pdf"
    assert body["requested_mode"] == mode
    assert body["detected_type"] == "mixed"
    assert body["page_count"] == 2
    assert body["metadata"]["title"] == "Unified PDF"
    assert body["ocr_lines"] is None
    assert runner.calls[0][:2] == [CLI_PATH, "pdf"]
    assert runner.calls[0][3:] == [
        "--pages",
        "1-2",
        "--mode",
        mode,
        "--min-digital-chars",
        "30",
    ]
    assert runner.observed_input_exists == [True]
    assert not Path(runner.calls[0][2]).exists()


@pytest.mark.parametrize(
    "magic_bytes",
    [
        b"\x89PNG\r\n\x1a\nfake-png",
        b"\xff\xd8\xff\xe0fake-jpeg",
        b"RIFF\x00\x00\x00\x00WEBPfake",
        b"\x00\x00\x00\x18ftypheicfake",
    ],
)
async def test_rest_documents_extract_image_magic_bytes_without_extension(
    magic_bytes: bytes,
) -> None:
    ocr_payload = {
        "ok": True,
        "data": {
            "text": "Hello from image",
            "lines": [
                {
                    "text": "Hello from image",
                    "confidence": 0.99,
                    "bounding_box": {"x": 0.1, "y": 0.8, "width": 0.5, "height": 0.05},
                }
            ],
            "languages": ["en-US"],
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(ocr_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/extract",
            files={"file": ("blob", magic_bytes, "application/octet-stream")},
            data={"langs": "en-US"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["file_type"] == "image"
    assert body["requested_mode"] == "auto"
    assert body["detected_type"] == "image"
    assert body["extraction_method"] == "ocr"
    assert body["text"] == "Hello from image"
    assert body["page_count"] == 1
    assert body["pages"] == [
        {
            "page_number": 1,
            "text": "Hello from image",
            "used_ocr": True,
            "detected_type": "image",
            "extraction_method": "ocr",
        }
    ]
    assert body["metadata"] is None
    assert len(body["ocr_lines"]) == 1
    assert runner.calls[0][:2] == [CLI_PATH, "ocr"]
    assert runner.calls[0][3:] == ["--langs", "en-US"]
    assert not Path(runner.calls[0][2]).exists()


async def test_rest_documents_extract_image_with_digital_mode_still_runs_ocr() -> None:
    ocr_payload = {
        "ok": True,
        "data": {
            "text": "Forced OCR",
            "lines": [
                {
                    "text": "Forced OCR",
                    "confidence": 0.95,
                    "bounding_box": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 0.1},
                }
            ],
            "languages": ["en-US"],
        },
    }
    runner = DocFakeSubprocessRunner(
        lambda _args: SubprocessResult(
            returncode=0,
            stdout=json.dumps(ocr_payload).encode("utf-8"),
            stderr=b"",
        )
    )
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/extract",
            files={"file": ("scan.png", b"\x89PNG\r\n\x1a\npng", "image/png")},
            data={"mode": "digital", "pages": "1-3", "min_digital_chars": "50"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["file_type"] == "image"
    assert body["requested_mode"] == "digital"
    assert body["detected_type"] == "image"
    assert body["extraction_method"] == "ocr"
    assert len(body["ocr_lines"]) == 1
    assert runner.calls[0][:2] == [CLI_PATH, "ocr"]


async def test_rest_documents_extract_unsupported_file_returns_400_without_subprocess() -> None:
    runner = DocFakeSubprocessRunner()
    app = _build_app(SwiftCLIService(subprocess_runner=runner))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.post(
            "/v1/documents/extract",
            files={"file": ("notes.txt", b"plain text content", "text/plain")},
        )

    assert res.status_code == 400
    assert res.json()["detail"]["code"] == "UNSUPPORTED_FILE_TYPE"
    assert runner.calls == []


async def test_mcp_extract_document_pdf_image_and_whitelist(tmp_path: Path) -> None:
    allowed_dir = tmp_path / "docs"
    forbidden_dir = tmp_path / "private"
    allowed_dir.mkdir()
    forbidden_dir.mkdir()

    pdf_file = allowed_dir / "doc.pdf"
    pdf_file.write_bytes(b"%PDF-1.4")
    img_file = allowed_dir / "raw_image"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\npng")
    txt_file = allowed_dir / "notes.txt"
    txt_file.write_bytes(b"just text")
    secret_file = forbidden_dir / "secret.pdf"
    secret_file.write_bytes(b"%PDF-1.4")

    def handler(args: Sequence[str]) -> SubprocessResult:
        if args[1] == "pdf":
            data = {
                "page_count": 1,
                "text": "PDF body",
                "detected_type": "digital",
                "extraction_method": "digital",
                "pages": [
                    {
                        "page_number": 1,
                        "text": "PDF body",
                        "used_ocr": False,
                        "detected_type": "digital",
                        "extraction_method": "digital",
                    }
                ],
                "metadata": {},
            }
        elif args[1] == "ocr":
            data = {
                "text": "Image body",
                "lines": [],
                "languages": ["en-US"],
            }
        else:
            raise AssertionError(f"Unexpected command: {args}")
        return SubprocessResult(
            returncode=0,
            stdout=json.dumps({"ok": True, "data": data}).encode("utf-8"),
            stderr=b"",
        )

    runner = DocFakeSubprocessRunner(handler)
    mcp = _build_mcp(SwiftCLIService(subprocess_runner=runner, allowed_paths=[allowed_dir]))

    async with Client(mcp) as client:
        tools = {t.name for t in await client.list_tools()}
        assert "extract_document" in tools

        pdf_res = await client.call_tool(
            "extract_document",
            {"file_path": str(pdf_file), "mode": "auto"},
        )
        pdf_body = json.loads(pdf_res.content[0].text)
        assert pdf_body["file_type"] == "pdf"
        assert pdf_body["ocr_lines"] is None

        img_res = await client.call_tool(
            "extract_document",
            {"file_path": str(img_file), "mode": "digital"},
        )
        img_body = json.loads(img_res.content[0].text)
        assert img_body["file_type"] == "image"
        assert img_body["extraction_method"] == "ocr"
        assert img_body["ocr_lines"] == []

        with pytest.raises(ToolError, match="UNSUPPORTED_FILE_TYPE"):
            await client.call_tool("extract_document", {"file_path": str(txt_file)})

        with pytest.raises(ToolError, match="INVALID_ARGUMENTS"):
            await client.call_tool(
                "extract_document",
                {"file_path": str(pdf_file), "min_digital_chars": -1},
            )

        with pytest.raises(ToolError, match="PATH_NOT_ALLOWED"):
            await client.call_tool("extract_document", {"file_path": str(secret_file)})

    assert len(runner.calls) == 2
