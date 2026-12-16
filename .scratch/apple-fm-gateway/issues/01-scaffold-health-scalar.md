# 01: 服務骨架、健康檢查與 Scalar 文件

**What to build:** 可啟動的 Python 專案與 ASGI 服務，掛載 Scalar 互動式 `/docs`、`/health` 環境檢查（macOS 版本、`apple-fm-sdk` 與 `apple-cli` 狀態）及 `/mcp` 掛載點，並建立底層 Native Backend 注入 Seam 與 FastAPI/FastMCP 測試基礎設施。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] 專案可透過標準 Python 工具管理依賴並啟動 FastAPI 服務
- [ ] `GET /docs` 正常提供 Scalar 互動式 OpenAPI 文件介面
- [ ] `GET /health` 回報 macOS 版本、`apple-fm-sdk` 可用性與 `apple-cli` 執行檔狀態
- [ ] `/mcp` 掛載 FastMCP Server 且可透過 in-memory Client 連線驗證
- [ ] 建立可替換的 Native Backend（`FMBackend`、`SubprocessRunner`）注入介面與自動化測試基礎設施，測試全數通過
