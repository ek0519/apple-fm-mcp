# 08: macOS 桌面自動化 MCP 工具與權限降級

**What to build:** 交付 MCP 工具 `take_screenshot`、`run_shortcut`、`clipboard_read`、`clipboard_write`，並實作系統權限（TCC）不足時的明確授權指引降級錯誤。

**Blocked by:** 01: 服務骨架、健康檢查與 Scalar 文件

**Status:** ready-for-agent

- [ ] MCP 工具 `take_screenshot`、`run_shortcut`、`clipboard_read`、`clipboard_write` 透過 `MacOSCLIService` 實作並可由 FastMCP Client 呼叫
- [ ] 當 `screencapture` 或 `shortcuts` 因 macOS 隱私權限不足失敗時，回傳包含明確授權步驟的結構化錯誤，且不影響其他工具或服務運作
- [ ] 通過 Fake `SubprocessRunner` 合約測試
