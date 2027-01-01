"""v1.4驗收：獨立枚舉、原課表保留優先、交易及正式入口。"""
from copy import deepcopy
from datetime import date
from itertools import combinations, product
from pathlib import Path
import subprocess
import sys

import pytest

from scheduler.campus import load_campus_graph
from scheduler.event_demo import create_event_demo
from scheduler.events import apply_replan, plan_event
from scheduler.models import Activity, Course

EVENTS=['course_full','course_time_change','room_unavailable','mandatory_activity']


def oracle(data,event,rules,graph):
    """僅針對本檔固定小資料，獨立組合與Floyd-Warshall；不呼叫專案可行性或排序。"""
    d=deepcopy(data);kind=event['event_type'];sid='S002' if kind=='course_full' else 'S001'
    before=set(d.students[sid].enrolled_courses);r=rules[sid]
    if kind=='course_time_change':d.courses[event['course_code']].slots=list(event['slots'])
    if kind=='mandatory_activity':
        raw=event['activity'];d.activities[raw['activity_id']]=Activity(**raw,participants=[sid])
    moves=['EL101'] if kind=='room_unavailable' else []
    if moves:d.classrooms[event['room_id']]['status']='disabled'
    room_ids=[n for n in sorted(d.classrooms) if not moves or n!=event['room_id']]
    assignments=list(product(room_ids,repeat=len(moves)))
    names=sorted(before|set(r.desired_courses)|set(r.required_courses))
    required={n for n in before if d.courses[n].type=='required'}|set(r.required_courses)
    dist={a:{b:0 if a==b else graph.neighbors[a].get(b,float('inf')) for b in graph.buildings} for a in graph.buildings}
    for k in dist:
        for a in dist:
            for b in dist:dist[a][b]=min(dist[a][b],dist[a][k]+dist[k][b])
    periods='123456789abc';found={}
    for rooms in assignments:
        for code,room in zip(moves,rooms):d.courses[code].room_id=room
        for n in range(len(names)+1):
            for codes in combinations(names,n):
                selected=set(codes)
                if not required<=selected:continue
                credits=sum(d.courses[c].credits for c in codes)
                if not r.min_credits<=credits<=min(r.max_credits,d.students[sid].credit_limit):continue
                if any(sum(c in s.enrolled_courses for other,s in d.students.items() if other!=sid)+1>d.courses[c].capacity for c in codes):continue
                resources=[(c.code,c.room_id,[(int(s[0]),periods.index(s[2])) for s in c.slots],c.capacity,[]) for c in d.courses.values()]
                for a in d.activities.values():
                    day=date.fromisoformat(a.date).isoweekday()
                    slots=[(day,p) for p in range(int(a.start_time[:2])-8,int(a.end_time[:2])-8)]
                    resources.append((a.activity_id,a.room_id,slots,a.expected_attendees,a.required_equipment))
                if any(d.classrooms[room]['status']!='active' or capacity>d.classrooms[room]['capacity'] or
                       set(eq)-set(d.classrooms[room]['equipment']) for _,room,_,capacity,eq in resources):continue
                if any(a[1]==b[1] and set(a[2])&set(b[2]) for a,b in combinations(resources,2)):continue
                own=[x for x in resources if x[0] in selected or x[0] in d.activities and sid in d.activities[x[0]].participants]
                slots=[s for x in own for s in x[2]]
                if len(slots)!=len(set(slots)):continue
                if {f'{day}-{periods[p]}' for day,p in slots}&set(r.forbidden_slots):continue
                entries=sorted((day,p,d.classrooms[room]['building']) for _,room,ss,_,_ in own for day,p in ss)
                if any(a[0]==b[0] and dist[a[2]][b[2]]>10+60*(b[1]-a[1]-1) for a,b in zip(entries,entries[1:])):continue
                key=(tuple(codes),tuple(('course',c,room) for c,room in zip(moves,rooms)))
                found[key]=(len(before-selected),len(before-selected)+len(selected-before))
    return found


@pytest.mark.normal
@pytest.mark.parametrize('kind',EVENTS)
def test_complete_solutions_and_minimum_change_match_independent_oracle(kind):
    """V14-A01 四事件完整解集合與獨立枚舉吻合，第一名為全域最少變動。"""
    data,event,rules=create_event_demo(kind)
    data.courses['EL102'].slots=['1-2']
    data.courses['EL103']=Course('EL103','另一替代課',3,'elective','教師',10,'EE-101',['4-3'])
    data.courses['EL104']=Course('EL104','另一時段',3,'elective','教師',10,'LIB-101',['3-4'])
    sid='S002' if kind=='course_full' else 'S001'
    rules[sid].desired_courses+=['EL103','EL104']
    graph=load_campus_graph().data;expected=oracle(data,event,rules,graph);assert expected
    result=plan_event(data,event,rules,campus_graph=graph,strict_travel=True,relocate_rooms=True,top_k=1000)
    assert result.ok
    keys={(tuple(p.students[sid].schedule.course_codes),tuple((c.source_type,c.source_id,c.to_room_id) for c in p.room_changes)) for p in result.data.plans}
    assert keys==set(expected)
    assert result.data.feasible_count==len(expected)
    best=result.data.plans[0]
    assert (best.dropped_count,best.change_count)==min(expected.values())
    if kind=='room_unavailable':
        assert best.retention_ratio==1
        assert any(p.students[sid].schedule.score.total>best.students[sid].schedule.score.total for p in result.data.plans)


@pytest.mark.boundary
def test_partial_closure_does_not_move_unaffected_resources():
    """V14-A02 局部停用未命中課程，不搬教室且不變更選課。"""
    data,event,_=create_event_demo('room_unavailable');event['slots']=['2-4']
    result=plan_event(data,event,relocate_rooms=True)
    assert result.ok and not result.data.affected_students and not result.data.plans[0].room_changes
    applied=apply_replan(data,result.data);assert applied.ok
    assert applied.data.courses==data.courses and applied.data.students==data.students
    assert applied.data.classrooms['SCI-201']['unavailable_slots']==['2-4']


@pytest.mark.error
@pytest.mark.parametrize('tamper',['missing','closed','small','occupied','unknown_without_students'])
def test_room_assignments_are_revalidated_before_apply(tamper):
    """V14-A03 確認時重查教室缺項、停用、容量、衝堂與無學生時的未知地點。"""
    data,event,rules=create_event_demo('room_unavailable')
    for name,building,capacity in [('EE-301','EE',5),('LIB-301','LIB',30),('ZZ-101','ZZ',30)]:
        data.classrooms[name]=dict(room_id=name,name=name,building=building,capacity=capacity,
            equipment=['projector'],unavailable_slots=[],status='active')
    data.courses['EL103']=Course('EL103','占用替代教室',3,'elective','教師',10,'LIB-301',['2-3'])
    if tamper=='unknown_without_students':data.students['S001'].enrolled_courses=['CS101']
    result=plan_event(data,event,rules,campus_graph=load_campus_graph().data,strict_travel=True,relocate_rooms=True)
    assert result.ok
    if tamper=='missing':result.data.plans[0].room_changes=[]
    else:
        result.data.plans[0].room_changes[0].to_room_id={
            'closed':'SCI-201','small':'EE-301','occupied':'LIB-301','unknown_without_students':'ZZ-101'}[tamper]
    applied=apply_replan(data,result.data)
    assert not applied.ok
    if tamper=='unknown_without_students':assert 'UNKNOWN_BUILDING' in {e.code for e in applied.errors}


@pytest.mark.normal
@pytest.mark.parametrize('kind',EVENTS)
def test_v14_all_event_changes_roundtrip_via_f6(kind,tmp_path):
    """V14-A04 四事件新模式的選課、教室、活動及歷程可以整筆儲存重載。"""
    from scheduler.cli import commit_operation
    from scheduler.storage import load_all,save_all
    data,event,rules=create_event_demo(kind);assert save_all(data,tmp_path).ok
    result=plan_event(data,event,rules,campus_graph=load_campus_graph().data,strict_travel=True,relocate_rooms=True)
    assert result.ok
    operation=apply_replan(data,result.data);assert operation.ok
    assert commit_operation(data,operation,str(tmp_path)).ok
    loaded,report=load_all(tmp_path);assert report.safe_to_save and loaded==data
    if kind=='room_unavailable':assert data.courses['EL101'].room_id!='SCI-201'


@pytest.mark.error
def test_relocation_save_failure_rolls_back_classrooms_and_courses(tmp_path,monkeypatch):
    """V14-A05 搬教室儲存中途失敗，五檔及記憶體全部維持原狀。"""
    from scheduler import storage
    from scheduler.cli import commit_operation
    data,event,rules=create_event_demo('room_unavailable');assert storage.save_all(data,tmp_path).ok
    before=deepcopy(data);files={p.name:p.read_bytes() for p in tmp_path.glob('*.json')}
    result=plan_event(data,event,rules,relocate_rooms=True);assert result.ok
    operation=apply_replan(data,result.data);assert operation.ok
    original=storage.os.replace
    def fail(source,target):
        if Path(target).name=='students.json' and Path(source).name.startswith('.tmp_'):raise OSError('模擬搬教室儲存失敗')
        return original(source,target)
    monkeypatch.setattr(storage.os,'replace',fail)
    assert not commit_operation(data,operation,str(tmp_path)).ok
    assert data==before and files=={p.name:p.read_bytes() for p in tmp_path.glob('*.json')}


@pytest.mark.boundary
def test_v14_version_and_four_demos_work_from_other_directory(tmp_path):
    """V14-A06 v1.4正式入口顯示四事件、保留率與教室配置，且不建立正式資料。"""
    script=Path(__file__).resolve().parents[1]/'v14_system.py'
    v=subprocess.run([sys.executable,'-B','-X','utf8',str(script),'--version'],cwd=tmp_path,capture_output=True,text=True,encoding='utf8',timeout=15)
    assert v.returncode==0 and v.stdout.strip()=='1.4.0'
    d=subprocess.run([sys.executable,'-B','-X','utf8',str(script),'--demo','all'],cwd=tmp_path,capture_output=True,text=True,encoding='utf8',timeout=15)
    assert d.returncode==0,d.stderr
    assert d.stdout.count('共同可行方案：')==4 and '原課程保留：' in d.stdout and '教室重新配置' in d.stdout
    assert not list(tmp_path.iterdir())


@pytest.mark.boundary
def test_main_cli_uses_v14_room_and_strict_policies(tmp_path,monkeypatch):
    """V14-A07 主選單F10入口預設採v1.4的重新配置與嚴格移動模式。"""
    from scheduler import cli
    data,event,rules=create_event_demo('room_unavailable');seen={};original=cli.plan_event
    def observe(*args,**kwargs):seen.update(kwargs);return original(*args,**kwargs)
    monkeypatch.setattr(cli,'plan_event',observe)
    monkeypatch.setattr(cli,'_read_dynamic_event',lambda:event)
    monkeypatch.setattr(cli,'_read_replan_criteria',lambda *_:rules)
    monkeypatch.setattr('builtins.input',lambda _:'')
    cli.run_events(data,str(tmp_path))
    assert seen.get('relocate_rooms') is True and seen.get('strict_travel') is True
    assert not list(tmp_path.iterdir())
