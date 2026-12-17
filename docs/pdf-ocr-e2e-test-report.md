# Apple FM Local Gateway — 14 頁中文 PDF（Digital vs. Vision OCR）實機效能驗測報告

> **狀態**：`Pass（14 頁真實繁體中文 PDF 於 digital、auto、ocr 三種模式下皆全數通過）`

## 1. 測試環境與樣本資訊

| 項目 | 內容 |
| :--- | :--- |
| 測試日期 | 2026-12-17 |
| 硬體與 CPU | Apple Silicon Mac（Apple M2） |
| 作業系統 | macOS 27.3（Build `26C62`） |
| Xcode / SDK | Xcode 27.3（Build `27C47`）/ `apple-cli` Release Binary |
| 測試端點 | `POST /v1/documents/extract`（透過 `create_app()` + `httpx.ASGITransport` 呼叫真實 `apple-cli`） |
| 測試原檔 | [`tests/fixtures/20260524-gift.pdf`](../tests/fixtures/20260524-gift.pdf) |
| 檔案大小 / 頁數 | **867.1 KB / 14 頁**（繁體中文含英文專有名詞文件） |

---

## 2. 實測耗時與吞吐效能對照

針對同一份 14 頁 PDF，分別以 `mode=digital`、`mode=auto`（預設門檻 `min_digital_chars=20`）與 `mode=ocr` 進行端到端擷取測試：

| 模式 (`mode`) | HTTP 狀態 | 偵測類型 (`detected_type`) | 實際擷取方式 (`extraction_method`) | 頁數 | 總處理時間 | **平均每頁時間** | 擷取總字元數 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`digital`** | `200 OK` | `mixed` | `digital`（14 頁皆直接讀取 PDF 文字層） | 14 頁 | **0.229 秒** | **0.016 秒／頁**（~16 ms） | 9,596 字元 |
| **`auto`** | `200 OK` | `mixed` | `mixed`（第 1–13 頁 `digital`、第 14 頁 `ocr`） | 14 頁 | **0.552 秒** | **0.039 秒／頁**（~39 ms） | 9,594 字元 |
| **`ocr`** | `200 OK` | `mixed` | `ocr`（14 頁全數轉圖執行 Apple Vision OCR） | 14 頁 | **6.014 秒** | **0.430 秒／頁**（~430 ms） | 9,057 字元 |

---

## 3. 實測觀察與分析

1. **Digital vs. Vision OCR 速度差異**：
   - `digital` 模式直接透過 Apple PDFKit 讀取內嵌文字層，14 頁僅需 **0.229 秒**（平均 **0.016 秒／頁**），幾乎無延遲。
   - `ocr` 模式逐頁渲染高解析度影像（2x scale）並呼叫 `VNRecognizeTextRequest`（`.accurate` + 語言校正 `zh-Hant,zh-Hans,en-US`），14 頁共 **6.014 秒**（平均 **0.430 秒／頁**，約為每分鐘 140 頁的處理速度）。
2. **`auto` 模式自動分類與第 14 頁邊界行為**：
   - 本份文件第 1–13 頁皆含有大量數位文字（例如第 1 頁為 728 字元），僅 **第 14 頁**只有一行結語「`所以我們其實不再玄虛。`」（扣除空白與標點僅 11 字元 `< min_digital_chars=20`）。
   - 因此 `auto` 模式將第 1–13 頁判定為 `digital`、第 14 頁判定為 `scanned` 並自動執行 OCR，文件層級回報 `detected_type="mixed"`、`extraction_method="mixed"`，整體耗時僅 **0.552 秒**（約等同 `digital` 時間加上單頁 OCR 的 ~0.32 秒）。
   - 有趣的是，第 14 頁在 `digital` 模式下因 PDF 排版斷行而讀出 `'所以我們其\n實\n不再玄虛。'`，而 Vision OCR 則輸出完整連貫的 `'所以我們其實不再玄虛。'`。
3. **逾時設定參考**：
   - 依平均 **0.430 秒／頁**推算，預設 `APPLE_CLI_TIMEOUT=120` 秒在 Apple M2 上單次約可支撐 **250 頁以上**純掃描 PDF 的全量 OCR 處理；若需處理更大型文件，可透過環境變數 `APPLE_CLI_TIMEOUT` 調高逾時上限。

---

## 4. 可重現測試指令

測試原檔已納入倉庫 [`tests/fixtures/20260524-gift.pdf`](../tests/fixtures/20260524-gift.pdf)，並整合進自動化實機測試 `tests/test_macos_e2e.py::test_macos_real_documents_extract_multipage_fixture_digital_and_ocr`：

```bash
uv run --no-sync pytest tests/test_macos_e2e.py -k multipage_fixture -v
```
