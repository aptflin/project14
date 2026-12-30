"""第13週實驗的純文字／HTML／CSV格式化，不讀寫檔案。"""
import csv
from html import escape
from io import StringIO

from .integration_benchmark import integration_rows
from .result import Result


def format_integration_report(result: Result) -> str:
    """格式化完成狀態、中位數與獨立驗證，未完成的時間保留空值。"""
    lines=['project14 系統 v1.3：F7＋F8＋F9 整合實驗']
    lines.extend(f'[{e.code}] {e.message}' for e in result.errors)
    for row in integration_rows(result):
        value='未完成' if row['median_ms'] is None else f"{row['median_ms']:.3f} ms"
        lines.append(f"{row['mode']}，{row['candidates']}門，{row['algorithm']}："
                     f"完成{row['completed']}/{row['repetitions']}，節點{row['nodes']}，"
                     f"中位數{value}，解數{row['solutions']}，集合一致={row['equivalent']}")
    if isinstance(result.data,dict):
        for row in result.data['validation']:
            lines.append(f"四方驗證 {row['mode']}/{row['candidate_count']}：獨立答案{row['oracle_count']}組，"
                         f"集合={row['all_sets_equal']}，F7/F8排名={row['all_rankings_equal']}")
    return '\n'.join(lines)


def integration_report_html(result: Result) -> str:
    """回傳可離線開啟的整合實驗報告。"""
    return ('<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>v1.3 整合實驗</title>'
            '<style>body{font-family:system-ui;max-width:1100px;margin:40px auto;padding:0 20px;line-height:1.7}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5f6;padding:20px}</style>'
            '<h1>F7＋F8＋F9 整合實驗</h1><p>每組1輪暖身，測量順序交錯；只以完成輪次統計中位數與範圍。'
            '節點包含根節點；評分與排序包含於時間。時限為軟性檢查。</p><pre>'
            +escape(format_integration_report(result))+'</pre><p>完整原始數據見 v13-results.json 及 v13-trials.csv。</p></html>')


def integration_report_csv(result: Result) -> str:
    """回傳每個測量輪次的原始CSV，暖身不列入。"""
    stream=StringIO();writer=csv.writer(stream)
    writer.writerow(['mode','candidates','repetition','first_algorithm','algorithm','completed','nodes',
                     'elapsed_seconds','solutions','travel_rejected','equivalent','preparation_seconds'])
    if isinstance(result.data,dict):
        for mode,report in result.data['modes'].items():
            for case in report.cases:
                for i,compared in enumerate(case.comparisons,1):
                    for run in (compared.exhaustive,compared.backtracking):
                        writer.writerow([mode,case.candidate_count,i,compared.execution_order[0],run.algorithm,
                            run.completed,run.visited_nodes,run.elapsed_seconds,len(run.solution_keys),
                            run.travel_rejected,compared.equivalent,compared.preparation_seconds])
    return stream.getvalue()
