"""F8：以同一完整決策樹比較窮舉與回溯；不執行檔案或使用者輸入輸出。"""
from bisect import insort
from math import isfinite
import platform
from time import perf_counter

from .campus import travel_conflicts, travel_parameter_errors
from .conflict import course_occupancy, overlap_slots
from .models import (
    AlgorithmRun, BenchmarkCase, BenchmarkReport, Course, FilterCriteria,
    SearchComparison, ScoreWeights, SearchContext, Student, SystemData,
)
from .optimizer import build_schedule, enable_travel_check, prepare_search, schedule_sort_key
from .result import ErrorItem, Result


def _limit_errors(time_limit):
    try:
        valid = type(time_limit) in (int, float) and isfinite(time_limit) and time_limit > 0
    except OverflowError:
        valid = False
    return [] if valid else [ErrorItem("INVALID_VALUE", "每種演算法時間上限須為正的有限秒數")]


def _constraints(context):
    options = context.report.filter_report.candidates
    targets = [course_occupancy(context.data.courses[item.code]) for item in options]
    conflicts = [sum(1 << j for j in range(i) if overlap_slots(targets[i], targets[j]))
                 for i in range(len(options))]
    suffix = [0] * (len(options) + 1)
    for i in range(len(options) - 1, -1, -1):
        suffix[i] = suffix[i + 1] + options[i].credits
    required = sum(1 << i for i, option in enumerate(options) if option.required)
    return conflicts, suffix, required


def _is_feasible(mask, credits, criteria, conflicts, required):
    if mask & required != required or not criteria.min_credits <= credits <= criteria.max_credits:
        return False
    return not any(mask & (1 << i) and mask & other for i, other in enumerate(conflicts))


def _record_solution(context, mask, credits, run, ranked):
    options = context.report.filter_report.candidates
    selected = [i for i in range(len(options)) if mask & (1 << i)]
    option = build_schedule(context, selected, credits)
    if context.campus_graph is not None and travel_conflicts(
            option.occupancies, context.data.classrooms, context.campus_graph):
        run.travel_rejected += 1
        return
    run.solution_keys.add(tuple(option.course_codes))
    key = (schedule_sort_key(option), option)
    limit = context.report.top_k
    if limit is None:
        ranked.append(key)
    else:
        insort(ranked, key)
        if len(ranked) > limit:
            ranked.pop()


def _children(index, mask, credits, context, conflicts, run):
    """窮舉保留兩個分支；回溯不加入違反必修或已知衝堂的分支。"""
    option = context.report.filter_report.candidates[index]
    backtracking = run.algorithm == "backtracking"
    children = []
    if not backtracking or not option.required:
        children.append((index + 1, mask, credits))
    else:
        run.pruned_branches += 1
    if not backtracking or not mask & conflicts[index]:
        children.append((index + 1, mask | (1 << index), credits + option.credits))
    else:
        run.pruned_branches += 1
    return children


def _finish_run(run, ranked, started, time_limit):
    """計時包含最後葉節點與排序；保守標記超時結果，不把部分排名當成最佳。"""
    run.schedules = [option for _, option in sorted(ranked)]
    run.elapsed_seconds = perf_counter() - started
    if run.elapsed_seconds >= time_limit:
        run.completed = False
    return run


def _run_algorithm(context, algorithm, time_limit, constraints):
    conflicts, suffix, required = constraints
    filtered = context.report.filter_report
    options, criteria = filtered.candidates, filtered.criteria
    run, ranked = AlgorithmRun(algorithm), []
    stack = [(0, 0, filtered.current_credits)]
    started = perf_counter()
    while stack:
        if perf_counter() - started >= time_limit:
            run.completed = False
            break
        index, mask, credits = stack.pop()
        run.visited_nodes += 1
        if algorithm == "backtracking" and (
            credits > criteria.max_credits or credits + suffix[index] < criteria.min_credits
        ):
            run.pruned_branches += 1
            continue
        if index == len(options):
            run.leaf_nodes += 1
            if _is_feasible(mask, credits, criteria, conflicts, required):
                _record_solution(context, mask, credits, run, ranked)
        else:
            stack.extend(_children(index, mask, credits, context, conflicts, run))
    return _finish_run(run, ranked, started, time_limit)


def search_backtracking(context: SearchContext, time_limit: float = 60) -> Result:
    """供 F10 重用 F8 回溯；context 由 F7 prepare_search 建立。

    回傳 Result(data=AlgorithmRun)；秒數不合法為 INVALID_VALUE，
    未完成為 SEARCH_TIMEOUT，部分結果不得視為完整搜尋結果。
    """
    errors = _limit_errors(time_limit)
    if errors:
        return Result(False, errors=errors)
    run = _run_algorithm(context, 'backtracking', time_limit, _constraints(context))
    errors = [] if run.completed else [ErrorItem('SEARCH_TIMEOUT', '回溯搜尋逾時，結果尚未完整')]
    return Result(run.completed, run, errors)


def compare_searches(data: SystemData, sid: str, criteria: FilterCriteria | dict,
                     *, weights: ScoreWeights | dict | None = None,
                     preferred_courses: list[str] | None = None, top_k: int | None = 5,
                     time_limit: float = 60, first_algorithm: str = "exhaustive",
                     campus_graph=None, strict_travel: bool = False) -> Result:
    """比較窮舉與回溯，回傳 Result(data=SearchComparison)，不修改輸入。

    接收F7同樣條件；time_limit為每種演算法的秒數，預設60。
    節點為實際取出處理的一個部分或完整決策狀態，包含根節點。
    共同驗證、衝突表及suffix建立時間另外記錄，搜尋計時包含評分與結果排序。
    只有兩者完整完成才比較全部solution_keys；逾時equivalent=None。
    錯誤為F7準備錯誤、INVALID_VALUE、SEARCH_TIMEOUT、SEARCH_RESULT_MISMATCH。
    兩者完成且同為空集合仍代表比較成功，不代表存在可行課表。
    campus_graph有給時，兩種搜尋都在完整組合檢查F9移動時間，不改變節點數；
    已選課程本身走不到則回報TRAVEL_TIME_EXCEEDED。未給時結果與原本相同。
    """
    errors = _limit_errors(time_limit)
    errors.extend(travel_parameter_errors(campus_graph, strict_travel))
    if first_algorithm not in ("exhaustive", "backtracking"):
        errors.append(ErrorItem("INVALID_VALUE", "起始演算法須為exhaustive或backtracking"))
    started = perf_counter()
    prepared = prepare_search(data, sid, criteria, weights=weights,
                               preferred_courses=preferred_courses, top_k=top_k)
    errors.extend(prepared.errors)
    if errors:
        return Result(False, errors=errors)
    context = prepared.data
    if campus_graph is not None:
        travel_errors = enable_travel_check(context, data.classrooms, campus_graph, strict_travel)
        if travel_errors:
            return Result(False, errors=travel_errors)
    constraints = _constraints(context)
    preparation = perf_counter() - started
    order = [first_algorithm, "backtracking" if first_algorithm == "exhaustive" else "exhaustive"]
    runs = {name: _run_algorithm(context, name, time_limit, constraints) for name in order}
    a, b = runs["exhaustive"], runs["backtracking"]
    report = SearchComparison(context.report.student_id, len(context.report.filter_report.candidates),
                               context.report, time_limit, preparation, order, a, b)
    if not a.completed or not b.completed:
        errors.append(ErrorItem("SEARCH_TIMEOUT", "至少一種搜尋逾時；保留部分結果，未驗證集合一致性"))
    else:
        report.only_exhaustive = sorted(a.solution_keys - b.solution_keys)
        report.only_backtracking = sorted(b.solution_keys - a.solution_keys)
        report.equivalent = not report.only_exhaustive and not report.only_backtracking
        if not report.equivalent:
            errors.append(ErrorItem("SEARCH_RESULT_MISMATCH", "兩種搜尋的完整可行解集合不同"))
    return Result(not errors, report, errors)


def create_benchmark_case(size: int) -> tuple[SystemData, str, FilterCriteria]:
    """建立可重現的8/12/16門基準資料；非法size拋ValueError，不讀寫檔案。

    每兩門同時段、不同教室，第一門指定必修；每門3學分，範圍6至12。
    正確解數可用sum(C(size/2-1,k)*2**k,k=1..3)獨立推得。
    """
    if type(size) is not int or size not in (8, 12, 16):
        raise ValueError("基準候選數須為8、12或16")
    data = SystemData(students={"S001": Student("S001", "效能測試學生", "資工二", 24)})
    for i in range(size):
        code, room = f"CS{101+i}", f"EE-{101+i}"
        pair = i // 2
        data.courses[code] = Course(code, f"基準課程{i+1}", 3,
                                    "required" if i == 0 else "elective", "測試教師", 30, room,
                                    [f"{pair % 4 + 1}-{pair // 4 * 2 + 2}"])
        data.classrooms[room] = {"room_id": room, "name": room, "building": "EE", "capacity": 40,
                                 "equipment": [], "unavailable_slots": [], "status": "active"}
    return data, "S001", FilterCriteria(list(data.courses), ["CS101"], 6, 12, [], [1, 2, 3])


def run_benchmarks(*, repetitions: int = 3, time_limit: float = 60) -> Result:
    """執行8/12/16門各repetitions次，交替順序，回傳BenchmarkReport。

    參數錯誤為INVALID_VALUE；任何一輪逾時或不一致均保留報告並回傳失敗。
    環境記錄Python及平台；不修改正式資料，不讀寫檔案。
    """
    errors = _limit_errors(time_limit)
    if type(repetitions) is not int or not 1 <= repetitions <= 20:
        errors.append(ErrorItem("INVALID_VALUE", "重複次數須為1至20的整數"))
    if errors:
        return Result(False, errors=errors)
    report = BenchmarkReport(repetitions, time_limit,
                              {"python": platform.python_version(), "platform": platform.platform()})
    for size in (8, 12, 16):
        case = BenchmarkCase(size)
        for repeat in range(repetitions):
            data, sid, criteria = create_benchmark_case(size)
            compared = compare_searches(data, sid, criteria, time_limit=time_limit,
                                          first_algorithm="exhaustive" if repeat % 2 == 0 else "backtracking")
            case.comparisons.append(compared.data)
            errors.extend(ErrorItem(error.code, f"{size}門第{repeat+1}輪：{error.message}")
                          for error in compared.errors)
        report.cases.append(case)
    return Result(not errors, report, errors)
