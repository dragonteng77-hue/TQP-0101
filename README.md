# TQP 資訊科技 模擬考 + AI 老師（Streamlit）

由 ITS Python 版複製改成。內建 192 題題庫（TQP 資訊科技六章，含 101 張圖片），不需要上傳 PDF 就能使用。

## 題庫

| 章 | 題數 | TNO |
|---|---|---|
| 一、資料結構 | 44 | I1010001–I1010044 |
| 二、程式語言與流程圖 | 36 | I1020001–I1020036 |
| 三、電腦系統 | 36 | I1030001–I1030036 |
| 四、資料科學 | 28 | I1040001–I1040028 |
| 五、專案管理與協作 | 16 | I1050001–I1050016 |
| 六、資訊倫理與著作權 | 32 | I1060001–I1060032 |
| **合計** | **192** | 答案 A/B/C/D 各 48 題 |

題目全部是單選題（A–D）。答案、解析、出處以考卷 PDF 原文為準（陳宗和，《資訊科技》，科友出版社，2019）。

## 功能
- 📝 **模擬考**：可選單元／題數；優先出沒考過的題；可只考上次答錯的題
- 🖼 **圖片題**：題幹附圖（流程圖、程式碼截圖、規格表、地圖等）直接顯示在題目下方；6 題的選項本身就是圖片（I1010020、I1010026、I1020004、I1060005、I1060006、I1060007），以圖片並排顯示再作答；第 7 題 I1010044 的 A 選項是公式圖 log₂N，圖與文字都保留
- 交卷批改 → AI 逐題講解（Groq）或題庫內建解析；可下載成績 CSV（成績頁也能看到圖）
- 💬 **AI 上課 / 問答**：說「上課」「出題」，回答「1B 2A 3C」，AI 依題庫批改（TF-IDF 檢索）
- 🗣 **自由聊天**（可選擇是否參考題庫）
- 🔊 **語音朗讀**（edge-tts，講解與老師回覆旁的按鈕）
- 左側可上傳「補充 PDF」（文字型），僅供 AI 老師查詢

## 本機執行
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 上傳 GitHub 並部署（Streamlit Community Cloud）
1. 把整個 `tqp-app` 資料夾（含 `.streamlit/`、`questions.json`、`images/`）推到 GitHub repo
2. https://share.streamlit.io → New app → 選 repo，Main file 填 `app.py`
3. App settings → Secrets 貼上 `GROQ_API_KEY = "gsk_..."`（或在 App 左側欄直接輸入）

## 檔案
| 檔案 | 說明 |
|---|---|
| `app.py` | 介面與流程（含圖片顯示） |
| `its_core.py` | 批改、抽題、檢索、Groq、語音、預設 Prompt（檔名沿用 ITS 版，內容已改成 TQP） |
| `questions.json` | 題庫 192 題（可直接編輯；`images` 為題幹圖，`option_images` 為圖選項） |
| `images/` | 題目圖片 101 張（題幹圖 77 張＋圖選項 24 張），隨 App 一起部署 |
| `tools/build_tqp_bank.py` | 題庫來源腳本（修改後執行會重新產生 questions.json 與 images/） |
| `requirements.txt` | App 執行所需套件 |

## 題庫怎麼來的
`tools/build_tqp_bank.py` 用 pdfplumber 抓 6 份考卷 PDF 的文字層，以「正確解答為：X TNO：I…」切題；用 PyMuPDF 取每題「題號行 → 正確解答行」之間的內嵌圖（按頁、y 座標排序，跳過寬高都 < 40px 的小圖示，題目解析裡的圖不取）。重跑前先把 6 份 PDF 放在 `~/workspace/user/files/1-.pdf … 6-.pdf`，並安裝 `pip install PyMuPDF pdfplumber`。

## 答案依據與注意事項
- 答案以 PDF 的「正確解答」為準；解析以 PDF 的「題目解析」為準（含出處頁數）。
- 附圖題共 72 題提到「附圖」，全部都有對應圖片；另有 8 題沒寫「附圖」但也有圖。
- I1050004 題幹裡里程碑的菱形符號是 15×15 的小圖，文字層本身就是空白，不影響作答；I1060005 解析裡的創用 CC 圖示在 PDF 文字層也是空白，解析仍可讀。
- 詳細驗收見 `../VERIFY.md`。
