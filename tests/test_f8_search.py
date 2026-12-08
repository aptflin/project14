"""F8 測試先行：完整集合一致、節點定義、超時及基準資料。"""
from copy import deepcopy

import pytest

from scheduler.models import Course, FilterCriteria, Student, SystemData
from scheduler.search import compare_searches, create_benchmark_case, run_benchmarks


def small_data():
    data = SystemData(students={"S001": Student("S001", "學生", "資工二", 24)})
    for i in range(3):
        code = f"CS{101+i}"
        data.courses[code] = Course(code, code, 3, "elective", "教師", 10, "EE-101", [f"1-{i+2}"])
    return data


@pytest.mark.normal
def test_both_algorithms_enumerate_identical_complete_sets():
    """T-F8-01 完整集合一致，不只比較解數或前k名。"""
    data = small_data()
    result = compare_searches(data, "S001", FilterCriteria(list(data.courses), [], 0, 24), top_k=1)
    assert result.ok and result.data.equivalent is True
    a, b = result.data.exhaustive, result.data.backtracking
    assert a.completed and b.completed
    assert len(a.solution_keys) == len(b.solution_keys) == 8
    assert a.solution_keys == b.solution_keys
    assert a.visited_nodes == b.visited_nodes == 15
    assert a.leaf_nodes == b.leaf_nodes == 8
    assert a.schedules == b.schedules and len(a.schedules) == 1


@pytest.mark.normal
def test_conflicts_required_and_credit_pruning():
    """T-F8-02 回溯剪枝仍有全部答案，節點數較少。"""
    data = small_data()
    data.courses["CS102"].slots = ["1-2"]
    result = compare_searches(data, "S001", FilterCriteria(list(data.courses), ["CS101"], 6, 6))
    assert result.ok
    assert result.data.exhaustive.solution_keys == {("CS101", "CS103")}
    assert result.data.backtracking.solution_keys == result.data.exhaustive.solution_keys
    assert result.data.backtracking.visited_nodes < result.data.exhaustive.visited_nodes


@pytest.mark.boundary
def test_empty_search_has_one_empty_solution():
    """T-F8-03 零候選的空集合為一組合法解。"""
    result = compare_searches(small_data(), "S001", FilterCriteria([], [], 0, 0))
    assert result.ok and result.data.exhaustive.solution_keys == {()}
    assert result.data.exhaustive.visited_nodes == 1


@pytest.mark.boundary
def test_inputs_are_unchanged():
    """T-F8-04 比較不修改條件或系統資料。"""
    data = small_data()
    criteria = FilterCriteria(list(data.courses), [], 3, 6)
    before = deepcopy((data, criteria))
    assert compare_searches(data, " s001 ", criteria).ok
    assert (data, criteria) == before


@pytest.mark.error
@pytest.mark.parametrize("limit", [0, -1, True, "60", float("nan"), float("inf")])
def test_invalid_time_limits(limit):
    """T-F8-05 非法時間上限回傳錯誤。"""
    result = compare_searches(small_data(), "S001", FilterCriteria(max_credits=24), time_limit=limit)
    assert not result.ok and "INVALID_VALUE" in [e.code for e in result.errors]


@pytest.mark.normal
@pytest.mark.parametrize("size,expected", [(8, 26), (12, 130), (16, 378)])
def test_required_benchmark_sizes(size, expected):
    """T-F8-06 8/12/16門資料的完整解符合獨立組合公式。"""
    data, sid, criteria = create_benchmark_case(size)
    assert len(data.courses) == size
    result = compare_searches(data, sid, criteria)
    assert result.ok and result.data.equivalent
    assert result.data.candidate_count == size
    assert len(result.data.exhaustive.solution_keys) == expected
    assert result.data.exhaustive.visited_nodes == 2 ** (size + 1) - 1


@pytest.mark.normal
def test_benchmark_suite_has_three_sizes_and_repeats():
    """T-F8-07 三組資料可重複執行並交替順序。"""
    result = run_benchmarks(repetitions=2)
    assert result.ok
    assert [case.candidate_count for case in result.data.cases] == [8, 12, 16]
    for case in result.data.cases:
        assert len(case.comparisons) == 2
        assert all(report.equivalent is True for report in case.comparisons)
        assert case.comparisons[0].execution_order != case.comparisons[1].execution_order


@pytest.mark.error
def test_timeout_is_incomplete_and_not_equivalent(monkeypatch):
    """T-F8-08 用可控時鐘驗證逾時，不依賴機器速度或sleep。"""
    from itertools import count
    import scheduler.search as search
    ticks = count()
    monkeypatch.setattr(search, "perf_counter", lambda: next(ticks))
    result = compare_searches(small_data(), "S001", FilterCriteria(max_credits=24), time_limit=.5)
    assert not result.ok and result.errors[0].code == "SEARCH_TIMEOUT"
    assert result.data.equivalent is None
    assert not result.data.exhaustive.completed and not result.data.backtracking.completed
    assert result.data.exhaustive.visited_nodes == 0


@pytest.mark.error
def test_one_incomplete_run_does_not_claim_equal_sets(monkeypatch):
    """T-F8-09 即使部分集合相等，只要一者未完成仍不可驗證一致。"""
    import scheduler.search as search
    original = search._run_algorithm
    def incomplete(*args):
        result = original(*args)
        if result.algorithm == "exhaustive":
            result.completed = False
        return result
    monkeypatch.setattr(search, "_run_algorithm", incomplete)
    data = small_data()
    result = compare_searches(data, "S001", FilterCriteria(list(data.courses), [], 3, 9))
    assert not result.ok and result.data.equivalent is None
    assert result.data.exhaustive.solution_keys == result.data.backtracking.solution_keys
    from scheduler.search_display import format_search_report
    text = format_search_report(result)
    assert "暫列第" in text and "未驗證" in text


@pytest.mark.error
def test_equal_counts_different_sets_are_detected(monkeypatch):
    """T-F8-10 注入同解數不同集合，確認比較不是只看解數。"""
    import scheduler.search as search
    original = search._run_algorithm
    def corrupted(*args):
        result = original(*args)
        if result.algorithm == "backtracking":
            result.solution_keys.remove(())
            result.solution_keys.add(("ZZ999",))
        return result
    monkeypatch.setattr(search, "_run_algorithm", corrupted)
    data = small_data()
    result = compare_searches(data, "S001", FilterCriteria(list(data.courses), [], 0, 24))
    assert not result.ok and result.data.equivalent is False
    assert result.data.only_exhaustive == [()]
    assert result.data.only_backtracking == [("ZZ999",)]
    assert "SEARCH_RESULT_MISMATCH" in [error.code for error in result.errors]


@pytest.mark.normal
@pytest.mark.parametrize("seed", [11, 23, 37])
def test_complete_sets_match_independent_oracle_and_f7(seed):
    """T-F8-11 多學分、多時段與固定已選課，逐組對照獨立答案及F7。"""
    from itertools import combinations
    import random
    from scheduler.optimizer import search_best_timetables
    rng = random.Random(seed)
    data = small_data()
    for i in range(8):
        code = f"CS{101+i}"
        slots = sorted({f"{rng.randint(1,3)}-{rng.choice('2349abc')}" for _ in range(2)})
        data.courses[code] = Course(code, code, rng.randint(1, 6), "elective", "教師", 10, "EE-101", slots)
    data.courses["EN201"] = Course("EN201", "固定", 2, "required", "教師", 1, "EE-102", ["4-a"])
    data.students["S001"].enrolled_courses = ["EN201"]
    names = [name for name in sorted(data.courses) if name != "EN201"]
    expected = set()
    for size in range(9):
        for subset in combinations(names, size):
            slots = [slot for name in subset for slot in data.courses[name].slots]
            credits = 2 + sum(data.courses[name].credits for name in subset)
            if len(slots) == len(set(slots)) and 3 <= credits <= 12:
                expected.add(tuple(sorted((*subset, "EN201"))))
    criteria = FilterCriteria(names, [], 3, 12)
    result = compare_searches(data, "S001", criteria, top_k=None)
    assert result.ok
    assert result.data.exhaustive.solution_keys == result.data.backtracking.solution_keys == expected
    f7 = search_best_timetables(data, "S001", criteria, top_k=None)
    assert result.data.exhaustive.schedules == f7.data.schedules


@pytest.mark.boundary
def test_two_empty_complete_sets_mean_comparison_succeeded():
    """T-F8-12 兩種演算法完整證明無解，集合比較仍成功。"""
    data = small_data()
    data.courses["CS102"].slots = ["1-2"]
    result = compare_searches(data, "S001", FilterCriteria(["CS101", "CS102"], [], 6, 6))
    assert result.ok and result.data.equivalent is True
    assert not result.data.exhaustive.solution_keys and not result.data.backtracking.solution_keys


@pytest.mark.normal
def test_constraints_exclude_full_cancelled_and_activity_conflict():
    """T-F8-13 搜尋前沿用F7所有排除規則，並保留活動與已選課。"""
    from scheduler.models import Activity
    data = small_data()
    data.courses["CS101"].capacity = 1
    data.students["S002"] = Student("S002", "其他", "資工一", 24, ["CS101"])
    data.courses["CS102"].status = "cancelled"
    data.activities["EV001"] = Activity("EV001", "讀書會", "2026-12-07", "11:10", "12:00",
                                        "once", participants=["S001"])
    result = compare_searches(data, "S001", FilterCriteria(list(data.courses), [], 0, 24))
    assert result.ok and result.data.candidate_count == 0
    reasons = {error.code for item in result.data.context.filter_report.excluded for error in item.reasons}
    assert reasons == {"COURSE_FULL", "COURSE_CANCELLED", "ACTIVITY_TIME_CONFLICT"}
    assert result.data.exhaustive.schedules[0].occupancies[0].source_id == "EV001"


@pytest.mark.error
def test_all_validation_errors_are_collected():
    """T-F8-14 非法時間、權重、學號與時段同時回傳。"""
    result = compare_searches(small_data(), "S999", {"forbidden_slots": ["8-d"]},
                              weights={"early": -1}, time_limit=0)
    assert {error.code for error in result.errors} == {"INVALID_VALUE", "INVALID_SLOT", "NOT_FOUND"}


@pytest.mark.error
@pytest.mark.parametrize("repetitions", [0, 21, True, 1.5, "3"])
def test_invalid_benchmark_repetitions(repetitions):
    """T-F8-15 拒絕非法重複次數，不開始實驗。"""
    result = run_benchmarks(repetitions=repetitions)
    assert not result.ok and result.data is None


@pytest.mark.error
@pytest.mark.parametrize("size", [0, 7, 10, True, "8"])
def test_invalid_benchmark_size(size):
    """T-F8-16 基準產生器僅接受8、12、16門。"""
    with pytest.raises(ValueError):
        create_benchmark_case(size)


@pytest.mark.normal
def test_json_and_html_report_preserve_data_and_escape_text():
    """T-F8-17 JSON包含完整集合，HTML正確跳脫特殊字元。"""
    import json
    from scheduler.search_display import search_report_json, search_report_html
    from scheduler.result import ErrorItem, Result
    data = small_data()
    result = compare_searches(data, "S001", FilterCriteria(list(data.courses), [], 0, 24), top_k=1)
    serialized = json.loads(search_report_json(result))
    assert len(serialized["data"]["exhaustive"]["solution_keys"]) == 8
    assert serialized["data"]["exhaustive"]["completed"] is True
    error = Result(False, errors=[ErrorItem("INVALID_VALUE", "<script>bad</script>")])
    html = search_report_html(error)
    assert "<script>bad" not in html and "&lt;script&gt;bad" in html


@pytest.mark.error
def test_benchmark_timeout_preserves_all_cases_and_marks_partial(monkeypatch):
    """T-F8-18 超時仍保留三組部分結果，摘要不把超時當完成。"""
    from itertools import count
    import scheduler.search as search
    from scheduler.search_display import format_search_report
    ticks = count()
    monkeypatch.setattr(search, "perf_counter", lambda: next(ticks))
    result = run_benchmarks(repetitions=1, time_limit=.5)
    assert not result.ok and len(result.data.cases) == 3
    text = format_search_report(result)
    assert "0/1" in text and "未完成" in text and "未通過全部驗證" in text


@pytest.mark.normal
def test_reports_save_without_touching_formal_data(tmp_path):
    """T-F8-19 報告原樣儲存，並未建立五類正式資料。"""
    from scheduler.storage import save_search_reports
    result = save_search_reports('{"ok":true}', '<html>報告</html>', tmp_path)
    assert result.ok
    assert (tmp_path / "f8-results.json").read_text(encoding="utf-8") == '{"ok":true}'
    assert (tmp_path / "f8-report.html").read_text(encoding="utf-8") == '<html>報告</html>'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f8-report.html", "f8-results.json"]


@pytest.mark.error
def test_report_write_failure_rolls_back_both_files(monkeypatch, tmp_path):
    """T-F8-20 第二份報告寫入失敗，還原既有兩檔內容。"""
    import scheduler.storage as storage
    for name in ("f8-results.json", "f8-report.html"):
        (tmp_path / name).write_bytes(b'original')
    original = storage.os.replace
    failed = False
    def replace(src, dest):
        nonlocal failed
        if str(dest).endswith('f8-report.html') and not failed:
            failed = True
            raise PermissionError("injected write failure")
        return original(src, dest)
    monkeypatch.setattr(storage.os, "replace", replace)
    assert not storage.save_search_reports('{}', '<html/>', tmp_path).ok
    assert all(p.read_bytes() == b'original' for p in tmp_path.iterdir())
    assert len(list(tmp_path.iterdir())) == 2


@pytest.mark.normal
def test_v1_cli_comparison_is_read_only(monkeypatch, capsys, tmp_path):
    """T-F8-21 新選單第10項比較不呼叫正式資料儲存。"""
    from scheduler import cli
    data = small_data()
    before = deepcopy(data)
    answers = iter(["10", "S001", "CS101 CS102 CS103", "", "0", "24", "", "", "", "1", "", "60", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(cli, "save_all", lambda *_: pytest.fail("F8不應儲存正式資料"))
    cli.run(data, str(tmp_path), writable=False)
    assert "完整可行解集合：一致" in capsys.readouterr().out
    assert data == before and not list(tmp_path.iterdir())


@pytest.mark.normal
def test_legacy_adapter_and_cli(monkeypatch, capsys):
    """T-F8-22 舊資料轉接及第13項選單可比較搜尋。"""
    import f1_system
    from f8_system import compareSearchAlgorithms
    from scheduler.cli import run_legacy
    from scheduler.storage_bridge import legacy_views
    views = legacy_views(small_data())
    criteria = FilterCriteria(["CS101", "CS102", "CS103"], [], 0, 24)
    result = compareSearchAlgorithms("S001", criteria, views['courses'], views['students'], [], [])
    assert result.ok and result.data.equivalent
    monkeypatch.setattr(f1_system, "loadData", lambda path: views[path.removesuffix(".json")])
    answers = iter(["13", "S001", "CS101 CS102 CS103", "", "0", "24", "", "", "", "1", "", "60", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    run_legacy()
    assert "完整可行解集合：一致" in capsys.readouterr().out


@pytest.mark.normal
def test_standalone_benchmark_command(tmp_path):
    """T-F8-23 真正子程序執行基準並產生可讀報告。"""
    import subprocess
    import sys
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", "f8_system.py",
                             "--repetitions", "1", "--report-dir", str(tmp_path)],
                            cwd=root, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    data = json.loads((tmp_path / 'f8-results.json').read_text(encoding='utf-8'))
    assert data['ok'] and len(data['data']['cases']) == 3
    assert all(case['comparisons'][0]['equivalent'] for case in data['data']['cases'])


@pytest.mark.error
def test_bad_cli_seconds_returns_to_menu(monkeypatch, capsys):
    """T-F8-24 非法秒數顯示錯誤，不使選單中止。"""
    from scheduler.cli import run_search_comparison
    answers = iter(["S001", "CS101", "", "0", "24", "", "", "", "1", "", "bad"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    run_search_comparison(small_data())
    assert "INVALID_VALUE" in capsys.readouterr().out
