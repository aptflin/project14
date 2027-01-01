# 第14週 F10 系統v1.4.0

四種動態事件重新規劃：課程額滿、教師改時、教室停用、必要活動。教室停用可重新配置合法空教室，並以最少退課優先保留原課表。
本次發布含程式、測試、TDD文字與自動化證據；Word文件及含Word的完整繳交包留在本機。

## 系統與說明

- [純程式系統v1.4 ZIP](deliverables/系統_v1.4_F10.zip)：132個封存項目，包含程式、測試、示範資料及manifest，不含Word。
- [系統ZIP校驗值](deliverables/校驗.json)
- [F10功能、API、排序與限制](../v14.md)
- [真實Red→Green→Refactor紀錄](../v14-tdd/README.md)

ZIP固定於已驗證的程式提交`64895d1`，不因本次證據索引提交而改寫其來源。儲存庫根目錄可直接執行同一套v1.4程式。

## 實際驗證

- 主專案446／446通過，獨立交付副本446／446通過，皆0失敗、0錯誤、0略過。
- F10共97項：舊58項、先行22項、擴充驗收17項。
- 先行22 Red → F10共80 Green → 相關237 Refactor通過；另保存後續3fail／14pass及修正後121項整合結果。
- 四事件的完整可行解集合與最少變動成本，經獨立組合枚舉及Floyd-Warshall核對。
- 教室停用示範首選保留2／2原課程，只換教室；全部6個共同方案包含不同教室與課表。
- 新舊F10、F7／F8／F9、F6存讀與存檔失敗回復均列入測試。原始TDD中的測試資料格式錯誤也完整保留。

## 測試證據

- [主專案回歸JSON](證據/主專案回歸/results.json)、[HTML](證據/主專案回歸/report.html)
- [獨立發行回歸JSON](證據/發行快照回歸/results.json)、[HTML](證據/發行快照回歸/report.html)
- [四事件前後與保留率](證據/四事件驗收摘要.json)、[終端示範](證據/四事件示範.txt)
- [版本與驗證摘要](證據/版本與驗證摘要.json)、[本機TDD階段Git紀錄](證據/Git紀錄.txt)
- [先行與後續驗收原始輸出](證據/TDD/)

HTML在GitHub以原始內容顯示，下載後可用瀏覽器開啟。證據裡「尚未上傳」「遠端CI待進行」保留文件產生時的歷史狀態；當前狀態以本分支與GitHub Actions為準。其他組員人工Review並未因上傳而自動視為完成。

## 執行

```powershell
python -m pip install -r requirements.txt
python main.py --version
python v14_system.py --demo all
python main.py --data-dir data
python -B -X utf8 run_tests.py
```

主選單14及f10／v14入口啟用教室重配置與嚴格F9移動檢查。API為相容舊呼叫，需明示`relocate_rooms=True`、`strict_travel=True`並提供地圖。
範圍是受停用影響資源的局部重配，時間上限是軟性；完整政策見功能說明。個人未提交的課程、學生及示範檔未納入此次上傳。
