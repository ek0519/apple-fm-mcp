# 09: 本機實機整合測試與 Scalar `/docs` 實測驗收

**What to build:** 建立零 Mock 的 `@pytest.mark.macos` 實機整合測試驗證真實 `apple-fm-sdk`、編譯版 `apple-cli` 與 macOS 指令，並啟動服務透過瀏覽器操作 `/docs` 完成 `docs/e2e-api-test-report.md` 全數 20 項實測紀錄。

**Blocked by:** 03: Chat Completions SSE 串流、結構化輸出與 Tool Calling, 04: 本地語音合成 TTS, 06: 文件結構解析與 PDF 提取, 07: macOS 檔案與影像工具, 08: macOS 桌面自動化 MCP 工具與權限降級

**Status:** ready-for-agent

- [ ] `@pytest.mark.macos` 實機整合測試可獨立執行並驗證真實 `apple-fm-sdk`、`apple-cli` 與 macOS 內建指令
- [ ] 本機成功啟動 FastAPI 服務並編譯 `apple-cli`
- [ ] 透過瀏覽器操作 `/docs`（Scalar UI）完成 `docs/e2e-api-test-report.md` 全數 T01–T20 實測並更新報告狀態與結果
