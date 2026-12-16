# Apple FM Local Gateway — 實際 API 功能測試報告（Scalar `/docs` 瀏覽器實測）

> **狀態**：`Pending`（待專案實作完成並啟動本機服務後，透過右側瀏覽器操作 `/docs` 逐項實測並填寫結果）

## 1. 測試基本資訊

| 項目 | 內容 |
| :--- | :--- |
| 測試日期 | _待填寫_ |
| 測試入口 | `http://127.0.0.1:8000/docs`（Scalar OpenAPI UI） |
| 測試方式 | 透過內建瀏覽器開啟 `/docs`，於 Scalar 介面逐一操作並送出實際請求 |
| 裝置與 OS | _待填寫（Apple Silicon / macOS 版本）_ |
| Python / `apple-fm-sdk` | _待填寫_ |
| `apple-cli` 狀態 | _待填寫（Swift 版本與編譯狀態）_ |
| Apple Intelligence | _待填寫（已啟用／模型已下載）_ |

---

## 2. 測試前準備（Pre-flight）

- [ ] `apple-cli` 已透過 SwiftPM 編譯完成並可執行
- [ ] FastAPI 服務已於本機啟動且無啟動錯誤
- [ ] 已備妥測試素材（供 Scalar 介面 Multipart 上傳測試）：
  - [ ] 中英混合文字圖片（OCR 用）
  - [ ] 含表格／段落的文件圖片（Document 結構解析用）
  - [ ] QR Code 圖片（Barcode 辨識用）
  - [ ] 含主體的圖片（Remove-BG 去背用）
  - [ ] 文字型 PDF 與掃描型 PDF（PDF 提取用）
  - [ ] `.txt` 或 `.html` 測試檔（`textutil` 轉檔用）

---

## 3. 測試項目與結果紀錄

### 3.1 Scalar 文件與系統健康檢查

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T01 | 開啟 `GET /docs` | Scalar UI 完整載入，無 console error，左側列出所有端點群組與 Request/Response Schema | ⬜ | |
| T02 | `GET /health` | 回傳 `200`，明確顯示 macOS 版本、`apple-fm-sdk` 可用、`apple-cli` 就緒 | ⬜ | |

### 3.2 OpenAI 相容端點

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T03 | `GET /v1/models` | 回傳 `200`，符合 OpenAI list 格式，包含本機模型 ID 與 `context_size` | ⬜ | |
| T04 | `POST /v1/chat/completions`（單輪） | `stream: false`，回傳 `200` 與標準 `choices[0].message.content`、`usage` | ⬜ | |
| T05 | `POST /v1/chat/completions`（多輪＋System） | 帶入 `system` 與多輪歷史 `messages`，回答符合角色與上下文 | ⬜ | |
| T06 | `POST /v1/chat/completions`（SSE 串流） | `stream: true`，以 `text/event-stream` 逐段回傳 `delta.content` 並以 `[DONE]` 結束 | ⬜ | |
| T07 | `POST /v1/chat/completions`（結構化輸出） | 帶入 `response_format` JSON Schema，回傳合法且符合欄位定義的 JSON | ⬜ | |
| T08 | `POST /v1/chat/completions`（Tool Calling） | 帶入 `tools` 定義，模型正確回傳 `tool_calls` 結構 | ⬜ | |
| T09 | `POST /v1/chat/completions`（Context 超限） | 送出超過 4,096 tokens 的輸入，回傳 `400` 且錯誤碼為 `context_length_exceeded` | ⬜ | |
| T10 | `POST /v1/audio/speech` | 傳入文字與格式（如 `wav` / `m4a`），回傳 `200`、正確音訊 `Content-Type` 且檔案非空 | ⬜ | |

### 3.3 Apple 視覺與文件端點（`apple-cli` / `apple-fm-sdk`）

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T11 | `POST /v1/tokens/count` | 輸入中英文測試句，回傳 `200` 與正確 Token 數、剩餘 Context 額度 | ⬜ | |
| T12 | `POST /v1/vision/ocr` | 上傳中英混合圖片，回傳 `200`、全文、逐行內容、Bounding Box 與信心分數 | ⬜ | |
| T13 | `POST /v1/vision/document` | 上傳含表格文件圖片，回傳 `200` 與段落／表格／清單結構 | ⬜ | |
| T14 | `POST /v1/vision/barcode` | 上傳 QR Code 圖片，回傳 `200` 與正確解碼內容、條碼類型 | ⬜ | |
| T15 | `POST /v1/vision/remove-bg` | 上傳主體圖片，回傳 `200` 與透明背景 PNG（`image/png`） | ⬜ | |
| T16 | `POST /v1/documents/pdf`（文字型） | 上傳文字型 PDF，回傳 `200`、各頁文字、頁數與 Metadata | ⬜ | |
| T17 | `POST /v1/documents/pdf`（掃描型 OCR） | 上傳掃描型 PDF 並啟用 OCR fallback，回傳 `200` 與辨識文字 | ⬜ | |

### 3.4 macOS 系統工具端點

| 編號 | 端點 / 操作 | 測試重點與預期結果 | 狀態 | 實際 HTTP / 觀察結果 |
| :--- | :--- | :--- | :---: | :--- |
| T18 | `POST /v1/system/spotlight` | 搜尋專案內已知關鍵字／檔名，回傳 `200` 與符合的本機檔案清單 | ⬜ | |
| T19 | `POST /v1/system/convert-doc` | 上傳 `.txt` 或 `.html` 轉為目標格式，回傳 `200` 與正確轉換結果 | ⬜ | |
| T20 | `POST /v1/system/resize-image` | 上傳圖片指定寬高或格式，回傳 `200` 與縮放後的圖片 | ⬜ | |

---

## 4. 實測總結與問題追蹤

- **通過 / 總計**：`0 / 20`
- **Scalar 測試截圖**：_待執行後補上截圖紀錄_

### 發現問題清單

| 編號 | 對應測項 | 問題描述 | 嚴重度 | 處理狀態 |
| :--- | :--- | :--- | :--- | :--- |
| — | — | _尚無紀錄_ | — | — |
