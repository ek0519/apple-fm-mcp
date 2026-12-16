# 06: 文件結構解析與 PDF 提取

**What to build:** 在 `apple-cli` 新增 `document`（`RecognizeDocumentsRequest` 段落/表格/清單）與 `pdf`（`PDFKit` 文字與 Metadata 提取，支援頁碼範圍與掃描頁 OCR fallback），並交付 `POST /v1/vision/document`、`POST /v1/documents/pdf` 及對應 MCP 工具（`parse_document`、`extract_pdf`）。

**Blocked by:** 05: Swift CLI 骨架與 Vision OCR / 條碼 / 去背

**Status:** ready-for-agent

- [ ] `apple-cli document` 與 `POST /v1/vision/document` 回傳文件段落、表格與清單結構
- [ ] `apple-cli pdf` 與 `POST /v1/documents/pdf` 回傳 PDF 文字、頁數與 Metadata，並支援指定頁碼範圍與掃描頁 OCR fallback
- [ ] REST 端點支援 Multipart 上傳與暫存檔清理；MCP 工具 `parse_document`、`extract_pdf` 共用服務層並通過合約測試
