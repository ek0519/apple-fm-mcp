# Apple FM Local Gateway

**Language / 語言**：[繁體中文](README.md)｜[English](README.en.md)

A local AI gateway running on Apple Silicon Macs (macOS 26.0+): a single **FastAPI** service exposing an **OpenAI-compatible REST API**, **native Apple Vision / PDF / macOS system tools**, **Scalar interactive API docs (`/docs`)**, and a **FastMCP server (`/mcp`)**.

---

## 🤖 Quick-Start Prompt for AI Agents (No GitHub / CLI Experience Needed)

If you are not familiar with GitHub, Python, or Swift compilation, you don't need to download anything or touch the terminal manually—just copy and paste the prompt below into your AI Coding Agent (such as Antigravity, Cursor, or Claude Code) to clone, inspect, build, test, and start everything in one go:

```text
Please inspect this Mac and set up Apple FM Local Gateway end-to-end (clone, install, build, test, and start):
1. If this repository is not already in the current directory, run `git clone https://github.com/ek0519/apple-fm-mcp.git` and `cd apple-fm-mcp`.
2. Verify the machine is Apple Silicon running macOS 26.0+, and check `git`, `uv`, the Swift toolchain, internal boot drive, Apple Intelligence status, and whether `/Applications/Xcode.app` (Xcode 26.0+) is installed with its license accepted (install missing CLI tools like `uv` or let me know what needs action).
3. From the project root, run `uv sync` to install dependencies. If `/Applications/Xcode.app` (Xcode 26.0+) is installed and ready, also install `apple-fm-sdk` with `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk`. If full Xcode is not installed yet, skip `apple-fm-sdk` for now, let me know I can install Xcode 26.0+ from the App Store and open it once later to enable local LLM, and continue setting up the remaining tools without stopping.
4. Enter `swift/apple-cli`, run `swift build -c release` to compile the `apple-cli` native binary, then return to the project root.
5. Run `uv run --no-sync pytest -m "not macos" -v` to confirm all contract tests pass.
6. Start the server in the background with `uv run --no-sync uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000`, verify `GET http://127.0.0.1:8000/health`, summarize the health/capability status, and share the Scalar API docs URL (`http://127.0.0.1:8000/docs`) and MCP endpoint (`http://127.0.0.1:8000/mcp/`).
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

> **Note**: Because `apple-fm-sdk` is not in `pyproject.toml`, pass `--no-sync` to `uv run` afterwards (e.g., `uv run --no-sync ...`) so `uv` does not uninstall it from `.venv`.

### 2. Build the Swift CLI (`apple-cli`)

```bash
cd swift/apple-cli
swift build -c release
cd ../..
```

The service automatically discovers `swift/apple-cli/.build/release/apple-cli` (or you can override it via the `APPLE_CLI_PATH` environment variable).

### 3. Start the Server

```bash
uv run --no-sync uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000
```

Available endpoints:
- **Scalar Interactive API Docs**: `http://127.0.0.1:8000/docs`
- **Health Check**: `http://127.0.0.1:8000/health`
- **MCP Server (HTTP)**: `http://127.0.0.1:8000/mcp/`

---

## Document Extraction & Environment Variables

- **Unified Document Extraction (REST `POST /v1/documents/extract` / MCP `extract_document`)**: Supports both PDFs and images; accepts `mode` (`auto` | `digital` | `ocr`, default `auto`), `min_digital_chars` (default `20`), `pages`, and `langs` (images always use OCR regardless of `mode`).
- **PDF Extraction (REST `POST /v1/documents/pdf` / MCP `extract_pdf`)**: Supports `mode` and `min_digital_chars` (default `20`) while remaining backward-compatible with `ocr_fallback` (default `false`).
- **Environment Variables**: `APPLE_CLI_TIMEOUT` sets the `apple-cli` subprocess timeout in seconds (default `120`s for multi-page OCR); `APPLE_CLI_PATH` overrides the binary path; `APPLE_FM_ALLOWED_PATHS` configures the colon-separated directory whitelist for MCP local file tools.

---

## REST API & MCP Tools Overview

### System & Health
| Capability | REST API | MCP Tool | Notes |
| :--- | :--- | :--- | :--- |
| Health check & SDK / CLI status | `GET /health` | `health_check` | Reports macOS version, `apple-fm-sdk`, and `apple-cli` readiness |
| Interactive API docs UI | `GET /docs` | — | Scalar OpenAPI UI |

### Local LLM (Apple Foundation Models)
| Capability | REST API | MCP Tool | Notes |
| :--- | :--- | :--- | :--- |
| List available local models | `GET /v1/models` | `get_model_info` | Returns model ID, `variant`, and `context_size` |
| Count tokens & remaining context | `POST /v1/tokens/count` | `count_tokens` | Counts tokens against the active model's context window |
| Chat completions (with tool calling) | `POST /v1/chat/completions` | `chat` | REST supports `stream: true` SSE streaming; MCP is non-streaming |

### Audio / TTS
| Capability | REST API | MCP Tool | Notes |
| :--- | :--- | :--- | :--- |
| Text-to-speech synthesis | `POST /v1/audio/speech` | `text_to_speech` | Supports `wav`, `m4a`, `aiff`, `voice`, and `speed` (MCP returns Base64) |

### Vision & Document Extraction
| Capability | REST API | MCP Tool | Notes |
| :--- | :--- | :--- | :--- |
| Unified document extraction (PDF + image) | `POST /v1/documents/extract` | `extract_document` | Magic-byte detection; supports `mode` (`auto`/`digital`/`ocr`) & `min_digital_chars`; images always use OCR |
| PDF text extraction & page classification | `POST /v1/documents/pdf` | `extract_pdf` | Per-page classification, `pages`, `langs`, `mode`, and backward-compatible `ocr_fallback` |
| Image OCR | `POST /v1/vision/ocr` | `ocr_image` | Returns full text, lines, confidence scores, and bounding boxes |
| Barcode / QR code detection | `POST /v1/vision/barcode` | `detect_barcodes` | Detects barcodes and QR codes in an image |
| Background removal (transparent PNG) | `POST /v1/vision/remove-bg` | `remove_background` | Removes background and outputs a transparent PNG |
| Document layout parsing | `POST /v1/vision/document` | `parse_document` | Extracts paragraphs, tables, and lists (`RecognizeDocumentsRequest`) |

### macOS System Tools
| Capability | REST API | MCP Tool | Notes |
| :--- | :--- | :--- | :--- |
| Spotlight search & file metadata | `POST /v1/system/spotlight` | `spotlight_search` | Searches files via `mdfind` and inspects metadata via `mdls` |
| Document format conversion | `POST /v1/system/convert-doc` | `convert_document` | Converts between `docx`, `rtf`, `html`, and `txt` via `textutil` |
| Image resize, crop & conversion | `POST /v1/system/resize-image` | `process_image` | Resizes, crops, or converts images via `sips` |
| Screen capture | — | `take_screenshot` | Captures macOS screenshots via `screencapture` (MCP only) |
| Run Apple Shortcuts | — | `run_shortcut` | Runs an Apple Shortcut via `shortcuts run` (MCP only) |
| Read clipboard text | — | `clipboard_read` | Reads text from the macOS clipboard via `pbpaste` (MCP only) |
| Write clipboard text | — | `clipboard_write` | Writes text to the macOS clipboard via `pbcopy` (MCP only) |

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
- Local LLM (`apple-fm-sdk`) E2E Test Report: [docs/llm-e2e-test-report.md](docs/llm-e2e-test-report.md)
- MCP Server E2E Test Report: [docs/mcp-e2e-test-report.md](docs/mcp-e2e-test-report.md)
- 14-Page PDF (Digital vs. Vision OCR) Benchmark Report: [docs/pdf-ocr-e2e-test-report.md](docs/pdf-ocr-e2e-test-report.md)
