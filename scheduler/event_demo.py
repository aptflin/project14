"""F10 四類事件的獨立記憶體示範資料；不載入或修改正式資料。"""
from .models import Course, FilterCriteria, Student, SystemData


def create_event_demo(event_type: str) -> tuple[SystemData, dict, dict]:
    """建立四種事件之一的獨立資料；未知類型拋出 ValueError。"""
    rooms = {code: dict(room_id=code, name=code, building=code.split('-')[0], capacity=30,
                         equipment=['projector'], unavailable_slots=[], status='active')
             for code in ['EE-101', 'SCI-201', 'LIB-101', 'GYM-101']}
    data = SystemData(
        courses={
            'CS101': Course('CS101', '程式設計必修', 3, 'required', '王老師', 10, 'EE-101', ['1-1']),
            'EL101': Course('EL101', '原選修課', 3, 'elective', '林老師', 10, 'SCI-201', ['2-3']),
            'EL102': Course('EL102', '可改選課程', 3, 'elective', '李老師', 10, 'LIB-101', ['3-3']),
        },
        students={'S001': Student('S001', '甲同學', '資工二', 24, ['CS101', 'EL101']),
                  'S002': Student('S002', '乙同學', '資工二', 24, ['CS101'])}, classrooms=rooms)
    events = {
        'course_full': dict(event_type='course_full', course_code='EL101', student_ids=['S002']),
        'course_time_change': dict(event_type='course_time_change', course_code='EL101', slots=['1-1']),
        'room_unavailable': dict(event_type='room_unavailable', room_id='SCI-201'),
        'mandatory_activity': dict(event_type='mandatory_activity', student_ids=['S001'], activity=dict(
            activity_id='EV001', name='必要說明會', date='2026-12-08', start_time='10:10',
            end_time='11:00', room_id='GYM-101', expected_attendees=20, organizer='系辦')),
    }
    if event_type not in events:
        raise ValueError('未知的示範事件類型')
    sid = 'S002' if event_type == 'course_full' else 'S001'
    if event_type == 'course_full':
        data.courses['EL101'].capacity = 1
    return data, events[event_type], {sid: FilterCriteria(['EL102'], [], 6, 6)}
