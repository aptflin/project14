"""v1.3 可重現整合實驗；純記憶體資料與統計，無檔案或人機輸入輸出。"""
from itertools import combinations
from math import isfinite
import os
import platform
from statistics import median

from .campus import CampusGraph
from .models import BenchmarkCase, BenchmarkReport, Course, FilterCriteria, Student, SystemData
from .optimizer import search_best_timetables
from .result import ErrorItem, Result
from .search import compare_searches
from .version import __version__


def create_integration_case(size: int) -> tuple[SystemData, str, FilterCriteria, list[str]]:
    """建立8/12/16門跨建築基準；其他值拋ValueError。每對候選同時段、不同教室。"""
    if type(size) is not int or size not in (8,12,16):
        raise ValueError('候選數須為8、12或16')
    data=SystemData(students={'S001':Student('S001','整合基準','資工二',24)})
    preferred=[]
    for i in range(size):
        code=f'CS{101+i}';building=('EE','SCI','GYM','SCI')[i%4];room=f'{building}-{101+i}'
        pair=i//2
        data.courses[code]=Course(code,code,3,'required' if i==0 else 'elective',f'教師{i+1}',30,room,
                                  [f'{pair//4+1}-{pair%4+1}'])
        data.classrooms[room]=dict(room_id=room,name=room,building=building,capacity=40,
                                    equipment=[],unavailable_slots=[],status='active')
        if building=='SCI':preferred.append(code)
    return data,'S001',FilterCriteria(list(data.courses),['CS101'],6,12,['7-c'],[1,2]),preferred


def independent_solution_keys(data: SystemData, criteria: FilterCriteria,
                               graph: CampusGraph | None) -> set[tuple[str,...]]:
    """基準用獨立組合枚舉及Floyd-Warshall；不呼叫F7/F8/F9可行性或評分。"""
    dist={}
    if graph is not None:
        dist={a:{b:0 if a==b else graph.neighbors[a].get(b,float('inf')) for b in graph.buildings}
              for a in graph.buildings}
        for k in dist:
            for a in dist:
                for b in dist:dist[a][b]=min(dist[a][b],dist[a][k]+dist[k][b])
    names=sorted(data.courses);found=set();periods='123456789abc'
    # 本基準每門固定3學分，據上限省略不可能的組合大小；不影響完整枚舉答案。
    for count in range((criteria.min_credits+2)//3,(criteria.max_credits//3)+1):
        for codes in combinations(names,count):
            if not set(criteria.required_courses)<=set(codes):continue
            slots=[slot for code in codes for slot in data.courses[code].slots]
            if len(set(slots))!=len(slots) or set(slots)&set(criteria.forbidden_slots):continue
            entries=sorted((int(s[0]),periods.index(s[2]),data.classrooms[data.courses[c].room_id]['building'])
                           for c in codes for s in data.courses[c].slots)
            if graph is not None and any(a[0]==b[0] and dist[a[2]][b[2]]>10+60*(b[1]-a[1]-1)
                                         for a,b in zip(entries,entries[1:])):continue
            found.add(codes)
    return found


def _validation(data,sid,criteria,preferred,graph,comparison):
    expected=independent_solution_keys(data,criteria,graph)
    best=search_best_timetables(data,sid,criteria,top_k=None,preferred_courses=preferred,
                                 campus_graph=graph,strict_travel=graph is not None)
    keys={tuple(s.course_codes) for s in best.data.schedules} if best.data else set()
    ranking=lambda schedules:[(tuple(s.course_codes),s.score.total) for s in schedules]
    a,b=comparison.exhaustive,comparison.backtracking
    return dict(oracle_count=len(expected),f7_count=len(keys),
                all_sets_equal=expected==keys==a.solution_keys==b.solution_keys,
                all_rankings_equal=ranking(best.data.schedules)==ranking(a.schedules)==ranking(b.schedules),
                top_three=ranking(a.schedules)[:3])


def run_integration_benchmarks(graph: CampusGraph, *, repetitions: int = 6,
                                time_limit: float = 60) -> Result:
    """同資料比較啟用/停用移動限制，含1輪暖身及交錯順序；回傳報告字典。

    完整比較8/12/16門、窮舉/回溯、F7排名與獨立答案；參數錯誤INVALID_VALUE，
    逾時沿用SEARCH_TIMEOUT；未完成不宣稱集合一致或最佳。沒有讀寫檔案。
    """
    if (not isinstance(graph,CampusGraph) or type(repetitions) is not int or not 1<=repetitions<=20
            or type(time_limit) not in (int,float) or not isfinite(time_limit) or time_limit<=0):
        return Result(False,errors=[ErrorItem('INVALID_VALUE','圖形、重複次數或時間上限不合法')])
    environment=dict(python=platform.python_version(),platform=platform.platform(),
                     logical_cpus=str(os.cpu_count()),version=__version__,warmups='1 per size/mode',
                     timing='perf_counter; scoring and final sorting included; soft deadline')
    output=dict(environment=environment,modes={},validation=[]);errors=[]
    for mode in ('without_travel','strict_travel'):
        selected_graph=graph if mode=='strict_travel' else None
        report=BenchmarkReport(repetitions,time_limit,dict(environment,mode=mode))
        for size in (8,12,16):
            data,sid,criteria,preferred=create_integration_case(size)
            kw=dict(preferred_courses=preferred,top_k=None,time_limit=time_limit,
                    campus_graph=selected_graph,strict_travel=selected_graph is not None)
            warmup=compare_searches(data,sid,criteria,**kw)
            errors.extend(warmup.errors)
            case=BenchmarkCase(size)
            for iteration in range(repetitions):
                result=compare_searches(data,sid,criteria,
                    first_algorithm='exhaustive' if iteration%2==0 else 'backtracking',**kw)
                if result.data is not None:case.comparisons.append(result.data)
                errors.extend(result.errors)
            report.cases.append(case)
            if len(case.comparisons)==repetitions and all(r.equivalent is True for r in case.comparisons):
                validation=_validation(data,sid,criteria,preferred,selected_graph,case.comparisons[0])
                validation.update(mode=mode,candidate_count=size)
                output['validation'].append(validation)
                if not validation['all_sets_equal'] or not validation['all_rankings_equal']:
                    errors.append(ErrorItem('SEARCH_RESULT_MISMATCH',f'{mode}/{size} 三方集合或排名不一致'))
        output['modes'][mode]=report
    return Result(not errors,output,errors)


def integration_rows(result: Result) -> list[dict]:
    """回傳實驗的逐情境中位數與範圍，完成與未完成分開，不將超時當完成秒數。"""
    rows=[]
    if not isinstance(result.data,dict):return rows
    for mode,report in result.data['modes'].items():
        for case in report.cases:
            for name in ('exhaustive','backtracking'):
                runs=[getattr(c,name) for c in case.comparisons];done=[r for r in runs if r.completed]
                times=[r.elapsed_seconds*1000 for r in done]
                rows.append(dict(mode=mode,candidates=case.candidate_count,algorithm=name,
                    completed=len(done),repetitions=report.repetitions,nodes=median([r.visited_nodes for r in done]) if done else None,
                    median_ms=median(times) if times else None,min_ms=min(times) if times else None,
                    max_ms=max(times) if times else None,solutions=len(done[0].solution_keys) if done else None,
                    equivalent=len(case.comparisons)==report.repetitions and all(c.equivalent is True for c in case.comparisons)))
    return rows
