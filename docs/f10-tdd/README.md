# F10 本次開發的 TDD 紀錄

以下是此次開發依序執行並保留的真實輸出，不是完成後模擬的失敗。完整測試檔為 `tests/test_f10_events.py`。

## 循環一：四類事件與必要條件

先建立 T-F10-01～24，參數化展開 40 項案例，再實作 `scheduler/events.py` 等服務。

- Red：[cycle1-red.txt](cycle1-red.txt)。匯入 `scheduler.events` 時發生 `ModuleNotFoundError`，pytest 在收集階段停止；這是尚未提供介面的失敗，不是 40 項斷言各自失敗。
- Green：[cycle1-green.txt](cycle1-green.txt)。完成四事件、共同容量與確認套用，40 項全部通過。
- Refactor：後續拆分容量／設備檢查、統一錯誤轉換，原 40 項保留在最終 58 項全通過結果內，見 [refactor.txt](refactor.txt)。

## 循環二：預覽、確認及 F6 存檔

新增 T-F10-25～33，包括報告、取消、確認、存檔失敗回復、唯讀、共同釋放席位、過期／被修改方案及正式選單入口。

- Red：[cycle2-red.txt](cycle2-red.txt)。`events_display`、`cli.run_events` 尚不存在，6 項失敗，43 項已通過。
- Green：[cycle2-green.txt](cycle2-green.txt)。實作格式化及 CLI，49 項全部通過。
- Refactor：介面層沿用 F6 `commit_operation`，服務不負責存檔；新增獨立枚舉、完整往返等驗收案例後，58 項仍全部通過，見 [refactor.txt](refactor.txt)。

## 循環三：完整 Red → Green → Refactor 斷言案例

案例 **T-F10-39：非法節次必須回傳 `INVALID_SLOT`**。

輸入：

```python
event = {
    'event_type': 'course_time_change',
    'course_code': 'EL101',
    'slots': ['2-z'],
}
result = plan_event(event_data, event)
assert not result.ok and result.errors[0].code == 'INVALID_SLOT'
```

### Red

執行：

```powershell
python -m pytest -q tests/test_f10_events.py -k illegal_event_slots
```

當時非法節次被最外層一般 `ValueError` 處理成 `INVALID_VALUE`，斷言實際得到：

```text
E - INVALID_SLOT
E + INVALID_VALUE
1 failed, 57 deselected
```

完整輸出見 [cycle3-red.txt](cycle3-red.txt)。

### Green

新增 `_InvalidSlots(ValueError)`，讓事件時段解析保留錯誤分類，`plan_event` 先將這種錯誤轉為 `INVALID_SLOT`，一般欄位錯誤仍回傳 `INVALID_VALUE`。

相同測試得到 **1 passed, 57 deselected**，完整輸出見 [cycle3-green.txt](cycle3-green.txt)。

### Refactor

將錯誤回傳抽成 `_invalid_result(exc, context)`，集中以例外型別決定代碼，讓事件準備、重新規劃條件及確認套用都使用相同轉換方式；另將資源檢查中的容量／設備細節抽為 `_capacity_errors`，保持服務分層。

再次執行所有 F10 案例，**58 passed**，見 [refactor.txt](refactor.txt)。T-F10-39 的斷言保持相同。

## 完整回歸

```powershell
python -B -X utf8 run_tests.py --report-dir test-results/f10/final
```

**342 項通過**：60 項 unittest、282 項 pytest，0 失敗、0 錯誤、0 略過。完整終端輸出見 [regression.txt](regression.txt)。可重跑產生 HTML／JSON 報告，測試只使用記憶體或暫存目錄。

這些文字檔記錄測試執行階段；目前未將各階段分別製作成 Git commit，因此不將文字紀錄描述為獨立的 Red／Green Git 版本。
