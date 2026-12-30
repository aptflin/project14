"""Iteration 6A先行測試；既有F10繼續保留，本檔驗證v1.4增量需求。"""
from copy import deepcopy

import pytest

from scheduler.campus import load_campus_graph
from scheduler.event_demo import create_event_demo
from scheduler.events import apply_replan, plan_event
from scheduler.models import Activity

EVENTS=['course_full','course_time_change','room_unavailable','mandatory_activity']


@pytest.mark.normal
@pytest.mark.parametrize('kind',EVENTS)
def test_four_events_publish_real_retention_and_atomic_result(kind):
    """V14-01 四事件須可量化保留比例；教室停用優先搬教室保留課程。"""
    data,event,rules=create_event_demo(kind);before=deepcopy(data)
    kwargs={'relocate_rooms':True} if kind=='room_unavailable' else {}
    result=plan_event(data,event,rules,**kwargs)
    assert result.ok
    sid='S002' if kind=='course_full' else 'S001'
    plan=result.data.plans[0];change=plan.students[sid]
    expected_kept=['CS101','EL101'] if kind=='room_unavailable' else ['CS101']
    assert change.kept_courses==expected_kept
    assert plan.kept_count==len(expected_kept)
    assert plan.original_count==len(before.students[sid].enrolled_courses)
    assert plan.retention_ratio==len(expected_kept)/plan.original_count
    assert plan.dropped_count==len(before.students[sid].enrolled_courses)-len(expected_kept)
    applied=apply_replan(data,result.data)
    assert applied.ok and data==before
    assert set(before.students[sid].enrolled_courses)&set(applied.data.students[sid].enrolled_courses)==set(expected_kept)


@pytest.mark.error
@pytest.mark.parametrize('kind',EVENTS)
def test_original_required_cannot_be_bypassed_by_editing_preview_rules(kind):
    """V14-02 四事件確認時，不能靠刪除預覽條件繞過原已選必修。"""
    data,event,rules=create_event_demo(kind);before=deepcopy(data)
    result=plan_event(data,event,rules);assert result.ok
    sid='S002' if kind=='course_full' else 'S001'
    result.data.students[sid].criteria.required_courses=[]
    result.data.students[sid].criteria.min_credits=0
    result.data.plans[0].students[sid].schedule.course_codes=['EL102']
    applied=apply_replan(data,result.data)
    assert not applied.ok
    assert 'REQUIRED_EXCLUDED' in {e.code for e in applied.errors}
    assert data==before


@pytest.mark.boundary
@pytest.mark.parametrize('kind',EVENTS)
def test_final_joint_assembly_overrun_is_never_complete(kind,monkeypatch):
    """V14-03 四事件的最後共同方案組裝超時，也不能宣稱完成或允許套用。"""
    import scheduler.events as events
    import scheduler.replanning as replanning
    clock=[0.0];original=replanning._joint_plans
    def slow(*args,**kwargs):
        errors=original(*args,**kwargs);clock[0]=2.0;return errors
    monkeypatch.setattr(events,'perf_counter',lambda:clock[0])
    monkeypatch.setattr(replanning,'perf_counter',lambda:clock[0])
    monkeypatch.setattr(replanning,'_joint_plans',slow)
    data,event,rules=create_event_demo(kind)
    result=plan_event(data,event,rules,time_limit=1)
    assert not result.ok and not result.data.completed
    assert 'SEARCH_TIMEOUT' in {e.code for e in result.errors}
    assert not apply_replan(data,result.data).ok


@pytest.mark.error
@pytest.mark.parametrize('kind',EVENTS)
def test_strict_f9_policy_rejects_unknown_original_required_location(kind):
    """V14-04 四事件不得把必修未知地點當作移動已完整通過。"""
    data,event,rules=create_event_demo(kind)
    data.courses['CS101'].room_id='UNKNOWN-101'
    data.classrooms['UNKNOWN-101']=dict(room_id='UNKNOWN-101',name='未知教室',building='UNKNOWN',
        capacity=30,equipment=['projector'],unavailable_slots=[],status='active')
    before=deepcopy(data)
    result=plan_event(data,event,rules,campus_graph=load_campus_graph().data,strict_travel=True)
    assert not result.ok and 'UNKNOWN_BUILDING' in {e.code for e in result.errors}
    assert data==before


@pytest.mark.normal
def test_room_closure_relocates_required_course_without_enrollment_history():
    """V14-05 必修所在教室停用，若有合法空教室應保留整張課表與選課歷程。"""
    data,event,rules=create_event_demo('room_unavailable')
    data.courses['EL101'].type='required';before=deepcopy(data)
    result=plan_event(data,event,rules,relocate_rooms=True,top_k=20)
    assert result.ok and result.data.plans
    for i,plan in enumerate(result.data.plans):
        assert plan.dropped_count==plan.change_count==0
        assert len(plan.room_changes)==1
        applied=apply_replan(data,result.data,plan_index=i);assert applied.ok
        assert applied.data.students==before.students
        assert applied.data.enrollment_log==before.enrollment_log
        assert applied.data.courses['EL101'].room_id!='SCI-201'
        assert applied.data.courses['EL101'].slots==before.courses['EL101'].slots
        assert applied.data.classrooms['SCI-201']['status']=='disabled'
    assert data==before


@pytest.mark.boundary
@pytest.mark.parametrize('capacity,equipment,ok,code',[
    (30,['projector'],True,None),(15,['projector'],False,'ROOM_CAPACITY_INSUFFICIENT'),
    (30,[],False,'EQUIPMENT_MISSING'),
])
def test_room_reallocation_covers_activities_capacity_and_equipment(capacity,equipment,ok,code):
    """V14-06 課程與活動一起換教室；活動仍須符合預計人數與設備。"""
    data,event,rules=create_event_demo('room_unavailable')
    del data.courses['EL102'];rules=None
    for room in ['LIB-101','GYM-101']:data.classrooms[room]['status']='disabled'
    data.classrooms['EE-101']['capacity']=capacity;data.classrooms['EE-101']['equipment']=equipment
    data.activities['EV002']=Activity('EV002','已報名活動','2026-12-08','11:10','12:00',
        'once','SCI-201',['S001'],expected_attendees=20,required_equipment=['projector'])
    before=deepcopy(data)
    result=plan_event(data,event,rules,relocate_rooms=True)
    assert result.ok is ok
    if ok:
        plan=result.data.plans[0]
        assert {(c.source_type,c.source_id,c.to_room_id) for c in plan.room_changes}=={
            ('course','EL101','EE-101'),('activity','EV002','EE-101')}
        applied=apply_replan(data,result.data);assert applied.ok
        assert applied.data.students==before.students
        assert applied.data.activities['EV002'].room_id=='EE-101'
    else:
        assert code in {e.code for e in result.errors}
        assert 'NO_FEASIBLE_TIMETABLE' in {e.code for e in result.errors}
    assert data==before


@pytest.mark.normal
def test_room_choice_is_jointly_checked_with_f9_not_first_empty_room():
    """V14-07 第一間空教室走不到時，必須繼續搜尋可保留必修的近教室。"""
    data,event,rules=create_event_demo('room_unavailable')
    data.courses['CS101'].slots=['2-2'];data.courses['EL101'].type='required'
    data.classrooms['EE-101']['unavailable_slots']=['2-3']
    del data.courses['EL102'];rules=None
    for r in ['LIB-101','GYM-101']:data.classrooms[r]['status']='disabled'
    for room,building in [('A-301','GYM'),('Z-301','EE')]:
        data.classrooms[room]=dict(room_id=room,name=room,building=building,capacity=30,
            equipment=['projector'],unavailable_slots=[],status='active')
    result=plan_event(data,event,rules,relocate_rooms=True,strict_travel=True,
        campus_graph=load_campus_graph().data,top_k=20)
    assert result.ok and result.data.feasible_count==1
    assert result.data.plans[0].room_changes[0].to_room_id=='Z-301'
    assert result.data.plans[0].retention_ratio==1
    applied=apply_replan(data,result.data);assert applied.ok
    assert applied.data.courses['EL101'].room_id=='Z-301'


@pytest.mark.boundary
def test_room_is_reallocated_even_without_affected_students():
    """V14-08 沒學生選修仍有教室排課，停用後不能忽略資源重新配置。"""
    data,event,_=create_event_demo('room_unavailable')
    data.students['S001'].enrolled_courses=['CS101']
    result=plan_event(data,event,relocate_rooms=True)
    assert result.ok and not result.data.affected_students
    assert result.data.plans[0].room_changes
    applied=apply_replan(data,result.data);assert applied.ok
    assert applied.data.courses['EL101'].room_id!='SCI-201'
