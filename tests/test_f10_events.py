"""F10 真實先寫測試：四類事件、最少變動、多人名額及原子套用。"""
from copy import deepcopy

import pytest

from scheduler.events import apply_replan, plan_event
from scheduler.models import Activity, Course, FilterCriteria, Student, SystemData


@pytest.fixture
def event_data():
    rooms = {
        code: dict(room_id=code, name=code, building=code.split('-')[0], capacity=30,
                   equipment=['projector'], unavailable_slots=[], status='active')
        for code in ['EE-101', 'EE-102', 'SCI-201', 'LIB-101', 'GYM-101']
    }
    return SystemData(
        courses={
            'CS101': Course('CS101', '必修程式設計', 3, 'required', '王老師', 10, 'EE-101', ['1-1']),
            'EL101': Course('EL101', '原選修', 3, 'elective', '林老師', 10, 'SCI-201', ['2-3']),
            'EL102': Course('EL102', '替代選修', 3, 'elective', '李老師', 10, 'LIB-101', ['3-3']),
            'EL103': Course('EL103', '另一選修', 3, 'elective', '陳老師', 10, 'EE-102', ['4-3']),
        },
        students={
            'S001': Student('S001', '甲同學', '資工二', 24, ['CS101', 'EL101']),
            'S002': Student('S002', '乙同學', '資工二', 24, ['CS101']),
        },
        classrooms=rooms,
        enrollment_log=[dict(timestamp='2026-12-01T00:00:00+00:00', student_id='S001',
                             course_code='CS101', action='add', reason='原紀錄')],
    )


def move_event(**changes):
    return dict(event_type='course_time_change', course_code='EL101', slots=['1-1'], **changes)


def activity_event(**changes):
    activity = dict(activity_id='EV002', name='必到說明會', date='2026-12-08',
                    start_time='10:10', end_time='11:00', recurrence='once', room_id='GYM-101',
                    expected_attendees=20, organizer='系辦')
    activity.update(changes)
    return dict(event_type='mandatory_activity', student_ids=['S001'], activity=activity)


def criteria(*desired, minimum=6, maximum=6, required=None, forbidden=None):
    return FilterCriteria(list(desired), required or [], minimum, maximum, forbidden or [])


@pytest.mark.normal
def test_time_change_replaces_conflicting_elective_and_keeps_required(event_data):
    """T-F10-01 教師改時間造成衝堂，保留必修並用替代選修補足學分。"""
    result = plan_event(event_data, move_event(), {'S001': criteria('EL102', 'EL103')})
    assert result.ok
    assert result.data.affected_students == ['S001']
    change = result.data.plans[0].students['S001']
    assert change.kept_courses == ['CS101']
    assert change.dropped_courses == ['EL101']
    assert len(change.added_courses) == 1
    assert change.schedule.total_credits == 6
    assert any(e.code == 'STUDENT_TIME_CONFLICT' for e in result.data.students['S001'].issues)


@pytest.mark.normal
def test_course_full_replans_applicant_without_ejecting_enrolled_student(event_data):
    """T-F10-02 額滿影響尚未選上的申請者，已選上的同學保留席位。"""
    event_data.courses['EL101'].capacity = 1
    event = dict(event_type='course_full', course_code='EL101', student_ids=['S002'])
    result = plan_event(event_data, event, {'S002': criteria('EL102')})
    assert result.ok
    assert result.data.affected_students == ['S002']
    applied = apply_replan(event_data, result.data)
    assert applied.ok
    assert applied.data.students['S001'].enrolled_courses == ['CS101', 'EL101']
    assert applied.data.students['S002'].enrolled_courses == ['CS101', 'EL102']


@pytest.mark.normal
def test_room_disabled_excludes_courses_in_that_room(event_data):
    """T-F10-03 整間停用，替代課表不得再包含該教室的課。"""
    event = dict(event_type='room_unavailable', room_id='SCI-201')
    result = plan_event(event_data, event, {'S001': criteria('EL102')})
    assert result.ok
    applied = apply_replan(event_data, result.data)
    assert applied.data.classrooms['SCI-201']['status'] == 'disabled'
    assert applied.data.students['S001'].enrolled_courses == ['CS101', 'EL102']


@pytest.mark.normal
def test_mandatory_activity_replaces_conflicting_elective(event_data):
    """T-F10-04 新增必要活動必須保留，衝突選修改選。"""
    result = plan_event(event_data, activity_event(), {'S001': criteria('EL102')})
    assert result.ok
    applied = apply_replan(event_data, result.data)
    assert applied.ok
    assert applied.data.activities['EV002'].participants == ['S001']
    assert applied.data.students['S001'].enrolled_courses == ['CS101', 'EL102']


@pytest.mark.boundary
def test_preview_and_apply_leave_original_data_and_history_unchanged(event_data):
    """T-F10-05 預覽與套用皆回傳獨立資料，不變更呼叫者與原歷程。"""
    before = deepcopy(event_data)
    result = plan_event(event_data, move_event(), {'S001': criteria('EL102')})
    applied = apply_replan(event_data, result.data)
    assert event_data == before
    assert applied.ok and applied.data is not event_data
    assert applied.data.enrollment_log[0] == before.enrollment_log[0]
    actions = [(r['course_code'], r['action']) for r in applied.data.enrollment_log[1:]]
    assert actions == [('EL101', 'auto_drop'), ('EL102', 'add')]
    assert all(r['reason'] and 'T' in r['timestamp'] for r in applied.data.enrollment_log[1:])


@pytest.mark.normal
def test_no_disruption_preserves_all_original_courses_even_when_score_prefers_replacement(event_data):
    """T-F10-06 最少退課優先於 F7 偏好分數，不任意換掉有效安排。"""
    event = dict(event_type='course_time_change', course_code='EL101', slots=['2-4'])
    result = plan_event(event_data, event, {'S001': criteria('EL102', 'EL103')})
    assert result.ok
    change = result.data.plans[0].students['S001']
    assert change.kept_courses == ['CS101', 'EL101']
    assert change.dropped_courses == change.added_courses == []


@pytest.mark.error
def test_conflicting_required_courses_have_explicit_no_solution_reason(event_data):
    """T-F10-07 兩門必修因改時間而衝突，不得偷偷退必修。"""
    event_data.courses['EL101'].type = 'required'
    result = plan_event(event_data, move_event(), {'S001': criteria('EL102')})
    assert not result.ok and not result.data.plans
    assert 'NO_FEASIBLE_TIMETABLE' in {e.code for e in result.errors}
    assert 'REQUIRED_CONFLICT' in {e.code for e in result.data.students['S001'].errors}
    assert not apply_replan(event_data, result.data).ok


@pytest.mark.normal
def test_shared_last_seat_is_allocated_once_using_joint_plans(event_data):
    """T-F10-08 多人改選同一剩餘名額，必須給出可同時成立的分配。"""
    event_data.students['S002'].enrolled_courses.append('EL101')
    event_data.courses['EL102'].capacity = event_data.courses['EL103'].capacity = 1
    result = plan_event(event_data, move_event(), {
        'S001': criteria('EL102', 'EL103'), 'S002': criteria('EL102', 'EL103'),
    }, top_k=5)
    assert result.ok and len(result.data.plans) == 2
    for index, plan in enumerate(result.data.plans):
        added = [p.added_courses for p in plan.students.values()]
        assert sorted(added) == [['EL102'], ['EL103']]
        assert apply_replan(event_data, result.data, plan_index=index).ok


@pytest.mark.error
def test_individually_feasible_but_shared_capacity_impossible(event_data):
    """T-F10-09 個別皆可改選，但共同搶一席時整體無解，不得超收。"""
    event_data.students['S002'].enrolled_courses.append('EL101')
    event_data.courses['EL102'].capacity = 1
    result = plan_event(event_data, move_event(), {
        'S001': criteria('EL102'), 'S002': criteria('EL102'),
    })
    assert not result.ok and not result.data.plans
    assert 'COURSE_FULL' in {e.code for e in result.errors}


@pytest.mark.boundary
def test_partial_room_closure_only_affects_overlapping_slots(event_data):
    """T-F10-10 局部停用依星期節次比對，不影響同教室其他時段。"""
    event = dict(event_type='room_unavailable', room_id='SCI-201', slots=['2-4'])
    result = plan_event(event_data, event)
    assert result.ok and result.data.affected_students == []
    applied = apply_replan(event_data, result.data)
    assert applied.data.classrooms['SCI-201']['status'] == 'active'
    assert applied.data.classrooms['SCI-201']['unavailable_slots'] == ['2-4']


@pytest.mark.error
def test_fixed_activity_in_disabled_room_reports_reason(event_data):
    """T-F10-11 已報名活動在停用教室時回報無解，不能忽略或取消活動。"""
    event_data.activities['EV001'] = Activity('EV001', '讀書會', '2026-12-09', '12:10', '13:00',
                                            'weekly', 'LIB-101', ['S001'])
    result = plan_event(event_data, dict(event_type='room_unavailable', room_id='LIB-101'))
    assert not result.ok
    assert 'ROOM_UNAVAILABLE' in {e.code for e in result.errors}
    assert event_data.activities['EV001'].participants == ['S001']


@pytest.mark.error
@pytest.mark.parametrize('event', [
    None, [], {'event_type': 'typo'},
    {'event_type': 'course_time_change', 'course_code': 'EL101', 'slots': ['8-1']},
    {'event_type': 'course_time_change', 'course_code': 'EL101', 'slots': ['1-1', '1-1']},
    {'event_type': 'course_time_change', 'course_code': 'ZZ999', 'slots': ['1-1']},
    {'event_type': 'room_unavailable', 'room_id': 'NO-999'},
    {'event_type': 'course_full', 'course_code': 'EL101', 'student_ids': ['S999']},
    {'event_type': 'course_full', 'course_code': 'EL101', 'student_ids': ['S002']},
    {'event_type': 'room_unavailable', 'room_id': 'SCI-201', 'unexpected': 1},
])
def test_invalid_events_are_atomic_errors(event_data, event):
    """T-F10-12 非法事件、錯誤時段及非額滿課程皆回傳錯誤，資料不變。"""
    before = deepcopy(event_data)
    result = plan_event(event_data, event)
    assert not result.ok and result.errors
    assert result.data is None and event_data == before


@pytest.mark.error
@pytest.mark.parametrize('kwargs', [dict(top_k=0), dict(top_k=True), dict(time_limit=0),
                                     dict(time_limit=float('nan')), dict(time_limit=True)])
def test_invalid_search_options(event_data, kwargs):
    """T-F10-13 非法搜尋組數與秒數不得啟動搜尋。"""
    result = plan_event(event_data, move_event(), **kwargs)
    assert not result.ok and result.errors[0].code == 'INVALID_VALUE'


@pytest.mark.error
def test_changed_source_rejects_stale_preview(event_data):
    """T-F10-14 預覽後資料改變，拒絕使用過期方案覆蓋新的選課。"""
    result = plan_event(event_data, move_event(), {'S001': criteria('EL102')})
    event_data.students['S002'].enrolled_courses.append('EL102')
    applied = apply_replan(event_data, result.data)
    assert not applied.ok and applied.errors[0].code == 'STALE_REPLAN'


@pytest.mark.error
@pytest.mark.parametrize('index', [-1, 999, True, '0'])
def test_invalid_plan_index(event_data, index):
    """T-F10-15 非法方案編號不套用事件。"""
    report = plan_event(event_data, move_event(), {'S001': criteria('EL102')}).data
    assert not apply_replan(event_data, report, plan_index=index).ok


@pytest.mark.normal
def test_case_insensitive_event_identifiers_and_rules(event_data):
    """T-F10-16 代號不分大小寫並去除空白。"""
    event = dict(event_type='course_time_change', course_code=' el101 ', slots=['1-1'])
    assert plan_event(event_data, event, {' s001 ': criteria('el102')}).ok


@pytest.mark.error
def test_moving_course_into_occupied_room_is_rejected(event_data):
    """T-F10-17 修改時段造成教室衝堂時列出衝突並拒絕事件。"""
    event_data.courses['EL103'].room_id = 'SCI-201'
    event = dict(event_type='course_time_change', course_code='EL101', slots=['4-3'])
    result = plan_event(event_data, event)
    assert not result.ok and 'ROOM_TIME_CONFLICT' in {e.code for e in result.errors}


@pytest.mark.error
def test_mandatory_activity_capacity_cannot_exceed_room(event_data):
    """T-F10-18 必要活動也必須檢查教室與活動人數上限。"""
    result = plan_event(event_data, activity_event(expected_attendees=1,
                        participants=['S001', 'S002']))
    assert not result.ok
    assert any(e.code in ('ACTIVITY_FULL', 'INVALID_VALUE') for e in result.errors)


@pytest.mark.normal
def test_already_enrolled_student_is_not_ejected_by_full_event(event_data):
    """T-F10-19 已選上的學生不因課程額滿而失去原席次。"""
    event_data.courses['EL101'].capacity = 1
    result = plan_event(event_data, dict(event_type='course_full', course_code='EL101',
                                       student_ids=['S001']))
    assert result.ok and result.data.affected_students == []
    assert result.warnings


@pytest.mark.error
def test_all_constraint_reasons_are_collected(event_data):
    """T-F10-20 被禁課、額滿、教室停用與學分不足的原因都必須回報。"""
    event_data.courses['EL102'].capacity = 1
    event_data.students['S002'].enrolled_courses.append('EL102')
    event_data.classrooms['LIB-101']['status'] = 'disabled'
    result = plan_event(event_data, move_event(), {
        'S001': criteria('EL102', minimum=6, forbidden=['3-3']),
    })
    assert not result.ok
    codes = {e.code for p in result.data.students.values() for c in p.excluded for e in c.reasons}
    assert {'FORBIDDEN_SLOT', 'COURSE_FULL', 'ROOM_UNAVAILABLE'} <= codes


@pytest.mark.error
def test_mandatory_activity_conflict_with_required_is_not_silently_dropped(event_data):
    """T-F10-21 必須活動與必修衝突時無解，不能省略任何一項。"""
    event = activity_event(date='2026-12-07', start_time='08:10', end_time='09:00')
    result = plan_event(event_data, event)
    assert not result.ok
    assert 'ACTIVITY_TIME_CONFLICT' in {e.code for e in result.errors}


@pytest.mark.boundary
def test_different_dates_of_once_activities_do_not_conflict(event_data):
    """T-F10-22 不同日期的單次活動遵守全系統共用規則，不誤判衝突。"""
    event_data.activities['EV001'] = Activity('EV001', '前週說明會', '2026-12-01', '10:10', '11:00',
                                            'once', 'EE-102', ['S001'])
    result = plan_event(event_data, activity_event(), {'S001': criteria('EL102')})
    assert result.ok


@pytest.mark.normal
def test_f9_travel_constraint_changes_replacement(event_data):
    """T-F10-23 F10 套用 F9 移動檢查，不推薦十分鐘內走不到的課。"""
    from scheduler.campus import load_campus_graph
    event_data.courses['EL102'].room_id = 'GYM-101'
    event_data.courses['EL102'].slots = ['1-2']
    result = plan_event(event_data, move_event(), {'S001': criteria('EL102', 'EL103')},
                        campus_graph=load_campus_graph().data)
    assert result.ok and result.data.travel_checked
    assert all(p.students['S001'].added_courses == ['EL103'] for p in result.data.plans)


@pytest.mark.error
def test_timeout_is_incomplete_and_cannot_be_applied(event_data):
    """T-F10-24 逾時不得宣稱已找到最佳或無解，也不得儲存部分結果。"""
    result = plan_event(event_data, move_event(), time_limit=1e-15)
    assert not result.ok and not result.data.completed
    assert 'SEARCH_TIMEOUT' in {e.code for e in result.errors}
    assert not apply_replan(event_data, result.data).ok


@pytest.mark.normal
def test_formatted_report_contains_all_changes_and_sorted_issues(event_data):
    """T-F10-25 報告列出事件、受影響學生、全部問題、保留與加退課差異。"""
    from scheduler.events_display import format_replan_report
    result = plan_event(event_data, move_event(), {'S001': criteria('EL102')})
    text = format_replan_report(result)
    assert all(word in text for word in ['S001', '保留', 'CS101', '退選', 'EL101', '加選', 'EL102'])
    assert 'STUDENT_TIME_CONFLICT' in text and '方案 1' in text


@pytest.mark.boundary
def test_cli_cancel_does_not_save(event_data, tmp_path, monkeypatch, capsys):
    """T-F10-26 預覽後取消，記憶體及五個資料檔皆不變。"""
    from scheduler import cli
    from scheduler.storage import save_all
    assert save_all(event_data, tmp_path).ok
    before = {p.name: p.read_bytes() for p in tmp_path.glob('*.json')}
    original = deepcopy(event_data)
    answers = iter(['2', 'EL101', '1-1', 'n', ''])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    cli.run_events(event_data, str(tmp_path))
    assert event_data == original
    assert {p.name: p.read_bytes() for p in tmp_path.glob('*.json')} == before
    assert '取消' in capsys.readouterr().out


@pytest.mark.normal
def test_cli_confirm_saves_event_plan_and_history_together(event_data, tmp_path, monkeypatch, capsys):
    """T-F10-27 確認方案後，事件、改選及歷程寫入 F6 五檔並可重新載入。"""
    from scheduler import cli
    from scheduler.storage import load_all, save_all
    assert save_all(event_data, tmp_path).ok
    answers = iter(['2', 'EL101', '1-1', 'n', '1'])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    cli.run_events(event_data, str(tmp_path))
    loaded, report = load_all(tmp_path)
    assert report.safe_to_save
    assert loaded.courses['EL101'].slots == ['1-1']
    assert 'EL101' not in loaded.students['S001'].enrolled_courses
    assert len(loaded.enrollment_log) > 1
    assert loaded == event_data
    assert '已儲存' in capsys.readouterr().out


@pytest.mark.error
def test_cli_storage_failure_preserves_memory_and_files(event_data, tmp_path, monkeypatch, capsys):
    """T-F10-28 儲存中途失敗時，事件、選課與五檔一起還原。"""
    from pathlib import Path
    from scheduler import cli, storage
    assert storage.save_all(event_data, tmp_path).ok
    before = {p.name: p.read_bytes() for p in tmp_path.glob('*.json')}
    original_data = deepcopy(event_data)
    original_replace = storage.os.replace
    def fail_students(source, target):
        if Path(target).name == 'students.json' and Path(source).name.startswith('.tmp_'):
            raise OSError('模擬儲存失敗')
        return original_replace(source, target)
    monkeypatch.setattr(storage.os, 'replace', fail_students)
    answers = iter(['2', 'EL101', '1-1', 'n', '1'])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    cli.run_events(event_data, str(tmp_path))
    assert event_data == original_data
    assert {p.name: p.read_bytes() for p in tmp_path.glob('*.json')} == before
    assert 'SAVE_FAILED' in capsys.readouterr().out


@pytest.mark.boundary
def test_readonly_cli_allows_preview_but_never_saves(event_data, tmp_path, monkeypatch, capsys):
    """T-F10-29 載入異常的唯讀模式只可預覽，不詢問確認也不儲存。"""
    from scheduler import cli
    answers = iter(['2', 'EL101', '1-1', 'n'])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    cli.run_events(event_data, str(tmp_path), writable=False)
    assert not list(tmp_path.iterdir())
    assert '唯讀' in capsys.readouterr().out


@pytest.mark.error
def test_tampered_plan_is_fully_rechecked(event_data):
    """T-F10-30 預覽內容遭更改，確認套用時仍檢查必修與學分，不能繞過限制。"""
    report = plan_event(event_data, move_event(), {'S001': criteria('EL102')}).data
    report.plans[0].students['S001'].schedule.course_codes = ['EL102']
    applied = apply_replan(event_data, report)
    assert not applied.ok
    assert {'REQUIRED_EXCLUDED', 'MIN_CREDITS_UNREACHABLE'} <= {e.code for e in applied.errors}


@pytest.mark.boundary
def test_released_seats_are_available_to_other_affected_students(event_data):
    """T-F10-31 同批重新規劃會共同釋放席位，不因舊名額占用誤判無解。"""
    event_data.students['S002'].enrolled_courses = ['CS101', 'EL103']
    event_data.courses['EL101'].capacity = event_data.courses['EL103'].capacity = 1
    event = dict(event_type='course_time_change', course_code='CS101', slots=['2-3'])
    result = plan_event(event_data, event, {
        'S001': criteria('EL103'), 'S002': criteria('EL102', forbidden=['4-3']),
    })
    assert result.ok
    plan = result.data.plans[0]
    assert plan.students['S001'].added_courses == ['EL103']
    assert plan.students['S002'].added_courses == ['EL102']
    assert apply_replan(event_data, result.data).ok


@pytest.mark.error
def test_unknown_student_criteria_is_rejected(event_data):
    """T-F10-32 學號條件拼錯不得被默默忽略。"""
    result = plan_event(event_data, move_event(), {'S999': criteria('EL102')})
    assert not result.ok and result.errors[0].code == 'INVALID_VALUE'


@pytest.mark.normal
def test_main_menu_exposes_f10(monkeypatch, event_data, tmp_path):
    """T-F10-33 正式選單第 14 項可呼叫 F10，保留儲存保護狀態。"""
    from scheduler import cli
    seen = []
    monkeypatch.setattr(cli, 'run_events', lambda data, data_dir, writable=True: seen.append((data_dir, writable)))
    answers = iter(['14', '0'])
    monkeypatch.setattr('builtins.input', lambda _: next(answers))
    cli.run(event_data, str(tmp_path), writable=False)
    assert seen == [(str(tmp_path), False)]


@pytest.mark.normal
@pytest.mark.parametrize('capacities', [(1, 1), (1, 2), (2, 1), (2, 2)])
def test_joint_solutions_match_independent_enumeration(event_data, capacities):
    """T-F10-34 共同解數與獨立乘積枚舉相同，top_k=1 也不能提早漏解。"""
    from itertools import product
    event_data.students['S002'].enrolled_courses.append('EL103')
    event_data.courses['EL102'].capacity, event_data.courses['EL103'].capacity = capacities
    event = dict(event_type='course_time_change', course_code='CS101', slots=['2-3'])
    result = plan_event(event_data, event, {
        'S001': criteria('EL102', 'EL103'), 'S002': criteria('EL102', 'EL103'),
    }, top_k=1)
    # CS101 改時間影響兩人，並與 EL101 衝突；各人只能從兩門替代選修擇一。
    expected = {(a, b) for a, b in product(('EL102', 'EL103'), repeat=2)
                if all((a, b).count(code) <= cap for code, cap in zip(('EL102', 'EL103'), capacities))}
    assert result.ok and result.data.feasible_count == len(expected)
    assert len(result.data.plans) == 1
    best = result.data.plans[0]
    # S002 的 EL103 仍有效；最佳方案只退 S001 的 EL101，不得為偏好評分多退一門。
    assert best.dropped_count == 1
    assert best.students['S002'].dropped_courses == []
    actual = tuple(next(c for c in best.students[s].schedule.course_codes if c != 'CS101')
                   for s in ('S001', 'S002'))
    assert actual in expected


@pytest.mark.error
def test_shared_capacity_rechecked_when_preview_is_tampered(event_data):
    """T-F10-35 預覽遭改成兩人共用一個名額，確認階段仍拒絕超收。"""
    event_data.students['S002'].enrolled_courses.append('EL101')
    event_data.courses['EL102'].capacity = 1
    report = plan_event(event_data, move_event(), {
        'S001': criteria('EL102', 'EL103'), 'S002': criteria('EL102', 'EL103'),
    }).data
    for change in report.plans[0].students.values():
        change.schedule.course_codes = ['CS101', 'EL102']
    result = apply_replan(event_data, report)
    assert not result.ok and 'COURSE_FULL' in {e.code for e in result.errors}


@pytest.mark.boundary
def test_capacity_exactly_full_and_zero_changes_are_valid(event_data):
    """T-F10-36 重規劃保留已選席位，人數剛好上限、學分剛好上限仍成功。"""
    event_data.courses['CS101'].capacity = 2
    event_data.courses['EL101'].capacity = 1
    event_data.students['S001'].credit_limit = 6
    event = dict(event_type='course_time_change', course_code='EL101', slots=['2-4'])
    result = plan_event(event_data, event, {'S001': criteria('EL102')})
    assert result.ok
    assert result.data.plans[0].change_count == 0
    assert apply_replan(event_data, result.data).ok


@pytest.mark.normal
def test_dictionary_records_and_all_event_types_roundtrip(event_data, tmp_path):
    """T-F10-37 F6 的字典或 dataclass 資料皆可改選，四類事件皆可儲存重載。"""
    from dataclasses import asdict
    from scheduler.event_demo import create_event_demo
    from scheduler.storage import load_all, save_all
    for event_type in ('course_full', 'course_time_change', 'room_unavailable', 'mandatory_activity'):
        data, event, rules = create_event_demo(event_type)
        data.courses = {code: asdict(c) for code, c in data.courses.items()}
        data.students = {sid: asdict(s) for sid, s in data.students.items()}
        result = plan_event(data, event, rules)
        applied = apply_replan(data, result.data)
        assert applied.ok and save_all(applied.data, tmp_path / event_type).ok
        loaded, report = load_all(tmp_path / event_type)
        assert report.safe_to_save and loaded == applied.data


@pytest.mark.normal
def test_all_four_demos_run_without_reading_or_writing_user_data(tmp_path):
    """T-F10-38 獨立入口可從其他目錄展示四類事件，且不產生正式資料檔。"""
    from pathlib import Path
    import subprocess
    import sys
    script = Path(__file__).resolve().parents[1] / 'f10_system.py'
    run = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), '--demo', 'all'],
                         cwd=tmp_path, capture_output=True, encoding='utf-8', timeout=15)
    assert run.returncode == 0, run.stderr
    # v1.4會列出多個合法教室配置；驗證四事件都有結果，不固定每事件只能有一解。
    assert run.stdout.count('共同可行方案：') == 4
    assert '教室重新配置 1 項' in run.stdout
    assert '未讀取或修改正式選課資料' in run.stdout
    assert not list(tmp_path.iterdir())


@pytest.mark.error
def test_illegal_event_slots_use_shared_invalid_slot_code(event_data):
    """T-F10-39 非法節次須回傳共通 INVALID_SLOT，不能混為一般欄位錯誤。"""
    event = dict(event_type='course_time_change', course_code='EL101', slots=['2-z'])
    result = plan_event(event_data, event)
    assert not result.ok and result.errors[0].code == 'INVALID_SLOT'
