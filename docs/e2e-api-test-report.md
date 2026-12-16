# Apple FM Local Gateway — 實際 API 功能測試報告（Scalar `/docs` 瀏覽器實測）

> **狀態**：`Partial Pass（非 LLM 端點全數通過；LLM 端點因外接硬碟開機環境停用 Apple Intelligence 而回傳 503 model_unavailable，待切回內建硬碟後補測）`

## 1. 測試基本資訊

| 項目 | 內容 |
| :--- | :--- |
| 測試日期 | 2026-12-17 |
| 測試入口 | `http://127.0.0.1:8000/docs`（Scalar OpenAPI UI） |
| 測試方式 | 透過內建瀏覽器開啟 `/docs`，於 Scalar 介面逐一操作並送出實際請求 |
| 裝置與 OS | Apple Silicon / Darwin 27.3（外接硬碟開機環境） |
| Python / `apple-fm-sdk` | Python（`uv` `.venv`）/ `apple-fm-sdk==0.2.3`（`sdk_installed: true`, `available: false`, `reason: "2"`） |
| `apple-cli` 狀態 | 已編譯 Release 版（`swift/apple-cli/.build/release/apple-cli`） |
| Apple Intelligence | 外接硬碟開機停用（待切回 Mac 內建硬碟後補測 T03–T09、T11） |

---

## 2. 測試前準備（Pre-flight）

- [x] `apple-cli` 已透過 SwiftPM 編譯完成並可執行
- [x] FastAPI 服務已於本機啟動且無啟動錯誤
- [x] 已備妥測試素材（供 Scalar 介面 Multipart 上傳測試）：
  - [x] 中英混合文字圖片（`ocr_sample.png`）
  - [x] 含表格／段落的文件圖片（`doc_sample.png`）
  - [x] QR Code 圖片（`qr_sample.png`）
  - [x] 含主體的圖片（`fg_sample.png`）
  - [x] 文字型 PDF 與掃描型 PDF（`text_sample.pdf`、`scanned_sample.pdf`）
  - [x] `.txt` 測試檔（`doc_sample.txt`）

---

## 3. 測試項目與結果紀錄

### 3.1 Scalar 文件與系統健康檢查

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T01 | 開啟 `GET /docs` | Scalar UI 完整載入，無 console error，左側列出所有端點群組與 Request/Response Schema | ✅ | `200`；載入 `Apple FM Local Gateway`（`0.1.0 · OpenAPI 3.1.0`），列出 `System`、`Foundation Models`、`Audio`、`Vision`、`Documents`、`Models` 群組，初始與最終頁面 `0` console errors |
| T02 | `GET /health` | 回傳 `200`，明確顯示 macOS 版本、`apple-fm-sdk` 可用、`apple-cli` 就緒 | ✅ | `200 OK`；`status: "degraded"`、`macos: {system: "Darwin", version: "27.3"}`、`apple_fm_sdk: {available: false, sdk_installed: true, reason: "2"}`、`apple_cli: {available: true, executable: true}` |

### 3.2 OpenAI 相容端點

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T03 | `GET /v1/models` | 回傳 `200`，符合 OpenAI list 格式，包含本機模型 ID 與 `context_size` | ⏸️ | `503 Service Unavailable`（`code: "model_unavailable", message: "2"`；外接硬碟停用 Apple Intelligence，待切回內建硬碟補測） |
| T04 | `POST /v1/chat/completions`（單輪） | `stream: false`，回傳 `200` 與標準 `choices[0].message.content`、`usage` | ⏸️ | `503 Service Unavailable`（`code: "model_unavailable", message: "2"`；待切回內建硬碟補測） |
| T05 | `POST /v1/chat/completions`（多輪＋System） | 帶入 `system` 與多輪歷史 `messages`，回答符合角色與上下文 | ⏸️ | 同 T04，待切回內建硬碟補測 |
| T06 | `POST /v1/chat/completions`（SSE 串流） | `stream: true`，以 `text/event-stream` 逐段回傳 `delta.content` 並以 `[DONE]` 結束 | ⏸️ | 同 T04，待切回內建硬碟補測 |
| T07 | `POST /v1/chat/completions`（結構化輸出） | 帶入 `response_format` JSON Schema，回傳合法且符合欄位定義的 JSON | ⏸️ | 驗證錯誤路徑實測通過：`400 Bad Request`（`code: "unsupported_schema"`, `param: "response_format"`）；正常生成路徑待切回內建硬碟補測 |
| T08 | `POST /v1/chat/completions`（Tool Calling） | 帶入 `tools` 定義，模型正確回傳 `tool_calls` 結構 | ⏸️ | 同 T04，待切回內建硬碟補測 |
| T09 | `POST /v1/chat/completions`（Context 超限） | 送出超過 4,096 tokens 的輸入，回傳 `400` 且錯誤碼為 `context_length_exceeded` | ⏸️ | 同 T04，待切回內建硬碟補測 |
| T10 | `POST /v1/audio/speech` | 傳入文字與格式（如 `wav` / `m4a`），回傳 `200`、正確音訊 `Content-Type` 且檔案非空 | ✅ | `200 OK`；`content-type: audio/wav`、`content-length: 82290` bytes、`speech.wav` |

### 3.3 Apple 視覺與文件端點（`apple-cli` / `apple-fm-sdk`）

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T11 | `POST /v1/tokens/count` | 輸入中英文測試句，回傳 `200` 與正確 Token 數、剩餘 Context 額度 | ⏸️ | `503 Service Unavailable`（`code: "model_unavailable", message: "2"`；待切回內建硬碟補測） |
| T12 | `POST /v1/vision/ocr` | 上傳中英混合圖片，回傳 `200`、全文、逐行內容、Bounding Box 與信心分數 | ✅ | `200 OK`；回傳 434 B JSON，成功辨識 `"Apple FM Local Gateway\n繁體中文辨識測試2026"`（2 行，`zh-Hant`/`zh-Hans`/`en-US`） |
| T13 | `POST /v1/vision/document` | 上傳含表格文件圖片，回傳 `200` 與段落／表格／清單結構 | ✅ | `200 OK`；回傳 1,843 B JSON，成功解析 8 個段落與 1 個 3×2 表格（`Device`/`Count`、`Mac Studio`/`12`、`MacBook Pro`/`24`） |
| T14 | `POST /v1/vision/barcode` | 上傳 QR Code 圖片，回傳 `200` 與正確解碼內容、條碼類型 | ✅ | `200 OK`；回傳 201 B JSON，解碼 `payload: "https://apple.com"`、`symbology: "VNBarcodeSymbologyQR"` |
| T15 | `POST /v1/vision/remove-bg` | 上傳主體圖片，回傳 `200` 與透明背景 PNG（`image/png`） | ✅ | `200 OK`；`content-type: image/png`、`content-length: 17435` bytes |
| T16 | `POST /v1/documents/pdf`（文字型） | 上傳文字型 PDF，回傳 `200`、各頁文字、頁數與 Metadata | ✅ | `200 OK`；回傳 383 B JSON，`page_count: 1`、`used_ocr: false`，完整提取 PDF 文字 |
| T17 | `POST /v1/documents/pdf`（掃描型 OCR） | 上傳掃描型 PDF 並啟用 OCR fallback，回傳 `200` 與辨識文字 | ✅ | `200 OK`；回傳 334 B JSON，`page_count: 1`、`used_ocr: true`，成功 OCR 辨識 `"Scanned PDF OCR Fallback..."` |

### 3.4 macOS 系統工具端點

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T18 | `POST /v1/system/spotlight` | 搜尋專案內已知關鍵字／檔名，回傳 `200` 與符合的本機檔案清單 | ✅ | `200 OK`；搜尋 `spec.md` 回傳 `total: 50`，首筆包含 `/Users/ekman/Sites/apple-fm/docs/spec.md` |
| T19 | `POST /v1/system/convert-doc` | 上傳 `.txt` 或 `.html` 轉為目標格式，回傳 `200` 與正確轉換結果 | ✅ | `200 OK`；`doc_sample.txt` 轉 `html`，`content-type: text/html; charset=utf-8`（594 B，`doc_sample.html`） |
| T20 | `POST /v1/system/resize-image` | 上傳圖片指定寬高或格式，回傳 `200` 與縮放後的圖片 | ✅ | `200 OK`；`ocr_sample.png`（`width=200`）回傳 `image/png`（4,685 bytes） |

---

## 4. 實測總結與問題追蹤

- **通過 / 可測總計**：`12 / 12`（非 LLM 端點 T01–T02、T10、T12–T20 全數 `200 OK` 通過；自動化合約測試 `uv run pytest -m "not macos" -v` `58 passed`）
- **外接硬碟環境待補測（`8` 項）**：T03–T09、T11（因外接硬碟開機停用 Apple Intelligence，實測確認皆正確回傳 `503 model_unavailable`；T07 schema 驗證錯誤路徑已實測 `400 unsupported_schema`）
- **Scalar 測試截圖**：`/Users/ekman/.gemini/antigravity/brain/f2787b76-7a50-4356-8f0c-66246068e85e/browser_evidence/fa92eb6f-d10c-4cfa-a037-f7682ca3c5f9/final_step_113.png`

### 發現問題清單

| 編號 | 對應測項 | 問題描述 | 嚴重度 | 處理狀態 |
| :--- | :--- | :--- | :--- | :--- |
| I-01 | T03–T09, T11 | 目前測試機由外接硬碟開機，macOS 停用 Apple Intelligence（`is_available() == (False, 2)`），導致 LLM 端點回傳 `503 model_unavailable` | 環境限制 | 預期行為；待切回 Mac 內建硬碟後補測 |
