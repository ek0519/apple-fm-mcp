# 04: 本地語音合成 TTS

**What to build:** 透過 `MacOSCLIService` 封裝 macOS `say` 與 `afconvert`，提供 OpenAI 相容 `POST /v1/audio/speech`（支援 `wav`/`m4a`/`aiff`、`voice`、`speed` 與暫存檔清理）及對應 MCP 工具 `text_to_speech`。

**Blocked by:** 01: 服務骨架、健康檢查與 Scalar 文件

**Status:** ready-for-agent

- [ ] `POST /v1/audio/speech` 對齊 OpenAI Speech API 參數（`input`、`voice`、`response_format`、`speed`）並回傳對應 `Content-Type` 音訊串流
- [ ] 支援 `wav`、`m4a`、`aiff` 輸出格式，不支援的格式回傳 `400` 驗證錯誤
- [ ] 請求結束後（含失敗情境）自動清理產生的暫存音訊檔
- [ ] MCP 工具 `text_to_speech` 共用 `MacOSCLIService` 並通過合約測試
