# Apple FM Local Gateway

**語言 / Language**：[繁體中文](README.md)｜[English](README.en.md)

在 Apple Silicon Mac（macOS 26.0+）上運作的本地 AI Gateway：以單一 **FastAPI** 服務同時提供 **OpenAI 相容 REST API**、**Apple 原生視覺／PDF／macOS 系統工具**、**Scalar 互動式 API 文件（`/docs`）**，以及 **FastMCP Server（`/mcp`）**。

---

## 🤖 給 AI 的快速啟用 Prompt（不熟 GitHub / 終端機專用）

如果你不熟悉 GitHub、Python 或 Swift 編譯流程，不需要手動下載或操作終端機，直接把下面這段話完整複製貼給你的 AI Coding Agent（例如 Antigravity、Cursor、Claude Code 等），讓 AI 一次幫你從 Clone 到啟動全部搞定：

```text
請幫我從頭檢查這台 Mac，並一次完成 Apple FM Local Gateway 的下載、安裝、編譯與啟動：
1. 若目前目錄尚未下載本專案，請先執行 `git clone https://github.com/ek0519/apple-fm-mcp.git` 並進入 `apple-fm-mcp` 目錄。
2. 確認目前系統為 Apple Silicon macOS 26.0+，檢查 `git`、`uv`、Swift 工具鏈、是否從 Mac 內建硬碟開機、Apple Intelligence 是否已啟用，以及 `/Applications/Xcode.app`（Xcode 26.0+）是否已安裝且完成授權（若缺少 `uv` 等 CLI 工具請協助安裝或提示我）。
3. 在專案根目錄執行 `uv sync` 安裝依賴；若 `/Applications/Xcode.app`（Xcode 26.0+）已安裝且完成授權，接著執行 `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer uv pip install apple-fm-sdk`。若尚未安裝完整版 Xcode，請先跳過 `apple-fm-sdk` 並提示我之後可從 App Store 安裝 Xcode 並開啟一次以啟用本地 LLM，不要中斷，繼續完成其餘工具的安裝與啟動。
4. 進入 `swift/apple-cli` 執行 `swift build -c release` 編譯 `apple-cli` 原生執行檔，完成後回到專案根目錄。
5. 執行 `uv run --no-sync pytest -m "not macos" -v` 確認合約測試全數通過。
6. 使用 `uv run --no-sync uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000` 在背景啟動服務，確認 `GET http://127.0.0.1:8000/health` 正常後，回報各功能可用狀態，並提供我 Scalar API 文件網址 `http://127.0.0.1:8000/docs` 與 MCP 端點 `http://127.0.0.1:8000/mcp/`。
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

> **注意**：`apple-fm-sdk` 未列入 `pyproject.toml` 鎖定依賴，安裝後請在 `uv run` 指令加上 `--no-sync`（例如 `uv run --no-sync ...`），避免 `uv` 自動將其從 `.venv` 移除。

### 2. 編譯 Swift CLI (`apple-cli`)

```bash
cd swift/apple-cli
swift build -c release
cd ../..
```

服務會自動偵測 `swift/apple-cli/.build/release/apple-cli`（亦可透過環境變數 `APPLE_CLI_PATH` 指定）。

### 3. 啟動服務

```bash
uv run --no-sync uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000
```

啟動後可存取：
- **Scalar 互動式 API 文件**：`http://127.0.0.1:8000/docs`
- **健康檢查**：`http://127.0.0.1:8000/health`
- **MCP Server (HTTP)**：`http://127.0.0.1:8000/mcp/`

---

## 文件擷取（PDF / 圖片）與環境變數

- **統一文件擷取（REST `POST /v1/documents/extract` / MCP `extract_document`）**：同時支援 PDF 與圖片；提供 `mode`（`auto`｜`digital`｜`ocr`，預設 `auto`）、`min_digital_chars`（預設 `20`）、`pages` 與 `langs` 選項（圖片不論 `mode` 一律使用 OCR）。
- **環境變數**：`APPLE_CLI_TIMEOUT` 可設定 `apple-cli` 執行逾時秒數（預設 `120` 秒，供多頁 OCR 使用）；`APPLE_CLI_PATH` 可覆寫執行檔路徑；`APPLE_FM_ALLOWED_PATHS` 可設定 MCP 本機檔案工具的允許目錄白名單（以 `:` 分隔）。

---

## API 與 MCP 工具總覽

### 系統與健康檢查（System & Health）
| 功能說明 | REST API | MCP Tool | 備註 |
| :--- | :--- | :--- | :--- |
| 健康檢查與 SDK / CLI 就緒狀態 | `GET /health` | — | 檢查 macOS 版本、`apple-fm-sdk` 與 `apple-cli` 狀態 |
| 互動式 API 文件介面 | `GET /docs` | — | Scalar OpenAPI UI |

### 本地 LLM（Apple Foundation Models）
| 功能說明 | REST API | MCP Tool | 備註 |
| :--- | :--- | :--- | :--- |
| 查詢可用本地模型規格 | `GET /v1/models` | — | 回傳模型 ID、`variant`、`context_size` |
| 計算文字 Token 數與剩餘視窗 | `POST /v1/tokens/count` | — | 依當前模型 context window 計算 |
| 對話生成（含工具呼叫） | `POST /v1/chat/completions` | `chat` | REST 支援 `stream: true` SSE 串流；MCP 為非串流 |

### 語音合成（Audio / TTS）
| 功能說明 | REST API | MCP Tool | 備註 |
| :--- | :--- | :--- | :--- |
| 文字轉語音（TTS） | `POST /v1/audio/speech` | `text_to_speech` | 支援 `wav`、`m4a`、`aiff`、語音 `voice` 與語速 `speed`（MCP 回傳 Base64） |

### 視覺與文件擷取（Vision & Documents）
| 功能說明 | REST API | MCP Tool | 備註 |
| :--- | :--- | :--- | :--- |
| 統一文件文字擷取（PDF + 圖片） | `POST /v1/documents/extract` | `extract_document` | Magic bytes 偵測；支援 `mode`（`auto`/`digital`/`ocr`）與 `min_digital_chars`；圖片一律走 OCR |
| 圖片 OCR 文字辨識 | `POST /v1/vision/ocr` | `ocr_image` | 回傳全文、逐行文字、信心度與座標框 |
| 條碼 / QR Code 偵測 | `POST /v1/vision/barcode` | `detect_barcodes` | 偵測影像中的條碼與 QR Code 內容 |
| 圖片去背（透明背景 PNG） | `POST /v1/vision/remove-bg` | `remove_background` | 移除背景保留前景，輸出透明 PNG |
| 文件版面結構解析 | `POST /v1/vision/document` | `parse_document` | 解析圖片中的段落、表格與清單結構（`RecognizeDocumentsRequest`） |

### macOS 系統工具（macOS Tools）
| 功能說明 | REST API | MCP Tool | 備註 |
| :--- | :--- | :--- | :--- |
| Spotlight 搜尋與檔案中繼資料 | `POST /v1/system/spotlight` | `spotlight_search` | 透過 `mdfind` 與 `mdls` 搜尋及讀取 Metadata |
| 圖片縮放、裁切與轉檔 | `POST /v1/system/resize-image` | `process_image` | 透過 `sips` 調整寬高、裁切或轉換格式 |
| 執行 Apple 捷徑 | — | `run_shortcut` | 透過 `shortcuts run` 執行指定捷徑（僅 MCP） |

### 已棄用與移除說明

為精簡重複介面並移除可輕易以原生指令取代的桌面工具，以下項目已移除（不保留向後相容）：

| 已移除項目 | 類型 | 替代方式 |
| :--- | :--- | :--- |
| `POST /v1/documents/pdf` / `extract_pdf` | REST / MCP | 與統一端點重複，請改用 `POST /v1/documents/extract` 與 MCP `extract_document` |
| `health_check`、`get_model_info`、`count_tokens` | MCP | 狀態查詢請改用 REST `GET /health`、`GET /v1/models`、`POST /v1/tokens/count` |
| `take_screenshot` | MCP | 請直接使用 macOS 內建 `screencapture` 指令 |
| `convert_document` / `POST /v1/system/convert-doc` | MCP / REST | 請直接使用 macOS 內建 `textutil -convert` 指令 |
| `clipboard_read`、`clipboard_write` | MCP | 請直接使用 macOS 內建 `pbpaste` / `pbcopy` 指令 |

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
- 本地 LLM（`apple-fm-sdk`）實機驗測報告：[docs/llm-e2e-test-report.md](docs/llm-e2e-test-report.md)
- MCP Server 實機測試報告：[docs/mcp-e2e-test-report.md](docs/mcp-e2e-test-report.md)
- 14 頁 PDF（Digital vs. Vision OCR）效能驗測報告：[docs/pdf-ocr-e2e-test-report.md](docs/pdf-ocr-e2e-test-report.md)
