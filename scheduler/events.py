"""F10：驗證、模擬四種事件及原子套用重新規劃；不做輸入輸出或檔案操作。"""
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from math import isfinite
from time import perf_counter

from .adapters import system_data_from_records
from .campus import CampusGraph, travel_parameter_errors, unchecked_travel_items
from .conflict import course_occupancy, student_occupancies
from .event_rules import activity_occupancy, resource_errors, room_occupancies, schedule_errors, sorted_errors
from .models import Activity, DynamicEvent, ReplanReport, SystemData
from .replanning import search_replans, search_relocated_replans
from .room_reallocation import apply_room_changes
from .result import ErrorItem, Result
from .storage_bridge import record_dict
from .timeslot import format_slot, parse_slot
from .validators import _validate_activity, _validate_classroom


class _InvalidSlots(ValueError):
    """保留共用 INVALID_SLOT 錯誤分類。"""


def _invalid_result(exc, context):
    code = 'INVALID_SLOT' if isinstance(exc, _InvalidSlots) else 'INVALID_VALUE'
    return Result(False, errors=[ErrorItem(code, f'{context}：{exc}')])


def _id(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('代號須為非空字串')
    return value.strip().upper()


def _slots(values):
    if not isinstance(values, list):
        raise _InvalidSlots('時段須為清單')
    try:
        slots = [parse_slot(s) for s in values]
    except ValueError as exc:
        raise _InvalidSlots(str(exc)) from exc
    if len(set(slots)) != len(slots):
        raise _InvalidSlots('時段不可重複')
    return [format_slot(s) for s in sorted(slots)]


def _snapshot(data):
    rooms = []
    for room in data.classrooms.values():
        ok, code, message, clean = _validate_classroom(record_dict(room), {r['room_id'] for r in rooms})
        if not ok:
            raise ValueError(f'[{code}] {message}')
        rooms.append(clean)
    normalized = system_data_from_records(
        [record_dict(c) for c in data.courses.values()], [record_dict(s) for s in data.students.values()],
        [record_dict(a) for a in data.activities.values()], rooms)
    for course in normalized.courses.values():
        course.room_id = _id(course.room_id)
        course.slots = _slots(course.slots)
        if not course.slots:
            raise ValueError(f'{course.code} 至少需要一個時段')
    for activity in normalized.activities.values():
        activity.slots = []  # v1 以日期／起訖時間為唯一時段來源
        if activity.room_id is not None:
            activity.room_id = _id(activity.room_id)
        if set(activity.participants) - set(normalized.students):
            raise ValueError(f'{activity.activity_id} 的參加學生不存在')
    normalized.enrollment_log = deepcopy(data.enrollment_log)
    room_occupancies(normalized)  # 先驗證所有有效占用的日期與時段
    return normalized


def _event(value):
    event = deepcopy(value) if isinstance(value, DynamicEvent) else DynamicEvent(**value)
    allowed = {
        'course_full': {'course_code', 'student_ids'},
        'course_time_change': {'course_code', 'slots'},
        'room_unavailable': {'room_id', 'slots'},
        'mandatory_activity': {'student_ids', 'activity'},
    }
    if not isinstance(event.event_type, str) or event.event_type not in allowed:
        raise ValueError('事件類型須為 course_full、course_time_change、room_unavailable 或 mandatory_activity')
    for name in ('course_code', 'student_ids', 'slots', 'room_id', 'activity'):
        if name not in allowed[event.event_type] and getattr(event, name):
            raise ValueError(f'{event.event_type} 不接受欄位 {name}')
    if not isinstance(event.student_ids, list):
        raise ValueError('student_ids 須為學號清單')
    event.student_ids = sorted({_id(s) for s in event.student_ids})
    event.slots = _slots(event.slots)
    if event.course_code is not None:
        event.course_code = _id(event.course_code)
    if event.room_id is not None:
        event.room_id = _id(event.room_id)
    return event


def _course_event(data, event):
    course = data.courses.get(event.course_code)
    if course is None:
        return [], [ErrorItem('NOT_FOUND', f'課程 {event.course_code} 不存在')], []
    if course.status == 'cancelled':
        return [], [ErrorItem('COURSE_CANCELLED', f'{course.code} 已取消')], []
    enrolled = sorted(s.student_id for s in data.students.values() if course.code in s.enrolled_courses)
    if event.event_type == 'course_time_change':
        if not event.slots:
            raise ValueError('修改課程至少需要一個時段')
        course.slots = list(event.slots)
        errors = resource_errors(data, course_occupancy(course), room_occupancies(data))
        return enrolled, errors, []
    if not event.student_ids:
        raise ValueError('課程額滿事件須指定欲改選的學生 student_ids')
    if len(enrolled) < course.capacity:
        raise ValueError(f'{course.code} 尚未額滿，不可模擬為額滿')
    protected = sorted(set(enrolled) & set(event.student_ids))
    warnings = [f'{sid} 已選上 {course.code}，保留原席位，不因額滿退選' for sid in protected]
    return sorted(set(event.student_ids) - set(enrolled)), [], warnings


def _room_event(data, event):
    room = data.classrooms.get(event.room_id)
    if room is None:
        return [], [ErrorItem('NOT_FOUND', f'教室 {event.room_id} 不存在')], []
    if event.slots:
        room['unavailable_slots'] = _slots(list(set(room['unavailable_slots']) | set(event.slots)))
    else:
        room['status'] = 'disabled'
    blocked = {parse_slot(s) for s in event.slots}
    affected = [sid for sid in sorted(data.students)
                if any(o.room_id == event.room_id and (not blocked or o.slots & blocked)
                       for o in student_occupancies(data, sid))]
    return affected, [], []


def _activity_event(data, event):
    if not event.student_ids:
        raise ValueError('必要活動須指定參加學生 student_ids')
    raw = asdict(event.activity) if isinstance(event.activity, Activity) else deepcopy(event.activity)
    activity = Activity(**raw)
    if activity.participants and sorted({_id(s) for s in activity.participants}) != event.student_ids:
        raise ValueError('活動 participants 與必要參加學生不一致')
    activity.participants = list(event.student_ids)
    ok, code, message, clean = _validate_activity(asdict(activity), set(data.activities), data.classrooms)
    if not ok:
        return [], [ErrorItem(code, message)], []
    activity = Activity(**clean)
    if activity.status != 'scheduled':
        raise ValueError('新增必要活動必須為 scheduled 狀態')
    data.activities[activity.activity_id] = activity
    errors = resource_errors(data, activity_occupancy(activity), room_occupancies(data))
    return list(event.student_ids), errors, []


def _stage_event(data, event):
    staged, event = _snapshot(data), _event(event)
    missing = set(event.student_ids) - set(staged.students)
    if missing:
        return event, staged, [], [ErrorItem('NOT_FOUND', f'學生 {sid} 不存在') for sid in sorted(missing)], []
    if event.event_type in ('course_full', 'course_time_change'):
        affected, errors, warnings = _course_event(staged, event)
    elif event.event_type == 'room_unavailable':
        affected, errors, warnings = _room_event(staged, event)
    else:
        affected, errors, warnings = _activity_event(staged, event)
    return event, staged, affected, errors, warnings


def _finish_preview(report, errors, warnings, started, time_limit):
    """統一四事件的最後計時與Result；部分方案不允許選用。"""
    report.elapsed_seconds=perf_counter()-started
    if report.elapsed_seconds>=time_limit or not report.completed:
        report.completed=False
        report.plans=[]
        errors=[ErrorItem('SEARCH_TIMEOUT','重新規劃逾時，含最後方案與排序；不得宣稱完整或套用')]
    return Result(not errors,report,sorted_errors(errors),warnings)


def _original_required(data, affected):
    """必修保護從事件副本的原選課推導，不信任可編輯的預覽條件。"""
    return {sid:{code for code in data.students[sid].enrolled_courses
                 if data.courses[code].type=='required'} for sid in affected}


def plan_event(data: SystemData, event: DynamicEvent | dict,
               criteria_by_student: dict | None = None, *, top_k: int = 3,
               time_limit: float = 60, campus_graph: CampusGraph | None = None,
               relocate_rooms: bool = False, strict_travel: bool = False) -> Result:
    """預覽四類事件及共同可行的替代方案；原資料完全不變。

    event 欄位見 DynamicEvent；criteria_by_student 是學號對 F5 條件的字典。
    預設最低學分維持事件前總學分，額滿申請者另加欲選課學分；保留原必修。
    top_k 只限制輸出組數；time_limit 為整次規劃的軟性秒數上限。
    v1.4正式入口設定relocate_rooms=True、strict_travel=True；API預設保留舊呼叫相容性。
    教室方案只改受停用影響資源的教室，不改上課時間；保留率以學生－原課程配對計算。
    回傳 Result(data=ReplanReport)；錯誤含 INVALID_VALUE、NOT_FOUND、
    既有衝突代碼、NO_FEASIBLE_TIMETABLE、SEARCH_TIMEOUT。逾時禁止套用。
    """
    started = perf_counter()
    parameter_errors=travel_parameter_errors(campus_graph,strict_travel)
    if parameter_errors:
        return Result(False,errors=parameter_errors)
    try:
        if type(relocate_rooms) is not bool:
            raise ValueError('relocate_rooms須為布林值')
        if type(top_k) is not int or top_k < 1:
            raise ValueError('輸出組數須為正整數')
        if type(time_limit) not in (int, float) or not isfinite(time_limit) or time_limit <= 0:
            raise ValueError('時間上限須為正的有限秒數')
        event, staged, affected, errors, warnings = _stage_event(data, event)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return _invalid_result(exc, '事件或資料不合法')
    if errors:
        return Result(False, errors=sorted_errors(errors))
    report = ReplanReport(event, affected, deepcopy(data), staged,
                          travel_checked=campus_graph is not None, campus_graph=deepcopy(campus_graph),
                          relocate_rooms=relocate_rooms,strict_travel=strict_travel)
    try:
        search=(search_relocated_replans if relocate_rooms and event.event_type=='room_unavailable'
                else search_replans)
        errors = search(report, criteria_by_student, top_k, started + time_limit)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return _invalid_result(exc, '重新規劃條件不合法')
    return _finish_preview(report,errors,warnings,started,time_limit)


def apply_replan(data: SystemData, report: ReplanReport, *, plan_index: int = 0) -> Result:
    """重新驗證指定預覽方案，回傳可交給 F6 儲存的新 SystemData，不修改 data。

    plan_index 從 0 開始。所有受影響學生一次套用；新增 add／auto_drop 歷程。
    來源資料改變回傳 STALE_REPLAN；未完成、無解、非法方案及違規皆拒絕整筆。
    """
    if not isinstance(report, ReplanReport) or not report.completed:
        return Result(False, errors=[ErrorItem('INVALID_VALUE', '沒有已完成的重新規劃報告')])
    parameter_errors=travel_parameter_errors(report.campus_graph,report.strict_travel)
    if parameter_errors:
        return Result(False,errors=parameter_errors)
    if data != report.source_data:
        return Result(False, errors=[ErrorItem('STALE_REPLAN', '預覽後資料已改變，請重新規劃')])
    if type(plan_index) is not int or not 0 <= plan_index < len(report.plans):
        return Result(False, errors=[ErrorItem('INVALID_VALUE', '方案編號不存在')])
    try:
        _, candidate, affected, errors, _ = _stage_event(data, report.event)
        plan=report.plans[plan_index]
        if report.relocate_rooms and report.event.event_type=='room_unavailable':
            errors.extend(apply_room_changes(candidate,report.event,plan.room_changes))
            if report.strict_travel:
                moved={(c.source_type,c.source_id) for c in plan.room_changes}
                items=[o for o in room_occupancies(candidate) if (o.source_type,o.source_id) in moved]
                errors.extend(ErrorItem('UNKNOWN_BUILDING',f'無法確認重新配置地點：{name}') for name in
                              unchecked_travel_items(items,candidate.classrooms,report.campus_graph))
        elif plan.room_changes:
            raise ValueError('本事件不接受額外教室變更')
        protected=_original_required(candidate,affected)
        changes = plan.students
        if set(changes) != set(affected):
            raise ValueError('方案須包含所有受影響學生')
        for sid, change in changes.items():
            codes = change.schedule.course_codes
            allowed = set(report.students[sid].criteria.desired_courses + report.students[sid].criteria.required_courses)
            if len(codes) != len(set(codes)) or not set(codes) <= allowed or not set(codes) <= set(candidate.courses):
                raise ValueError(f'{sid} 方案課程不在允許清單或有重複')
            candidate.students[sid].enrolled_courses = sorted(codes)
        for sid in affected:
            errors.extend(ErrorItem('REQUIRED_EXCLUDED',f'{sid} 不得移除原已選必修 {code}',related_id=code)
                          for code in sorted(protected[sid]-set(candidate.students[sid].enrolled_courses)))
            errors.extend(schedule_errors(candidate, sid, report.students[sid].criteria, report.campus_graph))
            if report.strict_travel:
                errors.extend(ErrorItem('UNKNOWN_BUILDING',f'無法確認地點：{name}') for name in
                              unchecked_travel_items(student_occupancies(candidate,sid),candidate.classrooms,report.campus_graph))
        if errors:
            return Result(False, errors=sorted_errors(errors))
        _append_history(candidate, report)
        return Result(True, candidate)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return _invalid_result(exc, '無法套用方案')


def _append_history(candidate, report):
    timestamp = datetime.now(timezone.utc).isoformat()
    for sid in report.affected_students:
        before = set(record_dict(report.source_data.students[sid])['enrolled_courses'])
        after = set(candidate.students[sid].enrolled_courses)
        for action, codes in [('auto_drop', before - after), ('add', after - before)]:
            for code in sorted(codes):
                candidate.enrollment_log.append(dict(timestamp=timestamp, student_id=sid, course_code=code,
                                                      action=action, reason=f'F10 {report.event.event_type} 重新規劃'))
