# 03: Chat Completions SSE 串流、結構化輸出與 Tool Calling

**What to build:** 擴充 `POST /v1/chat/completions` 支援 `stream: true`（標準 OpenAI SSE 串流與 `[DONE]`）、`response_format` JSON Schema 轉譯與降級驗證錯誤，以及 `tools` / `tool_choice` Function Calling。

**Blocked by:** 02: 模型查詢、Token 計算與基礎對話

**Status:** ready-for-agent

- [ ] `stream: true` 回傳 `text/event-stream`，符合 OpenAI chunk `delta` 格式並以 `data: [DONE]` 結束
- [ ] `response_format` 支援基本 JSON Schema 轉譯至 `apple-fm-sdk`，不支援的複雜 Schema 回傳明確 `400` 驗證錯誤
- [ ] `tools` 與 `tool_choice` 正確轉譯並於模型要求呼叫工具時回傳標準 OpenAI `tool_calls` 結構
- [ ] 以上三項功能皆具備透過 Fake `FMBackend` 驅動的 FastAPI 合約測試
