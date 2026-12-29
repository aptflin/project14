"""F8 文字、JSON與HTML報告格式化；不執行輸入輸出。"""
from dataclasses import fields, is_dataclass
from html import escape
import json
from statistics import median

from .campus_display import unchecked_notice
from .models import BenchmarkReport
from .result import Result

LABELS = {"exhaustive": "窮舉", "backtracking": "回溯"}


def _comparison_lines(report):
    lines = [f"學生：{report.student_id}；篩選後候選 {report.candidate_count} 門",
             f"共同準備 {report.preparation_seconds:.6f} 秒；每種搜尋上限 {report.time_limit:g} 秒",
             "執行順序：" + " → ".join(LABELS[name] for name in report.execution_order)]
    if report.context.strict_travel:
        lines.append('嚴格模式：所有輸入地點都須可確認。')
    if report.context.travel_checked:
        lines.append(f"移動時間檢查：已啟用，窮舉排除 {report.exhaustive.travel_rejected} 組、"
                     f"回溯排除 {report.backtracking.travel_rejected} 組")
    lines.extend(unchecked_notice(report.context.travel_unchecked))
    for run in (report.exhaustive, report.backtracking):
        state = "完成" if run.completed else "逾時／部分結果"
        lines.append(f"{LABELS[run.algorithm]}：{state}，節點 {run.visited_nodes}，葉節點 {run.leaf_nodes}，"
                     f"剪枝 {run.pruned_branches}，耗時 {run.elapsed_seconds:.6f} 秒，可行解 {len(run.solution_keys)}")
        for i, option in enumerate(run.schedules, 1):
            prefix = "第" if run.completed else "暫列第"
            lines.append(f"  {prefix}{i}名：{'、'.join(option.course_codes) or '空課表'}；"
                         f"{option.total_credits}學分；評分 {option.score.total:.4f}")
    state = "一致" if report.equivalent is True else "不一致" if report.equivalent is False else "未驗證（至少一種未完成）"
    lines.append("完整可行解集合：" + state)
    for label, solutions in [("僅窮舉找到", report.only_exhaustive), ("僅回溯找到", report.only_backtracking)]:
        if solutions:
            lines.append(f"{label}共{len(solutions)}組，前5組：" + repr(solutions[:5]))
    return lines


def benchmark_rows(report: BenchmarkReport) -> list[list[str]]:
    """回傳三組基準的表格；中位數只納入已完成輪次，逾時不當成完成時間。"""
    rows = []
    for case in report.cases:
        for name in ("exhaustive", "backtracking"):
            runs = [getattr(compared, name) for compared in case.comparisons]
            complete = [run for run in runs if run.completed]
            nodes = str(int(median(run.visited_nodes for run in complete))) if complete else "未完成"
            seconds = f"{median(run.elapsed_seconds for run in complete):.6f}" if complete else "未完成"
            counts = sorted({len(run.solution_keys) for run in complete})
            count = "/".join(map(str, counts)) if counts else "僅有部分結果"
            status = "一致" if all(r.equivalent is True for r in case.comparisons) else "未通過全部驗證"
            rows.append([str(case.candidate_count), LABELS[name], f"{len(complete)}/{len(runs)}",
                         nodes, seconds, count, status])
    return rows


def format_search_report(result: Result) -> str:
    """將比較或基準Result轉為含完成狀態、節點、時間與集合一致性的中文報告。"""
    lines = ["F8 搜尋演算法比較"]
    lines.extend(f"[{error.code}] {error.message}" for error in result.errors)
    report = result.data
    if report is None:
        return "\n".join(lines)
    if isinstance(report, BenchmarkReport):
        lines.append(f"每組重複 {report.repetitions} 次；耗時採已完成輪次中位數")
        lines.append("候選數 | 演算法 | 完成輪次 | 節點中位數 | 秒數中位數 | 解數 | 集合驗證")
        lines.extend(" | ".join(row) for row in benchmark_rows(report))
        lines.append("環境：" + repr(report.environment))
    else:
        lines.extend(_comparison_lines(report))
    return "\n".join(lines)


def _jsonable(value):
    if is_dataclass(value):
        return {field.name: _jsonable(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (set, frozenset)):
        return [_jsonable(item) for item in sorted(value)]
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def search_report_json(result: Result) -> str:
    """回傳UTF-8可寫入的完整JSON文字，保留所有solution_keys及每輪原始數據。"""
    return json.dumps(_jsonable(result), ensure_ascii=False, indent=2, allow_nan=False)


def search_report_html(result: Result) -> str:
    """回傳獨立HTML報告；所有文字均跳脫，無外部資源。"""
    text = escape(format_search_report(result))
    return ('<!doctype html><html lang="zh-Hant"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>F8 搜尋演算法比較</title><style>'
            'body{font-family:system-ui,sans-serif;max-width:1100px;margin:40px auto;padding:0 20px;line-height:1.7}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:20px;background:#f3f5f7}'
            '</style><h1>F8 搜尋演算法比較</h1>'
            '<p>只有兩種搜尋皆完成才驗證全部解集合；逾時結果不是完整解，也不保證排名最佳。</p>'
            '<p>節點＝實際處理的部分或完整決策狀態。共同準備時間另外記錄；時間含評分與排序。</p>'
            '<pre>' + text + '</pre><p>各輪完整集合與數據見同資料夾 f8-results.json。</p></html>')
