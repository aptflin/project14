# 第13週 F7＋F8＋F9 整合成果 v1.3

本目錄收錄課程限制、偏好評分、搜尋演算法與移動時間的整合成果。程式來源提交為`74fbf09`，本次文件提交與該程式提交在同一分支`feature/week13-integration-v1.3`。

## 下載與報告

- [完整繳交包，含Group／Personal、獨立系統與原始證據](deliverables/第13週_108599007_朱韻如_繳交包_v1.3.zip)
- [僅下載F1–F9系統v1.3快照](deliverables/系統_v1.3_F7F8F9.zip)
- [第13週_整合測試報告_v1.3.docx](deliverables/第13週_整合測試報告_v1.3.docx)
- [第13週_效能比較報告_v1.docx](deliverables/第13週_效能比較報告_v1.docx)
- [第13週_個人Iteration反思_108599007_朱韻如.docx](deliverables/第13週_個人Iteration反思_108599007_朱韻如.docx)
- [第13週_負責模組改進紀錄_108599007_朱韻如.docx](deliverables/第13週_負責模組改進紀錄_108599007_朱韻如.docx)
- [檔案SHA-256校驗](deliverables/交付校驗.json)

四份Word採用本次上傳時的現行檔案。整合報告保留使用者修改的團隊頁首，沒有覆寫回原本的個人姓名。下載的完整繳交包已同步更新該報告及校驗值；其他原始本機文件與舊ZIP保留。

## 驗證結果

- 獨立F1–F9發行快照：349／349通過，0失敗、0錯誤、0略過。
- 原來源專案相容性：407／407通過；原基準342／342通過。範圍分開記錄。
- 真實TDD：19 Red → 19 Green → 176相關Refactor；擴充整合驗收24通過。
- 正式效能：8／12／16門，兩種模式各暖身1輪、正式6輪；72筆演算法紀錄全完成。
- 嚴格移動可行解13／73／231；完整集合與獨立答案一致，F7與F8完整排名吻合。
- 16門嚴格移動中位數：窮舉78.976毫秒、回溯22.263毫秒，約快3.55倍，限本次單機固定資料。

## 證據與週次紀錄

- [快照回歸HTML](證據/發行快照回歸/report.html)、[JSON](證據/發行快照回歸/results.json)
- [來源相容性結果](證據/主專案回歸/results.json)
- [72筆效能原始CSV](證據/效能實驗/v13-trials.csv)、[摘要HTML](證據/效能實驗/v13-report.html)、[完整JSON](證據/效能實驗/v13-results.json)
- [實際TDD紀錄](../v13-tdd/README.md)
- [F9 AI輔助Code Review](證據/F9_CodeReview.md)、[144組獨立路徑核對](證據/F9_Review驗證.json)
- [功能完成表](第13週_功能完成表.md)
- [需求、設計變更及缺陷紀錄](第13週_需求設計與缺陷紀錄.md)
- [團隊Iteration Review初稿](第13週_團隊IterationReview.md)
- [文件整理時的Git紀錄](證據/Git紀錄.txt)

## 重跑

在儲存庫根目錄執行：

```powershell
python -m pip install -r requirements.txt
python v13_system.py --demo
python -B -X utf8 run_tests.py
python v13_system.py --benchmark --repetitions 6 --time-limit 60
python docs/week13/證據/重現工具/review_f9.py --system-dir .
```

根目錄保留原專案既有後續功能，因此完整回歸為407項；如要重現第13週F1–F9的349項範圍，請解壓縮獨立系統ZIP後在其根目錄重跑。搜尋規則與嚴格地點政策見[整合說明](../v13.md)。

## 來源與狀態

整合重用團隊既有分支4d95ac4（black94idd），保留原作者歷史。前週F9 Review修補屬於本次納入，沒有改稱本週從零獨立開發。程式、測試執行及文件由朱韻如與AI協作完成；其他組員人工簽核仍待進行。

原報告及測試摘要中「尚未推送」「未驗證遠端CI」描述文件產生當時的狀態，保留為歷史紀錄；目前發佈請查看本分支提交及GitHub Actions，不能用原始紀錄推斷當前CI結果。此資料夾的文件及證據整理未改動正式演算法，也沒有重寫本機個人選課資料。
