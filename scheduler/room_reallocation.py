"""F10局部教室重配置；只搬停用影響的資源，不更改課程與活動時間。"""
from copy import deepcopy

from .campus import unchecked_travel_items
from .conflict import course_occupancy
from .event_rules import activity_occupancy, resource_errors, room_occupancies, sorted_errors
from .models import RoomChange
from .result import ErrorItem
from .timeslot import parse_slot


def affected_room_items(data, event):
    if event.event_type != 'room_unavailable':
        return []
    blocked={parse_slot(s) for s in event.slots}
    return sorted((o for o in room_occupancies(data)
                   if o.room_id==event.room_id and (not blocked or o.slots & blocked)),
                  key=lambda o:(o.source_type,o.source_id))


def _record(data, kind, code):
    return (data.courses if kind=='course' else data.activities)[code]


def _occupancy(data, kind, code):
    record=_record(data,kind,code)
    return course_occupancy(record) if kind=='course' else activity_occupancy(record)


def room_allocations(report, failures, deadline, clock):
    """列出全部合法局部配置；每個葉節點交給學生共同搜尋再檢查F9。"""
    targets=affected_room_items(report.event_data,report.event)
    working=deepcopy(report.event_data)
    def visit(index,changes):
        if clock()>=deadline:
            report.completed=False
            return
        report.visited_nodes+=1
        if index==len(targets):
            yield deepcopy(working),list(changes)
            return
        item=targets[index];record=_record(working,item.source_type,item.source_id)
        original=record.room_id
        try:
            for room_id in sorted(working.classrooms):
                if clock()>=deadline:
                    report.completed=False
                    return
                if room_id==report.event.room_id:
                    continue
                record.room_id=room_id
                target=_occupancy(working,item.source_type,item.source_id)
                errors=resource_errors(working,target,room_occupancies(working))
                if report.strict_travel:
                    errors.extend(ErrorItem('UNKNOWN_BUILDING',f'重新配置地點無法確認：{name}') for name in
                                  unchecked_travel_items([target],working.classrooms,report.campus_graph))
                if errors:
                    failures.extend(errors)
                    continue
                change=RoomChange(item.source_type,item.source_id,original,room_id)
                yield from visit(index+1,changes+[change])
        finally:
            record.room_id=original
    yield from visit(0,[])


def apply_room_changes(data,event,changes):
    """在待提交副本套用並重查完整配置；缺項、重複或搬動其他資源均拒絕。"""
    targets={(o.source_type,o.source_id):o for o in affected_room_items(data,event)}
    if not isinstance(changes,list) or any(not isinstance(c,RoomChange) for c in changes):
        raise ValueError('教室變更須為RoomChange清單')
    keys=[(c.source_type,c.source_id) for c in changes]
    if len(keys)!=len(set(keys)) or set(keys)!=set(targets):
        raise ValueError('教室方案須完整且僅包含本次停用影響的資源')
    for change in changes:
        target=targets[(change.source_type,change.source_id)]
        if (change.from_room_id!=target.room_id or change.to_room_id==event.room_id
                or change.to_room_id not in data.classrooms):
            raise ValueError('教室來源或目的地不合法')
        _record(data,change.source_type,change.source_id).room_id=change.to_room_id
    all_items=room_occupancies(data)
    return sorted_errors([e for c in changes for e in resource_errors(
        data,_occupancy(data,c.source_type,c.source_id),all_items)])
