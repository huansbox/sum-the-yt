# sum-the-yt

把 YouTube 影片濃縮成**繁體中文（台灣用語）**摘要的 Python pipeline。
字幕優先、Whisper 備援、用本機 `claude` CLI 摘要（**不需 API key**）。

## 流程

1. **抓字幕**。用 `yt-dlp` 取得字幕。影片有宣告語言時，先找同語言的人工字幕，再找同語言的原始自動字幕（`*-orig`）與其他同語言字幕。多語配音影片可能有多條 `*-orig`，例如英文影片的 `ar-orig` 是阿拉伯語配音的字幕。
2. **Whisper 備援**：若完全沒有可用字幕，下載音訊並用 `faster-whisper`（CPU / int8）轉錄（可用 `--no-whisper` 關閉）。
3. **摘要**：把逐字稿丟給 `claude -p` 輸出繁中摘要；逐字稿過長時自動 **map-reduce**（分段摘要再彙整）。

## 產出

產物依**上傳日期**分層，再以標題 slug 命名：

```
videos/<yyyy-mm-dd>/<slug-of-title>/
├── subtitle.srt     # 帶時間軸的字幕（原始語言；Whisper 路徑則為轉錄結果）
├── transcript.txt   # 純逐字稿
├── metadata.json    # 供程式讀取的影片 metadata
└── summary.md       # 繁體中文摘要 + metadata（頻道/時長/上傳日期/ID）
```

> 取不到上傳日期時會落在 `videos/unknown-date/`。

## 需求

- [uv](https://docs.astral.sh/uv/)
- `claude` CLI（已登入 Claude Code）
- `ffmpeg`（僅 Whisper 備援路徑需要）

## 快速開始

```bash
uv sync                       # 建環境
cp .env.example .env          # 設定（會員影片建議填 SUMYT_COOKIES_FROM_BROWSER=firefox）

# 單部
uv run sum-yt "https://www.youtube.com/watch?v=VIDEO_ID"

# 多部（一次給多個 URL）
uv run sum-yt URL1 URL2 URL3

# 從檔案讀清單（每行一個 URL，# 開頭為註解）
uv run sum-yt -f urls.txt

# 強制重跑（預設會跳過已存在的 summary.md）
uv run sum-yt URL --force

# 只下載逐字稿與 metadata，不呼叫 claude、不產生 summary.md
uv run sum-yt URL --transcript-only

# 只查影片 ID 和宣告語言，不寫入影片資料、不下載字幕、不呼叫模型
uv run sum-yt --probe-language URL
```

## 字幕語言與舊快取

`metadata.json` 的 `language` 是影片宣告語言（例如 `en-US`），`subtitleLanguage` 是實際下載的字幕軌（例如 `en-orig`）。未知欄位省略。Whisper 轉錄與沒有字幕軌紀錄的舊快取，不會依目前的選軌結果補填 `subtitleLanguage`。

一般摘要和 `--transcript-only` 都會在沿用快取或寫入新內容前檢查語言。選軌優先比對主要語言代碼，再接受 `zh` 與 `yue`、`iw` 與 `he`、`nb` 與 `no` 這些相容組合。程式也會檢查至少有 80 個字母的逐字稿。如果不相容的單一書寫系統占 80% 以上，就視為錯語。為避免誤擋夾帶大量英文術語的教學影片，拉丁字母的門檻提高到 95%。單憑文字無法區分使用相同書寫系統的語言。

日文常混用漢字、平假名與片假名。檢查英文影片時，這三種文字會合併計算。影片宣告語言本身使用漢字時，漢字不會計入不相容的假名。影片或字幕軌明示 `-Latn` 時，允許使用羅馬字。

字幕軌或文字明顯不符時，程式會保留原檔、在 stderr 輸出 `TRANSCRIPT_LANGUAGE_MISMATCH`，並以狀態碼 1 結束。可用 `--force` 重新取得字幕，新內容同樣要通過檢查。

若新逐字稿與舊稿不同或無法核對，程式會保留舊 `summary.md`，並在 `metadata.json` 標記 `summaryStale: true`。只更新逐字稿或摘要失敗時，標記會保留。下次一般執行會驗證快取，再用新稿重做摘要，成功後才清除標記。若逐字稿相同，原本有效的摘要仍然可用。

`--probe-language` 一次接受一個 URL，可搭配 `--cookies-from-browser`。查詢成功時 stdout 只有一行，例如 `TRANSCRIPT_LANGUAGE_JSON={"id":"og8Y2wjBgyE","language":"en-US"}`。取得有效 ID 但無法確認宣告語言時，`language` 為 `null`。查詢失敗或 ID 無效時，程式以狀態碼 1 結束，不輸出成功資料。

## 設定（`.env` 或環境變數，CLI 旗標優先）

| 變數 | CLI 旗標 | 說明 | 預設 |
| --- | --- | --- | --- |
| `SUMYT_COOKIES_FROM_BROWSER` | `--cookies-from-browser` | 只有偵測到會員影片時才讀瀏覽器 cookies（`chrome`/`safari`/`firefox`/`brave`，支援 `chrome:Profile`） | 無 |
| `SUMYT_CLAUDE_MODEL` | `--claude-model` | 覆寫 claude CLI 模型 | CLI 預設 |
| `SUMYT_WHISPER_MODEL` | `--whisper-model` | 備援轉錄模型大小 | `small` |
| `SUMYT_VIDEOS_DIR` | `--videos-dir` | 產物根目錄 | `videos` |
| `SUMYT_MAX_CHARS` | `--max-chars` | 逐字稿超過此字數啟用 map-reduce | `120000` |
| `SUMYT_NO_WHISPER` | `--no-whisper` | 停用 Whisper 備援 | 關 |
| — | `-f, --urls-file` | 批次 URL 清單檔 | — |
| — | `--transcript-only` | 只寫字幕、逐字稿與 metadata，不執行摘要 | 關 |
| — | `--probe-language` | 只查一部影片的 ID 與宣告語言 | 關 |
| — | `--force` | 覆寫已存在產物 | 關 |

## 已知行為

- YouTube 對**翻譯字幕軌**限流很兇（常 429）；本工具改抓**原始語言軌**並讓 `claude` 翻成繁中，既穩定又更準確。
- 一般與不公開影片會匿名處理；只有 YouTube 標示為會員限定時，才會讀取 `--cookies-from-browser` 指定的瀏覽器 cookies。這個設定不會作為 HTTP 429、PO Token 或其他錯誤的通用重試手段。
- 完全無字幕的影片才會走 Whisper（較慢、首次需下載模型）；用 `--no-whisper` 可讓這類影片直接失敗。

## License

[MIT](LICENSE)
