# Apple FM Local Gateway

**Language / 語言**：[繁體中文](README.md)｜[English](README.en.md)

A local AI gateway running on Apple Silicon Macs (macOS 26.0+): a single **FastAPI** service exposing an **OpenAI-compatible REST API**, **native Apple Vision / PDF / macOS system tools**, **Scalar interactive API docs (`/docs`)**, and a **FastMCP server (`/mcp`)**.

---

## 🤖 Quick-Start Prompt for AI Agents (No GitHub / CLI Experience Needed)

If you are not familiar with GitHub, Python, or Swift compilation, download or clone this repository and paste the prompt below into your AI Coding Agent (such as Antigravity, Cursor, or Claude Code) to inspect, build, test, and start the service automatically:

```text
Please inspect this Mac and automatically set up, build, and start Apple FM Local Gateway:
1. Verify the machine is Apple Silicon running macOS 26.0+, with Xcode 26.0+, uv, and the Swift toolchain installed, and check whether Apple Intelligence is enabled.
2. Run `uv sync` to install project dependencies; if installing `apple-fm-sdk`, use `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk`.
3. Enter `swift/apple-cli` and run `swift build -c release` to compile the `apple-cli` native binary.
4. Run `uv run pytest -m "not macos" -v` to confirm all contract tests pass.
5. Start the server in the background with `uv run uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000`, verify `GET http://127.0.0.1:8000/health`, and share the Scalar API docs URL (`http://127.0.0.1:8000/docs`) and MCP endpoint (`http://127.0.0.1:8000/mcp/`).
```

---

## System Requirements

- **Hardware**: Apple Silicon (M1 or newer)
- **OS**: macOS 26.0+ (`RecognizeDocumentsRequest` and newer APIs require macOS 26+)
- **Tooling**: Python 3.10+, `uv`, Xcode 26.0+ (Swift toolchain)
- **Boot Drive (Important)**: Must boot from the **Mac internal drive**. When booting from an **external drive**, macOS disables Apple Intelligence, causing `apple-fm-sdk` local LLM endpoints to return `503 model_unavailable`.
- **Apple Intelligence**: Enabled in System Settings with local model weights downloaded (required only for local LLM endpoints; Vision, PDF, TTS, and macOS system tools work independently even on external boot drives).

---

## Installation & Startup

### 1. Install Python Dependencies

```bash
uv sync
```

To enable real `apple-fm-sdk` locally (specify `DEVELOPER_DIR` if `xcode-select` points to CommandLineTools):

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk
```

### 2. Build the Swift CLI (`apple-cli`)

```bash
cd swift/apple-cli
swift build -c release
cd ../..
```

The service automatically discovers `swift/apple-cli/.build/release/apple-cli` (or you can override it via the `APPLE_CLI_PATH` environment variable).

### 3. Start the Server

```bash
uv run uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000
```

Available endpoints:
- **Scalar Interactive API Docs**: `http://127.0.0.1:8000/docs`
- **Health Check**: `http://127.0.0.1:8000/health`
- **MCP Server (HTTP)**: `http://127.0.0.1:8000/mcp/`

---

## Development

### Project Structure

```text
src/apple_fm_gateway/
├── app.py              # FastAPI app factory, Scalar /docs, /health, /mcp mount, and DI
├── backends.py         # Native backend abstractions (FMBackend, SubprocessRunner)
├── mcp.py              # FastMCP server creation and tool registration
├── services/           # Shared service layer (FMService, TTSService, SwiftCLIService, MacOSToolsService, HealthService)
├── routers/            # FastAPI REST routes (fm, audio, vision, system)
└── mcp_tools/          # FastMCP tool definitions (fm, audio, vision, macos)

swift/apple-cli/        # Single SwiftPM executable emitting unified JSON envelopes
tests/                  # Contract tests (Fake backends) & real macOS tests (@pytest.mark.macos)
docs/                   # System spec (spec.md) & E2E test report (e2e-api-test-report.md / .pdf)
```

### Conventions

1. **Shared Service Layer**: Both REST routes and FastMCP tools invoke capabilities through `services/` without duplicating logic.
2. **Native Backend Seam**: All calls to `apple-fm-sdk` and external CLIs go through injected `FMBackend` and `SubprocessRunner` interfaces for hardware-independent contract testing.
3. **Rebuild Swift CLI**: Re-run `swift build -c release` after modifying `swift/apple-cli/`.

### Running Tests

```bash
# Contract tests (Fake backends; no Apple Intelligence or system permissions required)
uv run pytest -m "not macos" -v

# Real macOS integration tests (invokes real apple-fm-sdk, apple-cli, and macOS CLIs)
uv run pytest -m macos -v
```

### Current Test Status

#### Automated Contract Tests (Fake Backends: `uv run pytest -m "not macos" -v` → `58 passed`)
- [x] Core & Docs: `/health`, Scalar `/docs`, FastMCP `/mcp/` (17 registered tools & connectivity)
- [x] OpenAI LLM API: `/v1/models`, `/v1/tokens/count`, `/v1/chat/completions` (single/multi-turn, SSE streaming, `response_format` JSON Schema, `tools`, Semaphore concurrency queue, error mapping)
- [x] Text-to-Speech: `/v1/audio/speech` & MCP `text_to_speech` (`wav`/`m4a`/`aiff`, temp file cleanup)
- [x] Vision & Documents: `/v1/vision/{ocr,document,barcode,remove-bg}`, `/v1/documents/pdf` & MCP tools (path whitelist, temp file cleanup)
- [x] macOS System & Desktop MCP: `/v1/system/{spotlight,convert-doc,resize-image}`, `take_screenshot`, `run_shortcut`, `clipboard_read`, `clipboard_write` (including TCC permission error translation)

#### Local macOS Real-Device Tests (`uv run pytest -m macos -v` + Live CLI/Browser Verification)
- [x] Swift `apple-cli` Release build & execution: `ocr`, `barcode`, `remove-bg`, `pdf` (including scanned `--ocr-fallback`)
- [x] macOS built-in CLIs: `say` + `afconvert` (TTS), `mdfind` / `mdls` (Spotlight), `textutil` (doc conversion), `sips` (image processing)
- [ ] Apple Foundation Models real local inference (`apple-fm-sdk`): `SystemLanguageModel().is_available()` returned `(False, 2)` on external boot drive; on the current macOS 27.2 host without `/Applications/Xcode.app` (CommandLineTools only), `apple-fm-sdk` cannot be compiled yet (`1 skipped`); pending re-test of `/v1/models`, `/v1/tokens/count`, `/v1/chat/completions` with Xcode + Apple Intelligence enabled on the **Mac internal drive**
- [x] Swift `apple-cli document` (`RecognizeDocumentsRequest`) real table & paragraph parsing (verified 3×2 table & paragraphs in Scalar T13)
- [x] macOS desktop automation & MCP 17-tool E2E verification: `take_screenshot` (442 KB PNG + 79-line `ocr_image` pipeline), `clipboard_read` / `clipboard_write`, `run_shortcut` error handling, and `path_access_denied` whitelist enforcement (14/14 non-LLM MCP tools verified; see [docs/mcp-e2e-test-report.md](docs/mcp-e2e-test-report.md))
- [x] Scalar `/docs` browser E2E verification (non-LLM endpoints `200 OK`; LLM endpoints returned `503 model_unavailable`; see [docs/e2e-api-test-report.md](docs/e2e-api-test-report.md) and [docs/e2e-api-test-report.pdf](docs/e2e-api-test-report.pdf))

---

## References & SDKs / Frameworks

### Apple Official SDKs & Frameworks
- **Python Foundation Models SDK**: [`apple/python-apple-fm-sdk`](https://github.com/apple/python-apple-fm-sdk) | [Documentation](https://apple.github.io/python-apple-fm-sdk/)
- **Apple Foundation Models Framework**: [Apple Developer Documentation](https://developer.apple.com/documentation/foundationmodels) | [Managing the Context Window](https://developer.apple.com/documentation/foundationmodels/managing-the-context-window)
- **Apple Vision Framework (via `apple-cli`)**: [Vision Documentation](https://developer.apple.com/documentation/vision) | [`VNRecognizeTextRequest`](https://developer.apple.com/documentation/vision/vnrecognizetextrequest) | [`RecognizeDocumentsRequest`](https://developer.apple.com/documentation/vision/recognizedocumentsrequest)
- **Apple PDFKit (via `apple-cli`)**: [PDFKit Documentation](https://developer.apple.com/documentation/pdfkit)
- **macOS Built-in CLIs**: `say`, `afconvert`, `mdfind`, `mdls`, `textutil`, `sips`, `screencapture`, `shortcuts`, `pbcopy`, `pbpaste`

### Python Web / API / MCP Stack
- **FastAPI**: [https://fastapi.tiangolo.com/](https://fastapi.tiangolo.com/) (OpenAI-compatible REST API & SSE streaming)
- **FastMCP**: [https://gofastmcp.com/](https://gofastmcp.com/) (MCP server & tool integration)
- **Scalar (`scalar-fastapi`)**: [https://scalar.com/](https://scalar.com/) (Interactive OpenAPI documentation UI)
- **Pydantic / Uvicorn / Pytest**: Schema validation, ASGI server, and async contract testing

### Project Docs & Reports
- System Spec: [docs/spec.md](docs/spec.md)
- Scalar `/docs` E2E Test Report: [docs/e2e-api-test-report.md](docs/e2e-api-test-report.md) | [PDF](docs/e2e-api-test-report.pdf)
- MCP Server E2E Test Report: [docs/mcp-e2e-test-report.md](docs/mcp-e2e-test-report.md)
