# Apple FM Local Gateway — 系統規格書（v1）

## Problem Statement

在 Apple Silicon Mac（macOS 26.0+）上，開發者與本地 AI Agent 雖然可以透過 Apple 官方的 `apple-fm-sdk` 免費離線呼叫 Apple Intelligence 模型，但實際整合時面臨幾個痛點：

1. **缺乏標準介面**：`apple-fm-sdk` 僅提供 Python 介面，無法直接被現有的 OpenAI 相容客戶端（如 OpenAI SDK、Open WebUI、各式 IDE 外掛）或支援 MCP（Model Context Protocol）的 AI Agent 調用。
2. **原生視覺與文件能力缺口**：`apple-fm-sdk` 本身不含 OCR、文件表格結構解析、PDF 提取、圖片去背或條碼辨識，而 Apple 原生的 Vision 與 PDFKit 框架沒有官方 Python SDK，難以與 Python 工作流整合。
3. **本機工具分散**：macOS 內建許多高實用性的本地指令（如語音合成 `say`、Spotlight 搜尋 `mdfind`、文件轉檔 `textutil`、圖片處理 `sips`、截圖與捷徑），但缺少統一的 HTTP API 與 MCP 工具入口，也不便搭配 API 文件進行測試與探索。

## Solution

建立一個本地執行的 **Apple FM Gateway**，以單一 FastAPI 服務為核心，同時暴露 **OpenAI 相容 REST API**、**Apple 本地視覺／文件／系統工具 REST API**、**Scalar 互動式 API 文件**，以及掛載於同一服務下的 **FastMCP Server**：

- 所有 OpenAI 相容客戶端可直接連線使用本機 Apple Foundation Models（含 SSE 串流、結構化輸出與 Tool Calling）及本地文字轉語音（TTS）。
- 針對沒有官方 Python SDK 的 Apple 原生框架（Vision、PDFKit），封裝為單一 Swift 編譯執行檔 `apple-cli`，統一以 JSON 與 Python 服務層交換資料。
- 針對 macOS 內建 CLI 工具，由 Python 服務層統一封裝並提供安全邊界與權限提示。
- REST API 與 MCP Tools 共用同一套底層服務層，確保行為一致、維護單一來源，並透過 Scalar UI 提供完整的即時 API 測試體驗。

## User Stories

1. 身為 OpenAI 生態系開發者，我希望透過 `GET /v1/models` 查詢本機可用的 Apple Foundation Model 及其 Context 上限與變體資訊，以便客戶端能正確列出並選擇本地模型。
2. 身為 OpenAI 生態系開發者，我希望透過標準 `POST /v1/chat/completions` 進行單輪與多輪對話（含 System Prompt 與溫度等生成參數），以便無痛切換既有的 OpenAI SDK 程式碼到本地模型。
3. 身為聊天介面使用者，我希望 `POST /v1/chat/completions` 支援 `stream: true` 的標準 OpenAI SSE 串流格式，以便即時逐字看到模型輸出。
4. 身為後端開發者，我希望在 `POST /v1/chat/completions` 中透過 `response_format` 指定結構化輸出，以便直接取得符合結構定義的 JSON 結果。
5. 身為 AI Agent 開發者，我希望在 `POST /v1/chat/completions` 中傳入 `tools` 與 `tool_choice`，以便利用本地模型的 Function Calling 能力驅動外部工具。
6. 身為開發者，我希望當請求內容超過本地模型 4,096 Token Context 上限時，API 回傳標準 OpenAI `400 context_length_exceeded` 錯誤格式，以便客戶端能正確觸發截斷或摘要策略。
7. 身為開發者，我希望當本機模型觸發 Apple 內建安全護欄（Guardrail）或推論異常時，API 回傳清楚的標準錯誤碼與訊息，以便除錯與向使用者提示。
8. 身為開發者，我希望有多個並發推論請求同時抵達時，服務能自動排隊依序執行而非互相搶佔崩潰，以便在多客戶端同時連線時保持穩定。
9. 身為開發者，我希望透過 `POST /v1/tokens/count` 計算任意輸入文字的 Token 數與剩餘 Context 空間，以便在送出請求前做好 Chunking 與提示詞預算控管。
10. 身為開發者，我希望透過 OpenAI 相容的 `POST /v1/audio/speech` 將文字轉換為語音音檔（支援指定語音、語速與輸出格式），以便在本地離線使用 TTS 能力。
11. 身為文件處理使用者，我希望透過 `POST /v1/vision/ocr` 上傳圖片並取得繁體中文、簡體中文與英文的完整文字、逐行內容、Bounding Box 座標與信心分數，以便零成本離線辨識圖片文字。
12. 身為文件處理使用者，我希望透過 `POST /v1/vision/document` 解析文件圖片中的段落、表格與清單結構，以便將發票、報表或掃描頁轉成結構化資料。
13. 身為自動化開發者，我希望透過 `POST /v1/vision/barcode` 辨識圖片中的 QR Code 與條碼內容及格式，以便在流程中自動讀取條碼資訊。
14. 身為內容創作者或開發者，我希望透過 `POST /v1/vision/remove-bg` 上傳圖片並取得透明背景 PNG，以便本地快速完成圖片去背。
15. 身為文件處理使用者，我希望透過 `POST /v1/documents/pdf` 上傳 PDF 並提取文字、頁數與中繼資料（並可選擇在純圖片掃描頁自動 fallback 至 OCR），以便將 PDF 內容輸入後續 AI 處理流程。
16. 身為 Mac 使用者，我希望透過 `POST /v1/system/spotlight` 以 Spotlight 條件搜尋本地檔案並查詢檔案中繼資料，以便快速定位本機文件。
17. 身為文件處理使用者，我希望透過 `POST /v1/system/convert-doc` 在 `docx`、`rtf`、`html`、`txt` 之間互轉文件格式，以便將各類本機文件統一為純文字或指定格式。
18. 身為開發者，我希望透過 `POST /v1/system/resize-image` 調整圖片尺寸、裁切或轉換格式，以便在 OCR 或去背前後完成圖片前處理。
19. 身為 API 使用者，我希望在瀏覽器開啟 `GET /docs` 即可使用 Scalar 互動式 API 文件直接查看規格並發送測試請求，以便快速驗證所有端點。
20. 身為維運或開發者，我希望透過 `GET /health` 一次檢查 macOS 版本、`apple-fm-sdk` 可用性與 `apple-cli` 執行檔狀態，以便在啟動或除錯時立即確認環境是否就緒。
21. 身為 MCP 客戶端使用者（如支援 MCP 的 IDE 或桌面 Agent），我希望透過單一 `/mcp` 端點連線並呼叫 `chat`、`count_tokens` 與 `get_model_info` 工具，以便在 Agent 工作流中使用本地 Apple 模型。
22. 身為 MCP 客戶端使用者，我希望透過 MCP 工具直接呼叫 `ocr_image`、`parse_document`、`detect_barcodes`、`remove_background` 與 `extract_pdf` 處理本機檔案，以便讓 Agent 自主讀取圖片與 PDF 內容。
23. 身為 MCP 客戶端使用者，我希望透過 MCP 工具呼叫 `text_to_speech` 將文字輸出為本機音檔或朗讀，以便賦予 Agent 語音輸出能力。
24. 身為 MCP 客戶端使用者，我希望透過 MCP 工具呼叫 `spotlight_search`、`convert_document` 與 `process_image`，以便讓 Agent 搜尋並整理本機檔案。
25. 身為 MCP 客戶端使用者，我希望透過 MCP 工具呼叫 `take_screenshot`、`run_shortcut`、`clipboard_read` 與 `clipboard_write`，以便讓 Agent 整合 macOS 剪貼簿、截圖與捷徑自動化。
26. 身為本機服務管理者，我希望當 `take_screenshot` 或 `run_shortcut` 尚未取得 macOS 系統授權時，工具能回傳明確的授權指引錯誤而不影響其他功能運作，以便順利排除權限問題。
27. 身為本機服務管理者，我希望透過 REST 上傳的暫存檔在請求結束後自動清理，且 MCP 直接讀取本機路徑時可透過目錄白名單控管存取範圍，以便兼顧磁碟空間與本機檔案安全。

## Implementation Decisions

### 整體架構與模組劃分
- **單一整合服務**：以 FastAPI 作為主 ASGI 應用，掛載 OpenAI 相容路由、Apple 工具路由、Scalar 文件（`/docs`），並將 FastMCP Server 掛載於 `/mcp`。
- **共用服務層（Single Service Layer）**：REST 路由與 FastMCP 工具不直接操作 SDK 或 subprocess，一律透過三個獨立服務模組：
  - **FMService**：封裝 `apple-fm-sdk` 的模型查詢、Token 計算、單輪／多輪對話、SSE 串流、結構化輸出與 Tool Calling。內部以可設定上限的非同步訊號量（預設並發數 1）排隊控管本地推論。
  - **SwiftCLIService**：封裝呼叫自建單一執行檔 `apple-cli` 的非同步程序管理、逾時控制與 JSON 結果解析。
  - **MacOSCLIService**：封裝 macOS 內建指令（`say`、`afconvert`、`mdfind`、`mdls`、`textutil`、`sips`、`screencapture`、`shortcuts`、`pbcopy`、`pbpaste`）的非同步呼叫、輸出解析與權限錯誤轉譯。
- **依賴注入（Dependency Injection）**：透過底層抽象介面注入 Native Backends（`FMBackend` 與 `SubprocessRunner`），讓上層服務與路由可完全脫離真實硬體與作業系統進行合約測試。

### OpenAI 相容契約與降級規則
- **聊天補全（`POST /v1/chat/completions`）**：
  - 完整支援標準 OpenAI `messages`（`system`、`user`、`assistant`、`tool`）、`temperature`、`max_tokens`、`stream`（SSE `data: {...}\n\n` 與 `[DONE]` 結尾）。
  - `response_format` 與 `tools` 透過轉譯層對應至 `apple-fm-sdk` 的結構化生成與 Tool 定義；若傳入 Apple FM 不支援的複雜 JSON Schema 語法（如過深巢狀或未支援關鍵字），回傳明確的 `400` 驗證錯誤而非靜默失敗。
  - 錯誤統一封裝為標準 OpenAI Error 物件，明確區分 `context_length_exceeded`、Guardrail 拒絕與模型不可用狀態。
- **語音合成（`POST /v1/audio/speech`）**：
  - 底層以 `say` 產生音訊並視需求以 `afconvert` 轉碼為請求格式（支援 `wav`、`m4a`、`aiff`），對齊 OpenAI Speech API 請求參數（`input`、`voice`、`response_format`、`speed`）並回傳正確 `Content-Type` 的音訊串流。

### Swift CLI (`apple-cli`) 契約
- 使用單一 Swift Package 編譯為單一原生執行檔 `apple-cli`，不依賴第三方 Python 橋接套件（如 PyObjC）。
- 所有子命令（`ocr`、`document`、`barcode`、`remove-bg`、`pdf`）統一透過 stdout 回傳結構化 JSON 信封：成功時包含 `ok: true` 與 `data` 載荷；失敗時包含 `ok: false` 與含 `code`、`message` 的 `error` 物件，並搭配非零 exit code。
- `ocr` 使用 `RecognizeTextRequest`（預設支援繁中、簡中、英文）；`document` 使用 macOS 26 `RecognizeDocumentsRequest`；`barcode` 使用 `DetectBarcodesRequest`；`remove-bg` 使用 `GenerateForegroundInstanceMaskRequest`；`pdf` 使用 `PDFKit` 並支援指定頁碼範圍與掃描頁 OCR fallback。

### 檔案處理與安全邊界
- **REST 端點**：圖片、PDF 與文件轉檔端點支援 `multipart/form-data` 上傳，於請求範圍內建立暫存檔並在 `finally` 中保證清除。
- **MCP 工具**：支援直接傳入本機檔案路徑，並提供可設定的允許存取目錄白名單（未設定或超出範圍時明確拒絕）。
- **權限降級**：需要額外 macOS 系統權限的工具（如螢幕截圖、執行捷徑）若回傳權限拒絕錯誤，轉譯為結構化錯誤並提示需開啟的 macOS 隱私權項目，不影響服務啟動與其他功能。

### 互動式文件與健康檢查
- FastAPI 關閉預設 Swagger/ReDoc 或以 Scalar（`scalar-fastapi`）作為 `/docs` 的互動式 OpenAPI 文件介面。
- `GET /health` 回傳結構化狀態，分別標示 macOS 版本、`apple-fm-sdk` 可用性與 `apple-cli` 執行檔是否存在與可執行。

## Testing Decisions

### 測試原則
- 僅測試**外部可觀察行為**（HTTP 狀態碼、OpenAI JSON/SSE 格式、錯誤契約、MCP 工具介面與回傳值、暫存檔清理與並發排隊行為），不針對私有函式或內部實作細節撰寫脆弱的單元測試。

### 測試切點（Testing Seams）與測試範圍
本專案為全新建立（無既有測試先例），採用**最高層入口 + 單一底層注入 Seam** 策略：

1. **測試驅動入口**：
   - 所有 REST API 行為直接透過真實的 FastAPI ASGI App 發送 HTTP 與 SSE 請求驗證。
   - 所有 MCP 工具直接透過 FastMCP in-memory Client 呼叫驗證，確保 Schema 註冊與共用服務層行為正確。
2. **單一替換 Seam（Native Backend Boundary）**：
   - 僅在 `FMBackend` 與 `SubprocessRunner` 介面處注入 Fake 實作，用於預設自動化測試（不依賴 Apple Intelligence 模型或 macOS 系統權限）：
     - 驗證 `GET /v1/models`、`POST /v1/chat/completions`（非串流、SSE 串流、結構化輸出、Tool Calling、Context 超限與 Guardrail 錯誤對應、Semaphore 並發排隊）。
     - 驗證 `POST /v1/audio/speech`、`POST /v1/tokens/count`、所有 Vision／PDF／macOS 工具端點與對應 MCP 工具的請求驗證、JSON 解析、錯誤轉譯、路徑白名單與暫存檔自動清理。
3. **本機 macOS 實機整合測試（零 Mock）**：
   - 標記為獨立測試群組（`macos` marker），於本機 Apple Silicon macOS 環境手動執行，直接呼叫真實的 `apple-fm-sdk`、編譯後的 `apple-cli` 與 macOS 內建指令，驗證實際模型推論、OCR、PDF 提取、條碼辨識、去背、TTS 與 Spotlight 搜尋。

## Out of Scope

以下項目明確排除於 v1 規格之外：

- **Apple `Translation` Framework**：因高度綁定 SwiftUI／GUI 語言包下載流程，不適合作為無頭 CLI 服務（翻譯需求可直接透過 `apple-fm-sdk` 完成）。
- **個人資料與需簽章／Entitlements 之 Apple 框架**：`EventKit`（行事曆／提醒）、`Contacts`、`PhotoKit`、`UserNotifications`、`CoreLocation`、`WeatherKit`、`HomeKit`、`CloudKit`、`ShazamKit`。
- **`apple-fm-sdk` 圖片理解（Multimodal Input）**：依賴 macOS 27 與更新版 SDK，macOS 26 環境不支援。
- **`NaturalLanguage` (`NLEmbedding`) 作為 `/v1/embeddings`**：傳統靜態向量對繁體中文語意檢索品質落差大，v1 不實作 Embedding 端點。
- **`Speech` / `SpeechAnalyzer` 語音轉文字（`/v1/audio/transcriptions`）**：涉及額外語音辨識權限與離線語音資產限制，暫不納入 v1。
- **macOS `.app` Bundle 封裝、Apple Developer Code Signing、背景 `launchd` Daemon 與遠端多使用者驗證機制**。

## Further Notes

- **系統與執行環境需求**：Apple Silicon（M1 或更新）、macOS 26.0+、Python 3.10+、Xcode 26.0+（用於編譯 `apple-cli`），且系統設定中須已啟用 Apple Intelligence 並完成本地模型下載。
- **後續擴充方向（v2 候選）**：若未來需要高品質本地 `/v1/embeddings` 或 `/v1/audio/transcriptions`，可評估整合 `mlx` / `mlx-lm` 或實測 macOS 26+ `SpeechAnalyzer`；若需長期背景常駐，可再評估打包與 TCC 權限配置。
