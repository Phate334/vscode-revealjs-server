# 協作簡報規格

VS Code 編輯本機資料夾，伺服器保存多人共用的最新內容。預覽讀取伺服器目前的狀態，發布則建立獨立、不可變更的版本。

## 專案格式

- 新簡報從[預設範本](../src/vscode_revealjs_server/runtimes/template/)建立，並將 Reveal.js 複製到專案的 `runtime/`。
- 根目錄的 `index.html` 是入口。`<section data-markdown="…">` 決定章節順序，`Reveal.initialize` 設定轉場、控制項與外掛。
- 章節放在根目錄下一層，以 `slide.md` 編寫內容，用 `theme.css` 控制樣式。章節內的相對素材路徑以 Markdown 檔案所在目錄為準，預覽和發布都會改寫連結。
- `runtime/` 保留套件原有的目錄結構。伺服器須驗證成員權限與檔案路徑，拒絕絕對路徑、`..`、超出專案範圍或覆寫保留資料的操作。

## 大綱與匯入

在檔案總管展開 **Presentation**，依照 `index.html` 的外部 Markdown 章節順序瀏覽，點選章節或頁面跳到原始碼。大綱以獨立一行的 `---` 與 `--` 辨識分頁，並顯示正在該章節編輯的成員。未引用的 `slide.md` 會標示為 **Unlisted**。

**Add Chapter** 在最後一個外部 Markdown 章節後加入新章節。拖曳章節只移動對應的空白 `section` 元素，保留原檔名及素材路徑。自訂 HTML、動態產生的章節與特殊分隔規則需自行維護。**Insert Image** 將圖片複製到章節目錄並插入相對連結，不覆寫同名檔。

**Import Presentation** 讀取含 `index.html` 的本機資料夾。確認要分享的檔案後，外掛會建立新簡報和獨立工作區。沒有匯入 `runtime/` 時會補入內建的 Reveal.js，原始目錄保持不變。

## 編輯與發布

- 多人編輯的文字透過 Yjs 合併。復原與重做只追蹤本機編輯器的操作，避免一併撤銷其他人的修改。
- Git、外部編輯器和 AI 工具可直接操作本機檔案。獨立的 Git worktree 建議保持離線，合併回協作資料夾後再同步。
- 素材以版本號檢查寫入衝突。檔案移動、改名與刪除由伺服器依序處理。離線變更與衝突的保存方式見[工作區架構](workspace-architecture.md)。

## 公開範圍

發布從 `index.html` 開始，沿著 HTML 的章節、樣式、腳本與媒體引用、Markdown 行內連結及 CSS 的 `url()`、`@import` 收集檔案。未引用的章節與圖片仍可共編。請把私人資料放在工作區外或 `.private/`，不要放在會公開的原始碼或註解裡。

缺少引用的本機檔案、引用 `AGENTS.md`，或偵測到 `Note:`、`Notes:`、`aside.notes`、`data-notes` 或自訂 `data-separator-notes` 時，發布會停止。預覽仍可使用。外部網址不會下載或驗證，JavaScript 動態載入的檔案與自訂備註語法需自行確認。

發布成功才會切換公開網址。舊版網址繼續提供當時的內容，包含升級前已公開的檔案。

[帳號與邀請](account-invite.md) · [MVP 範圍限制](non-goals.md)
