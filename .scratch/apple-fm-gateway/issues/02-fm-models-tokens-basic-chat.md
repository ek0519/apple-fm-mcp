# 02: 模型查詢、Token 計算與基礎對話

**What to build:** 透過 `FMService` 串接 `apple-fm-sdk`（含 Semaphore 並發排隊、Context 超限 `400 context_length_exceeded` 與 Guardrail 錯誤對應），同時暴露 OpenAI `GET /v1/models`、非串流 `POST /v1/chat/completions`、`POST /v1/tokens/count` 及對應 MCP 工具（`get_model_info`、`count_tokens`、`chat`）。

**Blocked by:** 01: 服務骨架、健康檢查與 Scalar 文件

**Status:** ready-for-agent

- [ ] `GET /v1/models` 回傳標準 OpenAI 模型清單格式並包含 `context_size` 與 `variant`
- [ ] `POST /v1/tokens/count` 正確計算輸入 Token 數與剩餘 Context 空間
- [ ] `POST /v1/chat/completions`（`stream: false`）支援多輪 `messages`、System Prompt 與生成參數，回傳標準 OpenAI 回應格式
- [ ] Context 超限回傳標準 `400 context_length_exceeded`，Guardrail 拒絕回傳明確錯誤，並以 Semaphore 控制並發推論排隊
- [ ] MCP 工具 `get_model_info`、`count_tokens`、`chat` 共用 `FMService` 並通過 FastMCP 測試
