# 協作簡報規格

VS Code 編輯本機資料夾，伺服器保存多人共用的最新內容。預覽讀取伺服器目前的狀態，發布則建立獨立、不可變更的版本。

## 專案格式

- 新簡報從[預設範本](../src/vscode_revealjs_server/runtimes/template/)建立，並將 Reveal.js 複製到專案的 `runtime/`。
- 根目錄的 `index.html` 是入口。`<section data-markdown="…">` 決定章節順序，`Reveal.initialize` 設定轉場、控制項與外掛。
- 章節放在根目錄下一層，以 `slide.md` 編寫內容，用 `theme.css` 控制樣式。章節內的相對素材路徑以 Markdown 檔案所在目錄為準，預覽和發布都會改寫連結。
- `runtime/` 保留套件原有的目錄結構。伺服器須驗證成員權限與檔案路徑，拒絕絕對路徑、`..`、超出專案範圍或覆寫保留資料的操作。

## 編輯與發布

- 多人編輯的文字透過 Yjs 合併。復原與重做只追蹤本機編輯器的操作，避免一併撤銷其他人的修改。
- Git、外部編輯器和 AI 工具可直接操作本機檔案。獨立的 Git worktree 建議保持離線，合併回協作資料夾後再同步。
- 素材以版本號檢查寫入衝突。檔案移動、改名與刪除由伺服器依序處理。離線變更與衝突的保存方式見[工作區架構](workspace-architecture.md)。
- 發布內容包含當下的文字、素材和 Reveal.js。再次發布會更新公開簡報網址指向的版本，舊版本網址仍可使用。

[帳號與邀請](account-invite.md) · [MVP 範圍限制](non-goals.md)
