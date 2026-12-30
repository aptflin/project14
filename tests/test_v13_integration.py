"""第13週先行整合驗收：獨立枚舉／評分與 F7、F8、F9 三方對照。"""
from copy import deepcopy
from itertools import combinations

import pytest

from scheduler.campus import load_campus_graph
from scheduler.models import Activity, Course, FilterCriteria, ScoreWeights, Student, SystemData
from scheduler.optimizer import search_best_timetables
from scheduler.search import compare_searches


def catalog():
    data=SystemData(students={'S001':Student('S001','整合學生','資工二',12,['CS101']),
                              'S002':Student('S002','其他學生','資工二',25,['EL108'])})
    specs=[('CS101',3,'EE','1-1'),('EL101',2,'GYM','1-2'),('EL102',2,'SCI','1-2'),
           ('EL103',3,'EE','1-3'),('EL104',3,'LIB','2-3'),('EL105',2,'EE','2-5'),
           ('EL106',1,'SCI','3-a'),('EL107',2,'GYM','3-b'),('EL108',2,'SCI','4-c')]
    for i,(code,credits,building,slot) in enumerate(specs):
        room=f'{building}-{101+i}'
        data.courses[code]=Course(code,code,credits,'required' if code=='CS101' else 'elective',
                                  '教師',1 if code=='EL108' else 10,room,[slot])
        data.classrooms[room]=dict(room_id=room,name=room,building=building,capacity=40,
                                  equipment=[],unavailable_slots=[],status='active')
    data.activities['EV001']=Activity('EV001','既有活動','2026-12-08','11:10','12:00',
                                     'once','LIB-200',['S001'])
    data.classrooms['LIB-200']=dict(room_id='LIB-200',name='活動教室',building='LIB',capacity=40,
                                    equipment=[],unavailable_slots=[],status='active')
    return data


def oracle(data,criteria,weights,preferred,travel):
    """獨立組合、Floyd-Warshall與明列評分公式；不呼叫專案準備／評分／旅行函式。"""
    graph=load_campus_graph().data
    dist={a:{b:(0 if a==b else graph.neighbors[a].get(b,float('inf'))) for b in graph.buildings}
          for a in graph.buildings}
    for k in dist:
        for a in dist:
            for b in dist:dist[a][b]=min(dist[a][b],dist[a][k]+dist[k][b])
    periods='123456789abc'
    fixed={'CS101'}
    wanted=sorted(set(criteria.desired_courses+criteria.required_courses)-fixed)
    ranked=[]
    for size in range(len(wanted)+1):
        for subset in combinations(wanted,size):
            codes=sorted(fixed|set(subset))
            if not set(criteria.required_courses)<=set(codes):continue
            courses=[data.courses[c] for c in codes]
            credits=sum(c.credits for c in courses)
            if not criteria.min_credits<=credits<=criteria.max_credits:continue
            if any(c.status!='open' or (c.code not in fixed and
                   sum(c.code in s.enrolled_courses for s in data.students.values())>=c.capacity) for c in courses):continue
            slots=[s for c in courses for s in c.slots]
            if len(slots)!=len(set(slots)) or set(slots)&set(criteria.forbidden_slots):continue
            entries=[(int(s[0]),periods.index(s[2]),data.classrooms[c.room_id]['building']) for c in courses for s in c.slots]
            entries.append((2,3,'LIB'))
            if len({e[:2] for e in entries})!=len(entries):continue
            entries.sort()
            if travel and any(a[0]==b[0] and dist[a[2]][b[2]]>10+60*(b[1]-a[1]-1) for a,b in zip(entries,entries[1:])):continue
            by_day={day:{p for d,p,_ in entries if d==day} for day in {e[0] for e in entries}}
            days=len(by_day);span=sum(max(v)-min(v)+1 for v in by_day.values());occupied=sum(map(len,by_day.values()))
            gaps=span-occupied;early=sum(0 in v for v in by_day.values())
            cr=len(set(codes)&set(preferred))/len(codes)
            dr=sum(len(v) for day,v in by_day.items() if day in criteria.preferred_days)/occupied
            score=round(-weights.days*days-weights.gaps*gaps-weights.early*early-weights.span*span+
                        weights.preferred_courses*cr+weights.preferred_days*dr,8)
            rank=(-score,days,gaps,early,span,-credits,tuple(codes))
            ranked.append((rank,tuple(codes),score))
    return [(codes,score) for _,codes,score in sorted(ranked)]


@pytest.mark.normal
@pytest.mark.parametrize('travel',[False,True])
@pytest.mark.parametrize('required',[False,True])
@pytest.mark.parametrize('weights',[ScoreWeights(),ScoreWeights(days=40,gaps=0,early=0,span=0),
                                     ScoreWeights(days=0,gaps=0,early=0,span=0,preferred_courses=100)])
def test_three_searches_match_independent_constraints_scores_and_order(travel,required,weights):
    """T-I13-01 限制、活動、學分、名額、偏好與移動套用後，完整集合及排名吻合獨立答案。"""
    data=catalog();before=deepcopy(data)
    criteria=FilterCriteria([f'EL{n}' for n in range(101,109)],['EL104'] if required else [],5,10,['3-a'],[1,2])
    preferred=['EL102','EL104'];graph=load_campus_graph().data if travel else None
    expected=oracle(data,criteria,weights,preferred,travel)
    assert expected
    kwargs=dict(weights=weights,preferred_courses=preferred,top_k=None,campus_graph=graph)
    best=search_best_timetables(data,'S001',criteria,**kwargs)
    compared=compare_searches(data,'S001',criteria,**kwargs)
    assert best.ok and compared.ok and compared.data.equivalent
    actual=lambda options:[(tuple(o.course_codes),o.score.total) for o in options]
    assert actual(best.data.schedules)==expected
    for run in (compared.data.exhaustive,compared.data.backtracking):
        assert actual(run.schedules)==expected
        assert run.solution_keys=={codes for codes,_ in expected}
    assert data==before


@pytest.mark.boundary
@pytest.mark.parametrize('day',['2026-12-08','2026-12-15'])
def test_date_sensitive_activities_agree_in_all_searches(day):
    """T-I13-02 相同星期不同日期的活動不誤判移動；同日期走不到則三者一致拒絕。"""
    data=catalog();data.activities={
        'EV001':Activity('EV001','活動一','2026-12-08','08:10','09:00','once','EE-101',['S001']),
        'EV002':Activity('EV002','活動二',day,'09:10','10:00','once','GYM-102',['S001'])}
    rules=FilterCriteria([],[],3,3);graph=load_campus_graph().data
    a=search_best_timetables(data,'S001',rules,campus_graph=graph)
    b=compare_searches(data,'S001',rules,campus_graph=graph)
    assert a.ok==b.ok==(day!='2026-12-08')
    if not a.ok:assert {e.code for e in a.errors}=={e.code for e in b.errors}=={'TRAVEL_TIME_EXCEEDED'}


@pytest.mark.error
@pytest.mark.parametrize('service',[search_best_timetables,compare_searches])
def test_strict_travel_requires_known_locations(service):
    """T-I13-03 嚴格整合模式不得把未知地點當作已完整驗證。"""
    data=catalog();data.courses['EL101'].room_id='R101'
    rules=FilterCriteria(['EL101'],[],5,5)
    result=service(data,'S001',rules,campus_graph=load_campus_graph().data,strict_travel=True)
    assert not result.ok and 'UNKNOWN_BUILDING' in {e.code for e in result.errors}


@pytest.mark.error
@pytest.mark.parametrize('service',[search_best_timetables,compare_searches])
def test_invalid_graph_object_returns_result(service):
    """T-I13-04 Graph 參數型別錯誤應透過 Result 回報。"""
    result=service(catalog(),'S001',FilterCriteria([],[],3,3),campus_graph={})
    assert not result.ok and result.errors[0].code=='INVALID_VALUE'


@pytest.mark.boundary
def test_last_leaf_overrun_is_not_reported_complete(monkeypatch):
    """T-I13-05 最後葉節點評分超時，也須標示未完成，不能錯報完整集合。"""
    import scheduler.search as search
    clock=[0.0];original=search._record_solution
    def slow(*args):
        clock[0]+=2.0
        return original(*args)
    monkeypatch.setattr(search,'perf_counter',lambda:clock[0])
    monkeypatch.setattr(search,'_record_solution',slow)
    data=SystemData(students={'S001':Student('S001','學生','資工一',24)})
    result=search.compare_searches(data,'S001',FilterCriteria([],[],0,24),time_limit=1)
    assert not result.ok and result.data.equivalent is None
    assert not result.data.exhaustive.completed and not result.data.backtracking.completed
    assert 'SEARCH_TIMEOUT' in {e.code for e in result.errors}


@pytest.mark.normal
@pytest.mark.parametrize('size',[8,12,16])
def test_integration_benchmark_matches_independent_answer_and_real_travel(size):
    """T-I13-06 實驗資料確有8/12/16個候選，移動限制有效且三方解集合相同。"""
    from scheduler.integration_benchmark import create_integration_case, independent_solution_keys
    data,sid,rules,preferred=create_integration_case(size)
    graph=load_campus_graph().data
    without=independent_solution_keys(data,rules,None)
    expected=independent_solution_keys(data,rules,graph)
    assert len(data.courses)==size and len(expected)<len(without)
    result=compare_searches(data,sid,rules,preferred_courses=preferred,campus_graph=graph,
                             strict_travel=True,top_k=None)
    assert result.ok and result.data.candidate_count==size
    assert result.data.exhaustive.solution_keys==result.data.backtracking.solution_keys==expected
    assert result.data.exhaustive.travel_rejected>0


@pytest.mark.normal
def test_weight_changes_recommendation_without_changing_feasibility():
    """T-I13-07 偏好權重影響推薦排序，不得改變硬限制下的可行集合。"""
    data=catalog();rules=FilterCriteria([f'EL{n}' for n in range(101,109)],[],5,10,['3-a'],[1,2])
    kw=dict(top_k=None,preferred_courses=['EL102','EL104'],campus_graph=load_campus_graph().data)
    a=search_best_timetables(data,'S001',rules,weights=ScoreWeights(0,100,0,100,0,0),**kw)
    b=search_best_timetables(data,'S001',rules,weights=ScoreWeights(0,0,0,0,100,0),**kw)
    assert {tuple(s.course_codes) for s in a.data.schedules}=={tuple(s.course_codes) for s in b.data.schedules}
    assert a.data.schedules[0].course_codes!=b.data.schedules[0].course_codes


@pytest.mark.boundary
def test_v13_entrypoint_version_and_demo_are_readonly(tmp_path):
    """T-I13-08 從其他目錄啟動整合示範，顯示三方整合結果且不產生資料檔。"""
    from pathlib import Path
    import subprocess
    import sys
    script=Path(__file__).resolve().parents[1]/'v13_system.py'
    version=subprocess.run([sys.executable,'-B','-X','utf8',str(script),'--version'],cwd=tmp_path,
                           capture_output=True,text=True,encoding='utf-8',timeout=15)
    from scheduler.version import __version__
    assert version.returncode==0 and version.stdout.strip()==__version__
    result=subprocess.run([sys.executable,'-B','-X','utf8',str(script),'--demo'],cwd=tmp_path,
                          capture_output=True,text=True,encoding='utf-8',timeout=15)
    assert result.returncode==0,result.stderr
    assert '完整可行解集合：一致' in result.stdout and '嚴格模式' in result.stdout
    assert not list(tmp_path.iterdir())
