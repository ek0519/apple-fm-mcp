"""Real macOS end-to-end integration tests (zero mocks)."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import httpx
import pytest

from apple_fm_gateway.app import create_app

pytestmark = pytest.mark.macos


def _make_png(width: int = 64, height: int = 64) -> bytes:
    """Create a minimal valid RGBA PNG image in pure Python."""
    raw_row = b"\x00" + (b"\x20\x60\xc0\xff" * width)
    raw_data = raw_row * height

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw_data))
        + _chunk(b"IEND", b"")
    )


def _make_minimal_pdf(text: str = "Hello Apple FM PDF") -> bytes:
    """Create a minimal valid 1-page PDF containing ``text``."""
    stream_data = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET\n".encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
            + stream_data
            + b"endstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


async def test_macos_health_discovers_real_cli_and_sdk() -> None:
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        res = await client.get("/health")

    assert res.status_code == 200
    body = res.json()
    assert body["macos"]["system"] == "Darwin"
    assert body["apple_cli"]["available"] is True
    assert body["apple_cli"]["executable"] is True
    assert body["apple_cli"]["path"] is not None
    assert body["apple_cli"]["path"].endswith("swift/apple-cli/.build/release/apple-cli")
    expected_status = "ok" if body["apple_fm_sdk"]["available"] else "degraded"
    assert body["status"] == expected_status


async def test_macos_real_fm_models_tokens_and_chat() -> None:
    app = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=60.0,
    ) as client:
        health = (await client.get("/health")).json()
        if not health["apple_fm_sdk"]["available"]:
            pytest.skip(
                f"apple-fm-sdk not available in current environment: {health['apple_fm_sdk']['reason']}"
            )

        models_res = await client.get("/v1/models")
        assert models_res.status_code == 200
        models_body = models_res.json()
        assert models_body["object"] == "list"
        assert len(models_body["data"]) >= 1

        tokens_res = await client.post(
            "/v1/tokens/count",
            json={"text": "Hello Apple Foundation Models"},
        )
        assert tokens_res.status_code == 200
        tokens_body = tokens_res.json()
        assert tokens_body["token_count"] > 0
        assert tokens_body["context_size"] > 0

        chat_res = await client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "Reply with the single word: pong"}],
                "max_tokens": 32,
            },
        )
        assert chat_res.status_code == 200
        chat_body = chat_res.json()
        assert chat_body["object"] == "chat.completion"
        assert chat_body["choices"][0]["message"]["content"]


async def test_macos_real_apple_cli_pdf_and_ocr() -> None:
    app = create_app()
    pdf_bytes = _make_minimal_pdf("Hello Apple FM PDF")
    png_bytes = _make_png(64, 64)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=60.0,
    ) as client:
        pdf_res = await client.post(
            "/v1/documents/pdf",
            files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
        )
        assert pdf_res.status_code == 200
        pdf_body = pdf_res.json()
        assert pdf_body["page_count"] == 1
        assert "Hello Apple FM PDF" in pdf_body["text"]

        ocr_res = await client.post(
            "/v1/vision/ocr",
            files={"file": ("sample.png", png_bytes, "image/png")},
        )
        assert ocr_res.status_code == 200
        ocr_body = ocr_res.json()
        assert "text" in ocr_body
        assert "lines" in ocr_body


async def test_macos_real_say_mdfind_textutil_and_sips() -> None:
    app = create_app()
    png_bytes = _make_png(64, 64)
    pyproject_path = str(Path("pyproject.toml").resolve())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=60.0,
    ) as client:
        tts_res = await client.post(
            "/v1/audio/speech",
            json={"input": "Hello", "response_format": "wav"},
        )
        assert tts_res.status_code == 200
        assert tts_res.headers["content-type"].startswith("audio/wav")
        assert tts_res.content[:4] == b"RIFF"

        spotlight_res = await client.post(
            "/v1/system/spotlight",
            json={"path": pyproject_path, "include_metadata": True},
        )
        assert spotlight_res.status_code == 200
        assert spotlight_res.json()["total"] >= 1

        mdfind_res = await client.post(
            "/v1/system/spotlight",
            json={"query": "kMDItemFSName == 'pyproject.toml'", "scope": str(Path.cwd()), "limit": 5},
        )
        assert mdfind_res.status_code == 200
        assert "matches" in mdfind_res.json()

        doc_res = await client.post(
            "/v1/system/convert-doc",
            files={"file": ("note.txt", b"Hello textutil", "text/plain")},
            data={"output_format": "html"},
        )
        assert doc_res.status_code == 200
        assert b"Hello textutil" in doc_res.content

        img_res = await client.post(
            "/v1/system/resize-image",
            files={"file": ("sample.png", png_bytes, "image/png")},
            data={"width": "32", "height": "32"},
        )
        assert img_res.status_code == 200
        assert img_res.content[:8] == b"\x89PNG\r\n\x1a\n"
