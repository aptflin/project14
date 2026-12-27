"""F10 共用資源與完整課表檢查；時間交集只呼叫 conflict.py。"""
from datetime import date
from itertools import combinations

from .campus import CampusGraph, travel_conflicts
from .conflict import course_occupancy, find_time_conflicts, overlap_slots, student_occupancies
from .models import Activity, FilterCriteria, Occupancy, SystemData
from .result import ErrorItem
from .timeslot import describe_slots, parse_slot, time_range_to_slots


def sorted_errors(errors: list[ErrorItem]) -> list[ErrorItem]:
    """錯誤去重；時間類依星期節次排序，非時間類列在後面。"""
    unique = {(e.code, e.message, tuple(e.slots), e.related_id): e for e in errors}
    return sorted(unique.values(), key=lambda e: (e.slots[0] if e.slots else (8, 12),
                                                 e.related_id or '', e.code, e.message))


def activity_occupancy(activity: Activity) -> Occupancy:
    """把已驗證活動轉為占用；日期及時間格式錯誤拋出 ValueError。"""
    slots = time_range_to_slots(date.fromisoformat(activity.date).isoweekday(),
                                activity.start_time, activity.end_time)
    return Occupancy('activity', activity.activity_id, activity.name, frozenset(slots),
                     activity.date if activity.recurrence == 'once' else None, activity.room_id)


def room_occupancies(data: SystemData) -> list[Occupancy]:
    """取得所有仍有效的課程與活動占用，不以選課人數決定教室占用。"""
    return ([course_occupancy(c) for c in data.courses.values() if c.status != 'cancelled']
            + [activity_occupancy(a) for a in data.activities.values() if a.status != 'cancelled'])


def _capacity_errors(data, target, room):
    errors = []
    if target.source_type == 'course':
        course = data.courses[target.source_id]
        if course.capacity > room['capacity']:
            errors.append(ErrorItem('ROOM_CAPACITY_INSUFFICIENT',
                                    f'{course.code} 人數上限超過教室容量', related_id=course.code))
    else:
        activity = data.activities[target.source_id]
        limit = min(activity.expected_attendees, room['capacity'])
        if len(activity.participants) > limit:
            errors.append(ErrorItem('ACTIVITY_FULL', f'{activity.activity_id} 參加人數超過上限 {limit}',
                                    related_id=activity.activity_id))
        if activity.expected_attendees > room['capacity']:
            errors.append(ErrorItem('ROOM_CAPACITY_INSUFFICIENT',
                                    f'{activity.activity_id} 預計人數超過教室容量', related_id=activity.activity_id))
        missing = set(activity.required_equipment) - set(room['equipment'])
        if missing:
            errors.append(ErrorItem('EQUIPMENT_MISSING', f'{activity.activity_id} 教室缺少設備：{", ".join(sorted(missing))}',
                                    related_id=activity.activity_id))
    return errors


def resource_errors(data: SystemData, target: Occupancy,
                    occupancies: list[Occupancy]) -> list[ErrorItem]:
    """檢查教室存在、停用、容量、設備及所有教室衝堂；回傳全部錯誤。"""
    room = data.classrooms.get(target.room_id)
    if room is None:
        return [ErrorItem('NOT_FOUND', f'{target.source_id} 的教室 {target.room_id} 不存在或未配置',
                          related_id=target.source_id)]
    errors = _capacity_errors(data, target, room)
    blocked = sorted(target.slots & {parse_slot(s) for s in room['unavailable_slots']})
    if room['status'] == 'disabled' or blocked:
        slots = blocked if room['status'] != 'disabled' else sorted(target.slots)
        errors.append(ErrorItem('ROOM_UNAVAILABLE', f'{target.source_id} 使用的教室 {target.room_id} 已停用',
                                slots, target.source_id))
    for other in occupancies:
        if other.room_id != target.room_id or (other.source_type, other.source_id) == (target.source_type, target.source_id):
            continue
        slots = overlap_slots(target, other)
        if slots:
            errors.append(ErrorItem('ROOM_TIME_CONFLICT',
                                    f'教室 {target.room_id}：{target.source_id} 與 {other.source_id} 於 {describe_slots(slots)} 衝突',
                                    slots, other.source_id))
    return sorted_errors(errors)


def schedule_errors(data: SystemData, sid: str, criteria: FilterCriteria,
                    graph: CampusGraph | None = None) -> list[ErrorItem]:
    """重新檢查已選課表全部必要條件；已持有席位僅在人數超出上限時違規。"""
    student = data.students[sid]
    items = student_occupancies(data, sid)
    all_items = room_occupancies(data)
    errors = []
    for a, b in combinations(items, 2):
        errors.extend(find_time_conflicts(a, [b]))
    for item in items:
        errors.extend(resource_errors(data, item, all_items))
    credits = sum(data.courses[code].credits for code in student.enrolled_courses
                  if data.courses[code].status != 'cancelled')
    if credits < criteria.min_credits:
        errors.append(ErrorItem('MIN_CREDITS_UNREACHABLE', f'{sid} 課表只有 {credits} 學分，最低 {criteria.min_credits}'))
    if credits > min(criteria.max_credits, student.credit_limit):
        errors.append(ErrorItem('CREDIT_LIMIT_EXCEEDED', f'{sid} 課表 {credits} 學分超過上限'))
    for code in criteria.required_courses:
        if code not in student.enrolled_courses:
            errors.append(ErrorItem('REQUIRED_EXCLUDED', f'{sid} 未包含必修課 {code}', related_id=code))
    forbidden = {parse_slot(s) for s in criteria.forbidden_slots}
    for code in student.enrolled_courses:
        course = data.courses[code]
        if course.status == 'cancelled':
            errors.append(ErrorItem('COURSE_CANCELLED', f'{code} 課程已取消', related_id=code))
        count = sum(code in s.enrolled_courses for s in data.students.values())
        if count > course.capacity:
            errors.append(ErrorItem('COURSE_FULL', f'{code} 選課 {count} 人超過上限 {course.capacity}', related_id=code))
        blocked = sorted(course_occupancy(course).slots & forbidden)
        if blocked:
            errors.append(ErrorItem('FORBIDDEN_SLOT', f'{code} 位於不可上課時段：{describe_slots(blocked)}', blocked, code))
    if graph is not None:
        errors.extend(travel_conflicts(items, data.classrooms, graph))
    return sorted_errors(errors)
