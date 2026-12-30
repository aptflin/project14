# 第14週實際TDD順序

原基準：main 90bb723，完整407項（其中舊F10有58項），基準實跑報告另隨交付包保存。

| 階段 | 本機commit或紀錄 | 實際結果 |
| --- | --- | --- |
| Red | 29a25bf，red.txt | 22 failed，非收集錯誤 |
| Green嘗試 | green-first-attempt.txt | 5 failed、75 passed；測試資料教室代號不合格式 |
| 資料修正嘗試 | fixture-prefix-attempt.txt | 1 failed、79 passed；building與教室前綴不一致 |
| Green | 4fa6e84，green.txt | 80 passed（原58＋新22），正式驗證器未放寬 |
| Refactor | af2f785，refactor.txt | 237 passed，集中最後計時與原必修推導 |
| 擴充驗收Red | 7b93b10，acceptance-red.txt | 新17項為3 failed、14 passed |
| 擴充驗收Green | acceptance-green.txt | F10＋v1.3整合共121 passed |

個人完整案例採V14-03：四事件最後共同方案組裝超時。假時鐘令最後組裝完成後從0變2秒，上限1秒。
原版回傳ok=True、completed=True；Green補最後收尾檢查；Refactor抽成_finish_preview；四事件全部仍通過。
保留原始失敗、修正及重構輸出，不把既有四事件基本成功案例改寫成全新Red。
擴充驗收的3項Red是後續真實發現的缺口，與第一輪完整Red→Green→Refactor分開記錄。

完整回歸regression.txt：446項通過（60 unittest＋386 pytest），F10其中97項。
