# 05: Swift CLI 骨架與 Vision OCR / 條碼 / 去背

**What to build:** 建立 SwiftPM 單一執行檔 `apple-cli` 統一 JSON 信封介面與 `SwiftCLIService`，端到端交付 `POST /v1/vision/ocr`、`POST /v1/vision/barcode`、`POST /v1/vision/remove-bg`（含 Multipart 上傳與暫存檔清理）及對應 MCP 工具（含本機路徑白名單控管）。

**Blocked by:** 01: 服務骨架、健康檢查與 Scalar 文件

**Status:** ready-for-agent

- [ ] Swift Package 可編譯出單一 `apple-cli` 執行檔，子命令統一輸出 `{"ok": true, "data": ...}` 或 `{"ok": false, "error": {"code": ..., "message": ...}}`
- [ ] `POST /v1/vision/ocr` 支援繁中/簡中/英文辨識，回傳全文、逐行文字、Bounding Box 與信心分數
- [ ] `POST /v1/vision/barcode` 回傳條碼/QR Code 內容、格式與座標
- [ ] `POST /v1/vision/remove-bg` 回傳透明背景 PNG（`image/png`）
- [ ] Multipart 暫存檔於請求後自動清理；MCP 工具 `ocr_image`、`detect_barcodes`、`remove_background` 強制驗證本機路徑白名單並通過合約測試
