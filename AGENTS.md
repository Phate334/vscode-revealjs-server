# 開發原則

- 使用台灣工程師慣用的正體中文，回答簡潔。
- 只做使用者指定或目前 GitHub Milestone 的範圍，遵守 `docs/non-goals.md`，除非使用者另有指示。
- 先追查資料流與所有呼叫端，再以最小變更修正根因。優先沿用現有程式碼、標準函式庫和相依套件，移除被取代的實作。保留安全檢查、資料完整性與邊界條件處理。
- 後端放在 `src/vscode_revealjs_server/`。Python 工具與相依套件用 `uv` 管理。
- 刻意保留的 PoC 限制用 `ponytail:` 註解說明適用上限與改善方式。

# 驗證

除非使用者明確要求，否則不新增或維護單元測試。後端整合驗證只用 Docker Compose 對外開放的端點。外掛用真正的 VS Code Extension Development Host，協作驗收需兩個獨立實例。

## 本機 Podman 環境

`~/.local/share/reveal-lab/` 是本機預先建好的工具，不隨 Git 提供。先確認 Podman Machine 已啟動，且沒有其他人正在使用同一套環境。VS Code 停用沙箱，僅載入可信任的程式碼。

```bash
lab="$HOME/.local/share/reveal-lab/lab"
"$lab" build  # 首次使用或後端變更後執行
"$lab" up
curl -fsS http://127.0.0.1:18080/health
"$lab" dev
```

只用容器內的 Playwright CLI 操作桌面版 VS Code。啟動時已透過 CDP 連線。用 `"$lab" pw snapshot` 取得元素，連續操作用 `run-code` 批次執行，等待目標元素出現。

```bash
"$lab" pw run-code 'async page => {
  await page.keyboard.press("F1")
  await page.keyboard.insertText("Presentation: Register")
  await page.getByRole("option", {name: /Presentation: Register/}).first().click()
  await page.getByText(/Username ·/).first().waitFor()
}'
"$lab" shot  # 截圖存到 ~/.local/share/reveal-lab/screen.png
```

- 後端整合驗證在全新、尚未註冊帳號的環境執行 `"$lab" smoke`。腳本會建立測試帳號及簡報，需與手動註冊分開執行。
- 外掛啟動時會複製原始碼並編譯。修改後執行 `"$lab" close && "$lab" dev`。驗證安裝包時改用 `"$lab" close && "$lab" vsix`。兩者都會清除用戶端狀態並保留後端。
- 雙人驗收使用 `"$lab" peer dev` 開第二個獨立容器。以不同帳號開啟同一份簡報，用 `"$lab" peer pw snapshot` 或 `"$lab" peer shot` 確認另一端收到變更。Podman Machine 建議配置 4 GiB 記憶體。
- 驗證完執行 `"$lab" reset`，移除測試容器、帳號、簡報與當次截圖。保留映像檔，不掛載專案的 `.data`。

# Git 與發布

- 不變更 Git 作者身分。提交前檢查暫存區，排除機密、本機檔案與開發紀錄。計畫、待辦及進度放 GitHub Issues、Milestones 或 Git 忽略的筆記。產品文件只描述產品行為。
- 以 `pyproject.toml` 的 `[project].version` 為準。用 `uv version <版本> --no-sync` 更新版本與鎖定檔。Compose 映像檔標籤與 VSIX 檔名保留完整版本，外掛 manifest 只用數字 `X.Y.Z`。
- 僅在獲授權發布時，先提交版本變更並推送到 `main`，再於該提交建立並推送 `v<完整版本>` 標籤，觸發發布流程。功能分支升版不代表授權發布。
- RC 使用 `X.Y.ZrcN`，以 `vsce --pre-release` 打包，GitHub Release 標為預發行版，不移動映像檔的 `latest` 標籤。
