"""Real macOS end-to-end integration tests (zero mocks)."""

from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path

import httpx
import pytest

from apple_fm_gateway.app import create_app

pytestmark = pytest.mark.macos


def _is_env_truthy(name: str) -> bool:
    """Return True when environment variable ``name`` is set to a truthy value."""
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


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


def _build_pdf_document(pages: list[tuple[str | None, bool]]) -> bytes:
    """Build a valid multi-page PDF with digital text and/or image-only pages."""
    # Object 1: Catalog, Object 2: Pages, Object 3: Font, Object 4: 8x8 RGB Image XObject
    objects: list[bytes] = [
        b"",  # placeholder for Catalog (obj 1)
        b"",  # placeholder for Pages (obj 2)
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    img_pixels = b"\xff\xff\xff" * 64
    objects.append(
        (
            f"4 0 obj\n<< /Type /XObject /Subtype /Image /Width 8 /Height 8 "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_pixels)} >>\nstream\n"
        ).encode("latin-1")
        + img_pixels
        + b"\nendstream\nendobj\n"
    )

    page_ids: list[int] = []
    for text, has_image in pages:
        page_obj_id = len(objects) + 1
        content_obj_id = page_obj_id + 1
        page_ids.append(page_obj_id)

        stream_parts: list[str] = []
        if has_image:
            stream_parts.append("q 200 0 0 100 72 500 cm /Im1 Do Q")
        if text is not None:
            stream_parts.append(f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET")
        stream_data = ("\n".join(stream_parts) + "\n").encode("latin-1")

        objects.append(
            (
                f"{page_obj_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {content_obj_id} 0 R "
                f"/Resources << /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> >>\nendobj\n"
            ).encode("latin-1")
        )
        objects.append(
            f"{content_obj_id} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("latin-1")
            + stream_data
            + b"endstream\nendobj\n"
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[0] = b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    objects[1] = f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>\nendobj\n".encode(
        "latin-1"
    )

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


def _make_minimal_pdf(text: str = "Hello Apple FM PDF") -> bytes:
    """Create a minimal valid 1-page PDF containing ``text``."""
    return _build_pdf_document([(text, False)])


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
            reason = health["apple_fm_sdk"]["reason"]
            if _is_env_truthy("APPLE_FM_REQUIRE_SDK"):
                pytest.fail(
                    f"apple-fm-sdk is required (APPLE_FM_REQUIRE_SDK is set) but unavailable: {reason}. "
                    "Install with `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk` "
                    "and run tests with `uv run --no-sync`."
                )
            pytest.skip(f"apple-fm-sdk not available in current environment: {reason}")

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


async def test_macos_real_documents_extract_pdf_modes_and_classification() -> None:
    app = create_app()
    digital_pdf = _build_pdf_document([("Hello Apple FM Digital PDF E2E", False)])
    scanned_pdf = _build_pdf_document([(None, True)])
    mixed_pdf = _build_pdf_document(
        [("Digital page one with sufficient text", False), (None, True)]
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=120.0,
    ) as client:
        for mode in ("auto", "digital", "ocr"):
            res = await client.post(
                "/v1/documents/extract",
                files={"file": ("digital.pdf", digital_pdf, "application/pdf")},
                data={"mode": mode},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["file_type"] == "pdf"
            assert body["requested_mode"] == mode
            assert body["detected_type"] == "digital"
            assert body["page_count"] == 1
            assert body["pages"][0]["detected_type"] == "digital"
            if mode == "ocr":
                assert body["extraction_method"] == "ocr"
                assert body["pages"][0]["used_ocr"] is True
                assert body["pages"][0]["extraction_method"] == "ocr"
            else:
                assert body["extraction_method"] == "digital"
                assert body["pages"][0]["used_ocr"] is False
                assert body["pages"][0]["extraction_method"] == "digital"
                assert "Hello Apple FM Digital PDF E2E" in body["text"]

        scanned_res = await client.post(
            "/v1/documents/extract",
            files={"file": ("scanned.pdf", scanned_pdf, "application/pdf")},
            data={"mode": "auto"},
        )
        assert scanned_res.status_code == 200
        scanned_body = scanned_res.json()
        assert scanned_body["file_type"] == "pdf"
        assert scanned_body["detected_type"] == "scanned"
        assert scanned_body["extraction_method"] == "ocr"
        assert scanned_body["pages"][0]["detected_type"] == "scanned"
        assert scanned_body["pages"][0]["extraction_method"] == "ocr"
        assert scanned_body["pages"][0]["used_ocr"] is True

        mixed_res = await client.post(
            "/v1/documents/extract",
            files={"file": ("mixed.pdf", mixed_pdf, "application/pdf")},
            data={"mode": "auto"},
        )
        assert mixed_res.status_code == 200
        mixed_body = mixed_res.json()
        assert mixed_body["file_type"] == "pdf"
        assert mixed_body["detected_type"] == "mixed"
        assert mixed_body["extraction_method"] == "mixed"
        assert mixed_body["page_count"] == 2
        assert mixed_body["pages"][0]["detected_type"] == "digital"
        assert mixed_body["pages"][0]["extraction_method"] == "digital"
        assert mixed_body["pages"][0]["used_ocr"] is False
        assert "Digital page one" in mixed_body["pages"][0]["text"]
        assert mixed_body["pages"][1]["detected_type"] == "scanned"
        assert mixed_body["pages"][1]["extraction_method"] == "ocr"
        assert mixed_body["pages"][1]["used_ocr"] is True


async def test_macos_real_documents_extract_image_ignores_digital_mode() -> None:
    app = create_app()
    png_bytes = _make_png(64, 64)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=60.0,
    ) as client:
        res = await client.post(
            "/v1/documents/extract",
            files={"file": ("scan.png", png_bytes, "image/png")},
            data={"mode": "digital"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["file_type"] == "image"
    assert body["requested_mode"] == "digital"
    assert body["detected_type"] == "image"
    assert body["extraction_method"] == "ocr"
    assert body["page_count"] == 1
    assert body["pages"][0]["used_ocr"] is True
    assert body["metadata"] is None
    assert isinstance(body["ocr_lines"], list)


async def test_macos_real_documents_extract_multipage_fixture_digital_and_ocr() -> None:
    fixture_path = Path(__file__).parent / "fixtures" / "20260524-gift.pdf"
    pdf_bytes = fixture_path.read_bytes()
    app = create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        timeout=120.0,
    ) as client:
        digital_res = await client.post(
            "/v1/documents/extract",
            files={"file": ("20260524-gift.pdf", pdf_bytes, "application/pdf")},
            data={"mode": "digital"},
        )
        ocr_res = await client.post(
            "/v1/documents/extract",
            files={"file": ("20260524-gift.pdf", pdf_bytes, "application/pdf")},
            data={"mode": "ocr"},
        )

    assert digital_res.status_code == 200
    digital_body = digital_res.json()
    assert digital_body["file_type"] == "pdf"
    assert digital_body["page_count"] == 14
    assert digital_body["extraction_method"] == "digital"
    assert "20260524 禮物" in digital_body["text"]
    assert all(p["used_ocr"] is False for p in digital_body["pages"])

    assert ocr_res.status_code == 200
    ocr_body = ocr_res.json()
    assert ocr_body["file_type"] == "pdf"
    assert ocr_body["page_count"] == 14
    assert ocr_body["extraction_method"] == "ocr"
    assert "20260524 禮物" in ocr_body["text"]
    assert "所以我們其實不再玄虛。" in ocr_body["pages"][-1]["text"]
    assert all(p["used_ocr"] is True for p in ocr_body["pages"])
