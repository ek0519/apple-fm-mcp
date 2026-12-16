# Apple FM Local Gateway — MCP Server 實機端到端測試報告

> **狀態**：`Partial Pass（14 / 17 個非 LLM 工具於真實 macOS 環境實測通過或驗證預期錯誤降級；3 個本地 LLM 工具因本機尚未安裝 Xcode.app 無法編譯 apple-fm-sdk 而回傳預期錯誤）`

## 1. 測試基本資訊

| 項目 | 內容 |
| :--- | :--- |
| 測試日期 | 2026-12-17 |
| 測試入口 | `http://127.0.0.1:8000/mcp/`（FastMCP Streamable HTTP）與 `app.state.mcp`（In-Memory `fastmcp.Client` + `APPLE_FM_ALLOWED_PATHS`） |
| 測試方式 | 自行編列 8 大真實情境，透過 `fastmcp.Client` 呼叫全部 17 個已註冊 MCP 工具（零 Mock，直接觸發真實 `apple-cli` 與 macOS CLI） |
| 裝置與 OS | Apple Silicon Mac mini / macOS 27.2（Build `26B123`，`arm64`） |
| `apple-cli` 狀態 | 已編譯 Release 版（`swift/apple-cli/.build/release/apple-cli`） |
| `apple-fm-sdk` 狀態 | 未安裝（本機僅安裝 `/Library/Developer/CommandLineTools`，缺少 `/Applications/Xcode.app`，`xcodebuild -version` 無法執行） |

---

## 2. 自行編列測試情境與執行結果

### 情境 S1：MCP 連線探索與系統健康檢查（HTTP `/mcp/`）
- **情境說明**：AI Agent 透過 Streamable HTTP 連線 `http://127.0.0.1:8000/mcp/`，列出所有可用工具並檢查底層環境健康狀態。
- **呼叫工具**：`list_tools()`、`health_check`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M01 | `list_tools()` | 回傳全部 17 個已註冊 MCP 工具 | ✅ | 回傳 `17` 個工具：`chat`, `clipboard_read`, `clipboard_write`, `convert_document`, `count_tokens`, `detect_barcodes`, `extract_pdf`, `get_model_info`, `health_check`, `ocr_image`, `parse_document`, `process_image`, `remove_background`, `run_shortcut`, `spotlight_search`, `take_screenshot`, `text_to_speech` |
| M02 | `health_check` | 顯示 macOS 版本、`apple-cli` 就緒與 `apple-fm-sdk` 狀態 | ✅ | 回傳 `status: "degraded"`、`macos: {system: "Darwin", version: "27.2"}`、`apple_cli: {available: true, executable: true}`、`apple_fm_sdk: {available: false, sdk_installed: false}` |

---

### 情境 S2：本地語音合成（HTTP `/mcp/`）
- **情境說明**：Agent 將文字轉為語音 WAV 音訊並以 Base64 回傳。
- **呼叫工具**：`text_to_speech`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M03 | `text_to_speech(input="Hello MCP", response_format="wav")` | 回傳有效 `audio/wav` Base64 與非零位元組長度 | ✅ | `content_type: "audio/wav"`、`format: "wav"`、`byte_length: 58224`，`audio_base64` 以 `UklGR...`（`RIFF`）開頭 |

---

### 情境 S3：螢幕擷取 → OCR 辨識工作流（桌面自動化 + Vision）
- **情境說明**：Agent 擷取目前 macOS 畫面，緊接著對截圖執行中英混合 OCR 文字辨識，並測試去背工具對純 UI 截圖的偵測降級。
- **呼叫工具**：`take_screenshot` → `ocr_image` → `remove_background`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M04 | `take_screenshot(output_path=..., silent=True)` | 成功擷取螢幕並寫入白名單目錄 PNG | ✅ | `ok: true`，產生 `shot.png`（`442,563` bytes） |
| M05 | `ocr_image(image_path=shot.png)` | 成功辨識截圖中的中英文文字與行數 | ✅ | 回傳 `79` 行文字與 `languages: ["zh-Hant", "zh-Hans", "en-US"]`，成功擷取畫面視窗繁體中文與英文內容 |
| M06 | `remove_background(input_path=shot.png, ...)` | 對無明確前景主體之截圖回傳明確錯誤碼 | ✅ | 正確回傳 `ToolError: [NO_FOREGROUND_FOUND] No foreground subject detected in image`（註：有主體圖片之去背已於 Scalar `/docs` T15 驗證 `200 OK`） |

---

### 情境 S4：文件結構解析、條碼偵測與 PDF 提取（Swift `apple-cli`）
- **情境說明**：Agent 解析允許目錄內的 PNG 與 PDF 檔案，取得結構化文字與條碼結果。
- **呼叫工具**：`parse_document`、`detect_barcodes`、`extract_pdf`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M07 | `parse_document(image_path=sample.png)` | 呼叫 `apple-cli document` 並回傳段落/表格/清單結構 | ✅ | 正常回傳 `{text, paragraphs, tables, lists}` JSON 結構（表格圖片實測另見 Scalar T13） |
| M08 | `detect_barcodes(image_path=sample.png)` | 呼叫 `apple-cli barcode` 並回傳 `barcodes` 清單 | ✅ | 正常回傳 `{"barcodes": []}`（QR Code 實測另見 Scalar T14） |
| M09 | `extract_pdf(pdf_path=sample.pdf)` | 提取 PDF 頁數與文字內容 | ✅ | `page_count: 1`、`text: "Hello MCP PDF 2026"`、`used_ocr: false` |

---

### 情境 S5：macOS 檔案搜尋、文件轉檔與圖片處理
- **情境說明**：Agent 透過 Spotlight 查詢檔案中繼資料、使用 `textutil` 將 `.txt` 轉為 `.html`，並使用 `sips` 縮放圖片尺寸。
- **呼叫工具**：`spotlight_search`、`convert_document`、`process_image`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M10 | `spotlight_search(path=note.txt, include_metadata=True)` | 回傳檔案路徑與 `mdls` 中繼資料 | ✅ | `ok: true`、`total: 1`，回傳 `kMDItemFSName: "note.txt"`、`kMDItemFSSize: 18` 等完整 metadata |
| M11 | `convert_document(input_path=note.txt, output_format="html", ...)` | 轉出 HTML 檔案並回傳大小 | ✅ | `ok: true`、`output_format: "html"`、`size_bytes: 533` |
| M12 | `process_image(input_path=sample.png, width=32, height=32, ...)` | 縮放圖片並寫入目標路徑 | ✅ | `ok: true`、`size_bytes: 206` |

---

### 情境 S6：剪貼簿讀寫與捷徑執行（桌面自動化）
- **情境說明**：Agent 寫入文字至 macOS 剪貼簿並立即讀回驗證一致性；另外呼叫不存在的捷徑名稱驗證 `shortcuts run` 錯誤處理。
- **呼叫工具**：`clipboard_write`、`clipboard_read`、`run_shortcut`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M13 | `clipboard_write(content="mcp-http-test-2026")` | 成功寫入剪貼簿並回傳寫入位元組數 | ✅ | `ok: true`、`bytes_written: 18` |
| M14 | `clipboard_read()` | 讀回相同剪貼簿內容 | ✅ | `ok: true`、`content: "mcp-http-test-2026"` |
| M15 | `run_shortcut(name="__nonexistent_mcp_shortcut__")` | 捕捉 `shortcuts` CLI 失敗並回傳結構化錯誤 | ✅ | `ok: false`、`error.code: "command_failed"`、`command: "shortcuts"`、`returncode: 1` |

---

### 情境 S7：路徑白名單安全邊界測試（Security Guardrail）
- **情境說明**：Agent 嘗試存取未授權的系統路徑（如 `/etc/passwd`、`/etc/hosts`），驗證 MCP 工具是否嚴格拒絕。
- **呼叫工具**：`ocr_image`（HTTP 未設定白名單）、`convert_document`（設定暫存白名單）

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M16 | `ocr_image("/etc/passwd")` 與 `convert_document("/etc/hosts", "html")` | 兩者皆拒絕存取並回傳 `path_access_denied` | ✅ | 分別回傳 `ToolError: [path_access_denied]` 與 `ok: false, error.code: "path_access_denied"` |

---

### 情境 S8：本地 Apple Foundation Models 工具（LLM）
- **情境說明**：在未安裝 `apple-fm-sdk` 的環境呼叫本地模型工具，驗證延遲載入與錯誤訊息一致性。
- **呼叫工具**：`get_model_info`、`count_tokens`、`chat`

| 編號 | 工具 / 操作 | 預期結果 | 狀態 | 實測結果 |
| :--- | :--- | :--- | :---: | :--- |
| M17 | `get_model_info` / `count_tokens` / `chat` | 應於裝有 Xcode 與 Apple Intelligence 的內建開機環境回傳推論結果；目前環境應明確回報 SDK 未安裝 | ⏸️ | 皆回傳 `ToolError: apple-fm-sdk is not installed: No module named 'apple_fm_sdk'`（待安裝 `Xcode.app` 並於內建磁碟啟用 Apple Intelligence 後補測） |

---

## 3. 總結

- **非 LLM MCP 工具（14 / 14）**：透過 HTTP `/mcp/` 與白名單實機測試，**全數完成實機驗證**（含 `take_screenshot` → `ocr_image` 串接、`text_to_speech`、`clipboard_write`/`read`、`spotlight_search`、`convert_document`、`process_image`、`extract_pdf`、`run_shortcut` 錯誤處理與 `path_access_denied` 安全邊界）。
- **本地 LLM MCP 工具（3 項待補測）**：`get_model_info`、`count_tokens`、`chat` 受限於目前系統缺少 `Xcode.app`（無法編譯 `apple-fm-sdk`），待補齊 Xcode 與 Apple Intelligence 環境後即可完成最後驗證。
