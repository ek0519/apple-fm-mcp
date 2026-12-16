# Apple FM Local Gateway — 本地 LLM（`apple-fm-sdk`）實機驗測報告

> **狀態**：`Pass（全部 REST LLM 端點與 MCP LLM 工具於真實 Apple Silicon 本地模型實測通過）`

## 1. 測試環境

| 項目 | 內容 |
| :--- | :--- |
| 測試日期 | 2026-12-17 |
| 裝置與 OS | Apple Silicon Mac mini / macOS 27.2（Build `26B123`，`arm64`，內建磁碟開機） |
| Xcode / SDK | Xcode 27.3（Build `27C47`）/ `apple-fm-sdk==0.2.3` |
| 模型可用性 | `SystemLanguageModel().is_available()` → `(True, None)` |
| 模型規格 | `id: "apple-on-device"`, `variant: "system"`, `context_size: 8192` |
| 自動化測試 | `uv run pytest -v` → **62 passed**（含 `tests/test_macos_e2e.py::test_macos_real_fm_models_tokens_and_chat`） |

---

## 2. REST API（OpenAI 相容端點）實際測試內容與回應

### L01. `GET /health`（SDK 與系統就緒確認）
- **實際回應（`200 OK`）**：
```json
{
  "status": "ok",
  "macos": { "system": "Darwin", "version": "27.2" },
  "apple_fm_sdk": { "available": true, "sdk_installed": true, "reason": null },
  "apple_cli": {
    "available": true,
    "executable": true,
    "path": "/Users/ekman/Sites/apple-fm-mcp/swift/apple-cli/.build/release/apple-cli"
  }
}
```

### L02. `GET /v1/models`（模型清單）
- **實際回應（`200 OK`）**：
```json
{
  "object": "list",
  "data": [
    {
      "id": "apple-on-device",
      "object": "model",
      "created": 0,
      "owned_by": "apple",
      "variant": "system",
      "context_size": 8192
    }
  ]
}
```

### L03. `POST /v1/tokens/count`（中英混合 Token 計算）
- **請求內容**：
```json
{ "text": "Apple Foundation Models 繁體中文測試 2026" }
```
- **實際回應（`200 OK`）**：
```json
{
  "token_count": 14,
  "context_size": 8192,
  "remaining_tokens": 8178
}
```

### L04. `POST /v1/chat/completions`（單輪對話）
- **請求內容**：
```json
{
  "messages": [{ "role": "user", "content": "Reply with the single word: pong" }],
  "max_tokens": 32
}
```
- **實際回應（`200 OK`）**：
```json
{
  "id": "chatcmpl-2d93383fd8b243848bd813a9",
  "object": "chat.completion",
  "created": 1797443896,
  "model": "apple-on-device",
  "choices": [
    {
      "index": 0,
      "message": { "role": "assistant", "content": "pong" },
      "finish_reason": "stop"
    }
  ],
  "usage": { "prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10 }
}
```

### L05. `POST /v1/chat/completions`（多輪對話 + System Prompt）
- **請求內容**：
```json
{
  "messages": [
    { "role": "system", "content": "You are a concise assistant. Answer in one short sentence." },
    { "role": "user", "content": "Remember the code word: ORBIT." },
    { "role": "assistant", "content": "Got it, ORBIT." },
    { "role": "user", "content": "What is the code word?" }
  ],
  "max_tokens": 32
}
```
- **實際回應（`200 OK`）**：
```json
{
  "id": "chatcmpl-bd5ddcfcdeba4a3e9456776e",
  "object": "chat.completion",
  "created": 1797443896,
  "model": "apple-on-device",
  "choices": [
    {
      "index": 0,
      "message": { "role": "assistant", "content": "The code word is ORBIT." },
      "finish_reason": "stop"
    }
  ],
  "usage": { "prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50 }
}
```

### L06. `POST /v1/chat/completions`（SSE 串流 `stream: true`）
- **請求內容**：
```json
{
  "messages": [{ "role": "user", "content": "Count from 1 to 3" }],
  "stream": true,
  "max_tokens": 48
}
```
- **實際結果（`200 OK`，`text/event-stream`）**：
  - 逐段拼接 `choices[0].delta.content`：`1, 2, 3`
  - 結尾正確送出 `data: [DONE]`

### L07. `POST /v1/chat/completions`（結構化輸出 `response_format` JSON Schema）
- **請求內容**：
```json
{
  "messages": [{ "role": "user", "content": "Return city Taipei and population 2500000." }],
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "CityInfo",
      "schema": {
        "type": "object",
        "properties": {
          "city": { "type": "string" },
          "population": { "type": "integer" }
        },
        "required": ["city", "population"]
      }
    }
  },
  "max_tokens": 64
}
```
- **實際回應（`200 OK`）**：
```json
{
  "id": "chatcmpl-4cbee94ca2e64a3f9765cd8e",
  "object": "chat.completion",
  "created": 1797443897,
  "model": "apple-on-device",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "{\"city\": \"Taipei\", \"population\": 2500000}"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": { "prompt_tokens": 61, "completion_tokens": 20, "total_tokens": 81 }
}
```

### L08. `POST /v1/chat/completions`（Tool Calling `tools`）
- **請求內容**：
```json
{
  "messages": [{ "role": "user", "content": "What is the weather in Taipei right now? Use the get_weather tool." }],
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "get_weather",
        "description": "Get current weather for a city",
        "parameters": {
          "type": "object",
          "properties": {
            "city": { "type": "string", "description": "City name" }
          },
          "required": ["city"]
        }
      }
    }
  ],
  "max_tokens": 64
}
```
- **實際回應（`200 OK`）**：
```json
{
  "id": "chatcmpl-e583f325a6a14de0b53c78eb",
  "object": "chat.completion",
  "created": 1797443899,
  "model": "apple-on-device",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "tool_calls": [
          {
            "id": "call_0102f7da7f21498e",
            "type": "function",
            "function": {
              "name": "get_weather",
              "arguments": "{\"city\": \"Taipei\"}"
            }
          }
        ]
      },
      "finish_reason": "tool_calls"
    }
  ],
  "usage": { "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0 }
}
```

### L09. `POST /v1/chat/completions`（Context 超限檢查）
- **請求內容**：`"apple " * 10000`（超過 `8192` context window）
- **實際回應（`400 Bad Request`）**：
```json
{
  "error": {
    "message": "Prompt (10002 tokens) exceeds context window (8192 tokens).",
    "type": "invalid_request_error",
    "param": "messages",
    "code": "context_length_exceeded"
  }
}
```

---

## 3. MCP Server（`http://127.0.0.1:8000/mcp/`）LLM 工具實際測試內容與回應

### M-L01. `get_model_info`
- **呼叫參數**：`{}`
- **實際回應**：
```json
{
  "id": "apple-on-device",
  "object": "model",
  "created": 0,
  "owned_by": "apple",
  "variant": "system",
  "context_size": 8192
}
```

### M-L02. `count_tokens`
- **呼叫參數**：`{ "text": "Apple Foundation Models MCP test" }`
- **實際回應**：
```json
{
  "token_count": 6,
  "context_size": 8192,
  "remaining_tokens": 8186
}
```

### M-L03. `chat`
- **呼叫參數**：
```json
{
  "messages": [{ "role": "user", "content": "Reply with the single word: pong" }],
  "max_tokens": 32
}
```
- **實際回應**：
```json
{
  "id": "chatcmpl-5f41f2ab84474fc685ced2a9",
  "object": "chat.completion",
  "created": 1797443901,
  "model": "apple-on-device",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "pong",
        "tool_calls": null,
        "tool_call_id": null,
        "name": null
      },
      "finish_reason": "stop"
    }
  ],
  "usage": { "prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10 }
}
```
