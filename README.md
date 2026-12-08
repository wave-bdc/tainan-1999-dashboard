# 臺南市 1999 派工案件視覺化儀表板

資料來源：[臺南市政府資料開放平台](https://data.tainan.gov.tw/)「臺南1999每月派工案件」（研考會提供），依政府資料開放授權條款使用。收錄範圍：民國 114 年（2025）起，可以跟去年同月比較。

## 運作方式

```
GitHub Actions（每週一自動執行）
   → scripts/update_data.py 到台南平台找出新的月份、下載資料
   → 原始資料存在 raw/，彙整結果存在 data/
   → 有變動才 commit 推回 GitHub
   → Vercel 偵測到新 commit，自動重新部署
   → index.html 讀取 data/*.json 畫出儀表板
```

- 程式會自己搜尋平台上每一年的資料集，新年度（例如 116 年）出現時不用改程式。
- 下載優先使用 CSV。平台的 JSON 按鈕實際指向 `soa.tainan.gov.tw`，那台主機可能擋掉海外連線，所以只當備援。
- 已下載過的舊月份不會每週重抓，只有最近 3 個月和「不完整」的月份會重新下載，以便平台補資料時跟著更新。
- 某個月份下載失敗時，會沿用上次存下來的資料，儀表板不會壞掉。

## 平台原始資料的已知問題（程式已自動處理）

| 問題 | 處理方式 |
|---|---|
| **114 年 1–11 月的檔案剛好都只有 1,000 筆**（114 年 12 月和 115 年每月約 2,400–4,400 筆），是平台提供的檔案本身就不完整 | 照樣顯示，但頁面上方會出現黃色提醒，月份選單也會標示「不完整」。程式每週會重新檢查，平台補上完整資料時會自動更新 |
| 114 年 3–4 月的欄位叫「主項／子項」 | 自動對應成「案件類型／案件事項」 |
| 114 年 2 月的「案件類型」欄寫成「工務類_路面坑洞」，「案件事項」欄空白 | 自動拆成兩欄 |
| 案件事項的寫法不一致，例如「水溝蓋損毀」對「水溝蓋毀損」，或前面多了編號「05-路樹傾倒」 | 統一成 115 年的寫法 |
| 平台上同一個月份重複上架、或標題標錯月份（110–113 年出現過） | 依檔案內容的日期判斷月份，重複的只取一份 |

如果要收錄更早的年份，110 年–113 年 9 月的欄位名稱是「立案日期／結案日期／行政區／案件地點」，程式也能自動對應。不過那幾年有月份缺漏、重複或不完整的問題。

## 檔案說明

| 檔案 | 用途 |
|---|---|
| `index.html` | 儀表板頁面（7 張圖表 + 4 張 KPI 卡片 + 月份選單） |
| `data/months.json` | 所有月份清單、缺少的月份、最後更新時間 |
| `data/YYYY-MM.json` | 每月彙整資料 |
| `raw/YYYY-MM.csv` | 每月原始資料備份（欄位已統一） |
| `raw/_sources.json` | 每份平台檔案對應到哪個月份的紀錄 |
| `scripts/update_data.py` | 抓資料與彙整（只用 Python 標準函式庫） |
| `.github/workflows/update-data.yml` | 每週自動更新的排程 |

---

## 上線步驟（第一次設定）

### 事前準備

- 一個 GitHub 帳號（[github.com](https://github.com) 免費註冊）
- 一個 Vercel 帳號：到 [vercel.com](https://vercel.com) 選「Continue with GitHub」註冊，之後兩邊就會自動連起來
- 把 zip 解壓縮，得到 `tainan-1999-dashboard` 資料夾

### 步驟 1：在 GitHub 建立新的 repo

1. 登入 GitHub，點右上角「＋」→「New repository」。
2. Repository name 填 `tainan-1999-dashboard`（或任何英文名稱）。
3. 選 **Public**。公開 repo 的 Actions 不限使用時間；Private 也可以，每月有 2,000 分鐘免費額度，這個專案每週只用 1–2 分鐘。
4. 下面「Add a README file」等選項**都不要勾**，保持空的 repo。
5. 按「Create repository」。

### 步驟 2：把檔案放上 GitHub（三種方法選一種）

**方法 A：GitHub Desktop（最推薦，不用打指令）**

1. 安裝 [GitHub Desktop](https://desktop.github.com/) 並登入。
2. 在剛建立的 repo 頁面點「Set up in Desktop」，或在 GitHub Desktop 選 File →「Clone repository」選這個 repo，存到電腦上某個位置。
3. 把解壓縮後 `tainan-1999-dashboard` 資料夾**裡面**的所有東西，複製到剛 clone 下來的資料夾。
   - macOS 的 `.github` 是隱藏資料夾，在 Finder 按 `Cmd + Shift + .` 才看得到，記得一起複製。
4. 回到 GitHub Desktop，左下角 Summary 填「初始版本」，按「Commit to main」，再按上方「Publish branch」或「Push origin」。

**方法 B：直接在網頁上傳**

GitHub 網頁一次最多上傳 100 個檔案，這個專案目前約 60 個，可以一次全部上傳：

1. 在 repo 頁面點「uploading an existing file」。
2. 把資料夾**裡面**的所有東西拖進去，包含 `.github` 隱藏資料夾（macOS 在 Finder 按 `Cmd + Shift + .` 顯示隱藏檔）。
3. 按「Commit changes」。
4. 上傳後確認 repo 裡看得到 `.github/workflows/update-data.yml`。如果沒有，點「Add file」→「Create new file」，檔名輸入 `.github/workflows/update-data.yml`，把檔案內容貼進去再 commit。

**方法 C：會用 git 指令的話**

```bash
cd tainan-1999-dashboard
git init -b main
git add .
git commit -m "初始版本"
git remote add origin https://github.com/你的帳號/tainan-1999-dashboard.git
git push -u origin main
```

### 步驟 3：允許 Actions 寫入 repo

自動更新需要把新資料 commit 回 repo，所以要開寫入權限：

1. repo 頁面上方點「Settings」。
2. 左側選「Actions」→「General」。
3. 確認最上面「Actions permissions」是「Allow all actions and reusable workflows」。
4. 拉到下面「Workflow permissions」，選 **Read and write permissions**，按「Save」。

### 步驟 4：手動執行一次，確認自動更新能動

1. repo 頁面上方點「Actions」。如果出現「I understand my workflows, go ahead and enable them」，先按下去。
2. 左側點「更新 1999 派工資料」。
3. 右邊點「Run workflow」→ 分支選 main →按綠色「Run workflow」。
4. 幾秒後會出現一筆執行紀錄，點進去可以看即時 log：
   - **綠色勾勾**：成功。用方法 A 上傳的話，log 會顯示「沒有新資料」，這是正常的。用方法 B 的話，repo 會多出 `data/` 和 `raw/` 資料夾。
   - **紅色叉叉**：點進「抓取並彙整資料」或「有變動才 commit」看錯誤訊息。
     - 出現 `403` 或 `Permission denied`：回到步驟 3 檢查權限。
     - 出現「下載失敗」：台南平台暫時連不上，或擋掉了 GitHub 的伺服器。等一段時間再試一次；如果一直失敗，代表需要改用其他方式抓資料。

### 步驟 5：部署到 Vercel

1. 登入 [vercel.com](https://vercel.com)，點右上角「Add New…」→「Project」。
2. 在「Import Git Repository」找到 `tainan-1999-dashboard`，按「Import」。
   - 找不到的話，點「Adjust GitHub App Permissions」，授權 Vercel 讀取這個 repo，再回來重新整理。
3. 設定畫面：
   - **Project Name**：會變成網址的一部分，例如 `tainan-1999` → `tainan-1999.vercel.app`
   - **Framework Preset**：選 **Other**
   - **Root Directory**：保持 `./`
   - **Build and Output Settings**：全部留空，不用改
   - **Environment Variables**：不需要
4. 按「Deploy」，大約 30 秒完成，畫面會出現網址。

### 步驟 6：確認網站正常

打開 Vercel 給的網址，確認：

- 右上角月份選單有 2025–2026 年的月份，預設顯示最新月份
- 標題下方「資料最後更新」有顯示時間
- 選到 2025 年 1–11 月這類不完整的月份時，上方會出現黃色提醒

### 之後會自動發生的事

- **每週一 09:17（台灣時間）**：GitHub Actions 自動檢查新資料。可以在 Actions 分頁看到每次的紀錄。
- **有新資料時**：Actions 自動 commit → Vercel 自動重新部署（Vercel 專案的「Deployments」分頁看得到），通常 1 分鐘內網站就會更新。
- **執行失敗時**：GitHub 會寄 email 通知你。
- **注意**：公開 repo 超過 60 天沒有任何 commit，GitHub 會自動暫停排程，並寄信通知。正常情況下每個月都會有新資料 commit，不會遇到；如果平台很久沒更新而被暫停，到 Actions 分頁重新啟用即可。

### 之後想修改

- **改網頁或程式**：在 GitHub 網頁上點檔案 → 鉛筆圖示編輯 → Commit，Vercel 會自動重新部署。
- **自訂網域**：Vercel 專案 → Settings → Domains。
- **改收錄起始年份**：修改 `scripts/update_data.py` 裡 `START_YEAR_ROC` 的預設值 `"114"`。
- **改檢查頻率**：修改 workflow 裡的 `cron`。例如每天檢查：`'17 1 * * *'`。
- **全部重新下載**：在 workflow 的「抓取並彙整資料」步驟加上 `env: FULL_REFRESH: '1'`，跑完再拿掉。
- **分享特定月份**：網址後面加 `#2026-05`，打開就是 5 月。

## 在自己電腦預覽

直接雙擊 `index.html` 會讀不到資料（瀏覽器的安全限制）。請在資料夾裡執行：

```bash
python3 -m http.server 8000
```

然後打開 http://localhost:8000 。手動更新資料：`python3 scripts/update_data.py`

