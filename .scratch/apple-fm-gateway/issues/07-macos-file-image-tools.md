# 07: macOS 檔案與影像工具

**What to build:** 透過 `MacOSCLIService` 端到端交付 `POST /v1/system/spotlight`（`mdfind`/`mdls`）、`POST /v1/system/convert-doc`（`textutil`）、`POST /v1/system/resize-image`（`sips`）及對應 MCP 工具（`spotlight_search`、`convert_document`、`process_image`）。

**Blocked by:** 01: 服務骨架、健康檢查與 Scalar 文件

**Status:** ready-for-agent

- [ ] `POST /v1/system/spotlight` 與 MCP `spotlight_search` 支援 Spotlight 條件搜尋與中繼資料查詢
- [ ] `POST /v1/system/convert-doc` 與 MCP `convert_document` 支援 `docx`/`rtf`/`html`/`txt` 互轉並清理暫存檔
- [ ] `POST /v1/system/resize-image` 與 MCP `process_image` 支援圖片縮放、裁切與格式轉換並清理暫存檔
- [ ] 完整通過 Fake `SubprocessRunner` 合約測試
