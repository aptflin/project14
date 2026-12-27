"""F10 事件後搜尋：重用 F5/F7/F8，並對多人方案共同檢查剩餘席位。"""
from bisect import insort
from collections import Counter
from copy import deepcopy
from time import perf_counter

from .campus import travel_conflicts
from .course_filter import _criteria
from .event_rules import resource_errors, room_occupancies, schedule_errors, sorted_errors
from .models import FilterCriteria, ReplanOption, ReplanReport, ScheduleChange, StudentReplan
from .optimizer import prepare_search, schedule_sort_key
from .result import ErrorItem
from .search import search_backtracking


def _student_rules(report, supplied):
    if supplied is None:
        supplied = {}
    if not isinstance(supplied, dict):
        raise ValueError('criteria_by_student 須為學號對條件的字典')
    normalized = {}
    for sid, value in supplied.items():
        if not isinstance(sid, str) or sid.strip().upper() not in report.event_data.students:
            raise ValueError(f'條件中的學生 {sid} 不存在')
        sid = sid.strip().upper()
        if sid in normalized:
            raise ValueError(f'{sid} 的條件重複')
        rule, errors = _criteria(value)
        if errors:
            raise ValueError('；'.join(e.message for e in errors))
        normalized[sid] = rule
    for sid in report.affected_students:
        student = report.event_data.students[sid]
        original = list(student.enrolled_courses)
        minimum = sum(report.event_data.courses[c].credits for c in original)
        if report.event.event_type == 'course_full':
            minimum += report.event_data.courses[report.event.course_code].credits
        rule = normalized.get(sid, FilterCriteria(list(report.event_data.courses), [], minimum, student.credit_limit))
        rule.desired_courses = sorted(set(rule.desired_courses) | set(original))
        original_required = {c for c in original if report.event_data.courses[c].type == 'required'}
        rule.required_courses = sorted(set(rule.required_courses) | original_required)
        report.students[sid] = StudentReplan(sid, sorted(original), rule)


def _collect_issues(report):
    for sid, student in report.students.items():
        student.issues = schedule_errors(report.event_data, sid, student.criteria, report.campus_graph)
        if report.event.event_type == 'course_full':
            code = report.event.course_code
            student.issues.append(ErrorItem('COURSE_FULL', f'欲選課程 {code} 已額滿，需改選', related_id=code))
        student.issues = sorted_errors(student.issues)


def _resource_filter(data, prepared, student, graph):
    context = prepared.data
    errors = list(prepared.errors)
    if context is None:
        return errors
    filtered = context.report.filter_report
    all_items = room_occupancies(data)
    by_code = {o.source_id: o for o in all_items if o.source_type == 'course'}
    valid = []
    for option in filtered.candidates + filtered.excluded:
        target = by_code.get(option.code)
        if target:
            option.reasons.extend(resource_errors(data, target, all_items))
        option.reasons = sorted_errors(option.reasons)
        (student.excluded if option.reasons else valid).append(option)
    filtered.candidates, filtered.excluded = valid, student.excluded
    filtered.available_credits = sum(o.credits for o in valid)
    for option in student.excluded:
        if option.required:
            errors.append(ErrorItem('REQUIRED_EXCLUDED', f'必修課 {option.code} 被排除', related_id=option.code))
            errors.extend(option.reasons)
    if filtered.available_credits < student.criteria.min_credits:
        errors.append(ErrorItem('MIN_CREDITS_UNREACHABLE',
                                f'{student.student_id} 可選最多 {filtered.available_credits} 學分，低於最低 {student.criteria.min_credits}'))
    for item in context.baseline:
        errors.extend(resource_errors(data, item, all_items))
    if graph is not None:
        errors.extend(travel_conflicts(context.baseline, data.classrooms, graph))
    return sorted_errors(errors)


def _student_options(data, report, sid, deadline):
    student = report.students[sid]
    prepared = prepare_search(data, sid, student.criteria, top_k=None)
    student.errors = _resource_filter(data, prepared, student, report.campus_graph)
    if student.errors:
        return []
    remaining = deadline - perf_counter()
    if remaining <= 0:
        report.completed = False
        return []
    searched = search_backtracking(prepared.data, remaining)
    report.visited_nodes += searched.data.visited_nodes
    if not searched.ok:
        report.completed = False
        student.errors = searched.errors
        return []
    options, rejected = [], []
    old = set(student.original_courses)
    for schedule in searched.data.schedules:
        if perf_counter() >= deadline:
            report.completed = False
            break
        errors = (travel_conflicts(schedule.occupancies, data.classrooms, report.campus_graph)
                  if report.campus_graph is not None else [])
        if errors:
            rejected.extend(errors)
            continue
        new = set(schedule.course_codes)
        options.append(ScheduleChange(schedule, sorted(old & new), sorted(old - new), sorted(new - old)))
    if not options:
        student.errors = sorted_errors(rejected + [ErrorItem('NO_FEASIBLE_TIMETABLE',
            f'{sid} 無法同時滿足必修、學分、時間與移動限制')])
    return sorted(options, key=lambda o: (len(o.dropped_courses), len(o.dropped_courses) + len(o.added_courses),
                                           schedule_sort_key(o.schedule)))


def _plan_key(plan):
    return (plan.dropped_count, plan.change_count,
            -sum(c.schedule.score.total for c in plan.students.values()),
            tuple((sid, schedule_sort_key(c.schedule)) for sid, c in sorted(plan.students.items())))


def _joint_plans(report, options, data, top_k, deadline):
    order = sorted(options, key=lambda sid: (len(options[sid]), sid))
    counts = Counter(c for s in data.students.values() for c in s.enrolled_courses)
    ranked, capacity_errors = [], []
    stack = [(0, {}, counts)]
    while stack:
        if perf_counter() >= deadline:
            report.completed = False
            break
        index, chosen, counts = stack.pop()
        report.visited_nodes += 1
        if index == len(order):
            plan = ReplanOption(chosen, sum(len(c.dropped_courses) for c in chosen.values()),
                                sum(len(c.dropped_courses) + len(c.added_courses) for c in chosen.values()))
            insort(ranked, (_plan_key(plan), plan))
            if len(ranked) > top_k:
                ranked.pop()
            report.feasible_count += 1
            continue
        sid = order[index]
        for change in reversed(options[sid]):
            proposed = counts + Counter(change.schedule.course_codes)
            full = [c for c in change.schedule.course_codes if proposed[c] > data.courses[c].capacity]
            if full:
                capacity_errors.extend(ErrorItem('COURSE_FULL', f'{c} 剩餘名額無法同時供受影響學生改選', related_id=c)
                                       for c in full)
            else:
                stack.append((index + 1, dict(chosen, **{sid: change}), proposed))
    report.plans = [p for _, p in ranked]
    return sorted_errors(capacity_errors) if not report.feasible_count else []


def search_replans(report: ReplanReport, supplied: dict | None,
                   top_k: int, deadline: float) -> list[ErrorItem]:
    """建立所有學生候選並共同分配席位；逾時回傳 SEARCH_TIMEOUT。"""
    _student_rules(report, supplied)
    _collect_issues(report)
    released = deepcopy(report.event_data)
    for sid in report.affected_students:
        released.students[sid].enrolled_courses = []
    options = {}
    for sid in report.affected_students:
        if perf_counter() >= deadline:
            report.completed = False
            break
        options[sid] = _student_options(released, report, sid, deadline)
        if not report.completed:
            break
    errors = [e for s in report.students.values() for e in s.errors]
    if report.completed and all(options.values()):
        errors.extend(_joint_plans(report, options, released, top_k, deadline))
    if not report.completed:
        return [ErrorItem('SEARCH_TIMEOUT', '重新規劃逾時，結果尚未完整；不能宣稱最佳、無解或直接套用')]
    if not report.plans:
        errors.extend(e for s in report.students.values() for o in s.excluded for e in o.reasons)
        errors.append(ErrorItem('NO_FEASIBLE_TIMETABLE', '沒有可同時滿足所有受影響學生必要條件的替代方案'))
    return sorted_errors(errors)
