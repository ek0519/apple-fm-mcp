# Apple FM Local Gateway

**語言 / Language**：[繁體中文](README.md)｜[English](README.en.md)

在 Apple Silicon Mac（macOS 26.0+）上運作的本地 AI Gateway：以單一 **FastAPI** 服務同時提供 **OpenAI 相容 REST API**、**Apple 原生視覺／PDF／macOS 系統工具**、**Scalar 互動式 API 文件（`/docs`）**，以及 **FastMCP Server（`/mcp`）**。

---

## 🤖 給 AI 的快速啟用 Prompt（不熟 GitHub / 終端機專用）

如果你不熟悉 GitHub、Python 或 Swift 編譯流程，可以直接下載／Clone 本專案後，把下面這段話完整複製貼給你的 AI Coding Agent（例如 Antigravity、Cursor、Claude Code 等），讓 AI 自動幫你完成檢查、安裝與啟動：

```text
請幫我檢查這台 Mac 並自動完成 Apple FM Local Gateway 的安裝、編譯與啟動：
1. 確認目前系統為 Apple Silicon macOS 26.0+，已安裝 Xcode 26.0+、uv 與 Swift 工具鏈，並檢查 Apple Intelligence 是否已啟用。
2. 執行 `uv sync` 安裝專案依賴；若需要安裝 `apple-fm-sdk`，請使用 `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk`。
3. 進入 `swift/apple-cli` 執行 `swift build -c release` 編譯 `apple-cli` 原生執行檔。
4. 先執行 `uv run pytest -m "not macos" -v` 確認測試全數通過。
5. 使用 `uv run uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000` 在背景啟動服務，確認 `GET http://127.0.0.1:8000/health` 正常後，提供我 Scalar API 文件網址 `http://127.0.0.1:8000/docs` 與 MCP 端點 `http://127.0.0.1:8000/mcp/`。
```

---

## 系統需求

- **硬體**：Apple Silicon（M1 或更新）
- **作業系統**：macOS 26.0+（`RecognizeDocumentsRequest` 等新 API 需 macOS 26+）
- **開發工具**：Python 3.10+、`uv`、Xcode 26.0+（Swift 工具鏈）
- **開機磁碟（重要）**：必須從 **Mac 內建硬碟** 開機；若從**外接硬碟**開機，macOS 會停用 Apple Intelligence，導致 `apple-fm-sdk` 無法呼叫本地 LLM（LLM 端點將回傳 `503 model_unavailable`）。
- **Apple Intelligence**：需於「系統設定」開啟並完成本機模型下載（僅本地 LLM 端點需要；Vision、PDF、TTS 與 macOS 系統工具不受外接硬碟開機限制，可獨立運作）

---

## 安裝與啟動

### 1. 安裝 Python 依賴

```bash
uv sync
```

若本機要啟用真實 `apple-fm-sdk`（建議指定 Xcode 路徑以避免 `xcode-select` 指向 CommandLineTools 時編譯失敗）：

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk
```

### 2. 編譯 Swift CLI (`apple-cli`)

```bash
cd swift/apple-cli
swift build -c release
cd ../..
```

服務會自動偵測 `swift/apple-cli/.build/release/apple-cli`（亦可透過環境變數 `APPLE_CLI_PATH` 指定）。

### 3. 啟動服務

```bash
uv run uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000
```

啟動後可存取：
- **Scalar 互動式 API 文件**：`http://127.0.0.1:8000/docs`
- **健康檢查**：`http://127.0.0.1:8000/health`
- **MCP Server (HTTP)**：`http://127.0.0.1:8000/mcp/`

---

## 開發方式

### 專案結構

```text
src/apple_fm_gateway/
├── app.py              # FastAPI 主應用、Scalar /docs、/health、/mcp 掛載與 DI
├── backends.py         # Native Backend 抽象介面（FMBackend、SubprocessRunner）
├── mcp.py              # FastMCP Server 建立與工具註冊
├── services/           # 共用服務層（FMService、TTSService、SwiftCLIService、MacOSToolsService、HealthService）
├── routers/            # FastAPI REST 路由（fm、audio、vision、system）
└── mcp_tools/          # FastMCP 工具定義（fm、audio、vision、macos）

swift/apple-cli/        # SwiftPM 單一執行檔，統一輸出 JSON 信封
tests/                  # 合約測試（Fake Backend）與實機整合測試（@pytest.mark.macos）
docs/                   # 規格書（spec.md）與實測報告（e2e-api-test-report.md）
```

### 開發規範

1. **共用服務層**：REST 路由與 FastMCP 工具一律透過 `services/` 呼叫底層能力，不重複實作邏輯。
2. **Native Backend Seam**：所有對 `apple-fm-sdk` 與外部 CLI 的呼叫皆透過 `FMBackend` 與 `SubprocessRunner` 注入，方便無硬體依賴的合約測試。
3. **修改 Swift CLI 後記得重編**：調整 `swift/apple-cli/` 後請重新執行 `swift build -c release`。

### 執行測試

```bash
# 合約測試（使用 Fake Backend，不依賴 Apple Intelligence 或系統權限）
uv run pytest -m "not macos" -v

# 實機整合測試（直接呼叫真實 apple-fm-sdk、apple-cli 與 macOS 指令）
uv run pytest -m macos -v
```

### 目前測試狀態

#### 自動化合約測試（Fake Backend：`uv run pytest -m "not macos" -v` → `58 passed`）
- [x] 基礎與文件：`/health`、Scalar `/docs`、FastMCP `/mcp/`（17 個工具註冊與連線）
- [x] OpenAI LLM 介面：`/v1/models`、`/v1/tokens/count`、`/v1/chat/completions`（單輪/多輪、SSE 串流、`response_format` JSON Schema、`tools`、並發 Semaphore、錯誤碼轉換）
- [x] 語音合成：`/v1/audio/speech` 與 MCP `text_to_speech`（`wav`/`m4a`/`aiff`、暫存檔清理）
- [x] 視覺與文件：`/v1/vision/{ocr,document,barcode,remove-bg}`、`/v1/documents/pdf` 與對應 MCP 工具（路徑白名單、暫存檔清理）
- [x] macOS 系統與桌面 MCP：`/v1/system/{spotlight,convert-doc,resize-image}`、`take_screenshot`、`run_shortcut`、`clipboard_read`、`clipboard_write`（含 TCC 權限降級錯誤）

#### 本機實機測試（macOS 環境：`uv run pytest -m macos -v` + CLI 實測）
- [x] Swift `apple-cli` Release 編譯與執行：`ocr`、`barcode`、`remove-bg`、`pdf`（含掃描頁 `--ocr-fallback`）
- [x] macOS 內建 CLI：`say` + `afconvert`（TTS）、`mdfind` / `mdls`（Spotlight）、`textutil`（文件轉檔）、`sips`（圖片處理）
- [x] Apple Foundation Models 真實本地模型推論（`apple-fm-sdk==0.2.3`，macOS 27.2 + Xcode 27.3 內建硬碟環境）：`SystemLanguageModel().is_available()` 回傳 `(True, None)`（`context_size: 8192`），`uv run pytest -v` 全套 **62 passed**；實測通過 `/v1/models`、`/v1/tokens/count`、`/v1/chat/completions`（單輪、多輪、SSE 串流、`response_format` JSON Schema、`tools`、`context_length_exceeded`）與 MCP `get_model_info`、`count_tokens`、`chat`
- [x] Swift `apple-cli document`（`RecognizeDocumentsRequest`）實機表格與段落解析效果驗證（Scalar T13 實測通過 3×2 表格與段落解析）
- [x] macOS 桌面自動化與 MCP 17 工具實機驗證：`take_screenshot`（實測擷取 442 KB PNG + `ocr_image` 辨識 79 行）、`clipboard_read` / `clipboard_write`、`run_shortcut` 錯誤捕捉、路徑白名單 `path_access_denied`（全部 17/17 MCP 工具實機通過，詳見 [docs/mcp-e2e-test-report.md](docs/mcp-e2e-test-report.md)）
- [x] Scalar `/docs` 與完整 REST API 端到端實測（20/20 全數通過，詳見 [docs/e2e-api-test-report.md](docs/e2e-api-test-report.md) 與 [docs/e2e-api-test-report.pdf](docs/e2e-api-test-report.pdf)）

---

## 參考資料與使用的 SDK / 框架

### Apple 官方 SDK 與框架
- **Python Foundation Models SDK**：[`apple/python-apple-fm-sdk`](https://github.com/apple/python-apple-fm-sdk)｜[官方文件](https://apple.github.io/python-apple-fm-sdk/)
- **Apple Foundation Models Framework**：[Apple Developer Documentation](https://developer.apple.com/documentation/foundationmodels)｜[Managing the Context Window](https://developer.apple.com/documentation/foundationmodels/managing-the-context-window)
- **Apple Vision Framework（透過 `apple-cli`）**：[Vision Documentation](https://developer.apple.com/documentation/vision)｜[`VNRecognizeTextRequest`](https://developer.apple.com/documentation/vision/vnrecognizetextrequest)｜[`RecognizeDocumentsRequest`](https://developer.apple.com/documentation/vision/recognizedocumentsrequest)
- **Apple PDFKit（透過 `apple-cli`）**：[PDFKit Documentation](https://developer.apple.com/documentation/pdfkit)
- **macOS 內建 CLI 工具**：`say`、`afconvert`、`mdfind`、`mdls`、`textutil`、`sips`、`screencapture`、`shortcuts`、`pbcopy`、`pbpaste`

### Python Web / API / MCP 技術棧
- **FastAPI**：[https://fastapi.tiangolo.com/](https://fastapi.tiangolo.com/)（OpenAI 相容 REST API 與 SSE 串流）
- **FastMCP**：[https://gofastmcp.com/](https://gofastmcp.com/)（MCP Server 與工具整合）
- **Scalar (`scalar-fastapi`)**：[https://scalar.com/](https://scalar.com/)（互動式 OpenAPI 文件介面）
- **Pydantic / Uvicorn / Pytest**：資料驗證、ASGI 伺服器與非同步合約測試

### 專案規格與文件
- 系統規格書：[docs/spec.md](docs/spec.md)
- Scalar `/docs` 實測報告：[docs/e2e-api-test-report.md](docs/e2e-api-test-report.md)
- MCP Server 實機測試報告：[docs/mcp-e2e-test-report.md](docs/mcp-e2e-test-report.md)
