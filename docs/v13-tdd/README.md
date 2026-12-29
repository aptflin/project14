# 第13週真實測試順序

1. 在主專案原基準新增19項整合先行測試：`red.txt`，19 failed。
2. 納入現有4d95ac4分支，補Graph結構、嚴格地點與最後葉節點超時；`green.txt`，19 passed。
3. 抽出 `_finish_run` 集中計時收尾；相關F7/F8/F9/Review與新整合測試 `refactor.txt`，176 passed。
4. 加入實驗規模、權重及入口驗收。初稿假設改權重一定改第一名不成立，見 `weight-fixture-first-attempt.txt`；改用有明確對立偏好的資料，未改動評分函式迎合斷言。
5. `acceptance.txt`：24 passed；`regression.txt`：完整主專案407 passed（60 unittest＋347 pytest）。

以上為本次依序保存的輸出。19項Red包含未支援參數或整合行為，並非19個收集錯誤。
26項F9 Review測試與15項擴充分支案例是納入既有成果，不列作本次從零獨立撰寫。
F1-F9發行副本的349項須另以匯出後的驗證報告為準。
