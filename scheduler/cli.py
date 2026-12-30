"""F1–F10 命令列輸入輸出；既有選單呼叫本模組，不混入服務層。"""
import re

from f5_system import filterCourses
from .filter_display import format_filter_report
from .models import FilterCriteria
from .timeslot import PERIODS
from .storage import save_all
from .result import ErrorItem, Result
from .operations import apply_operation
from .storage_bridge import legacy_views, record_dict
from .optimizer import search_best_timetables
from .optimizer_display import format_optimizer_report
from .models import ScoreWeights, SystemData
from .search import compare_searches, run_benchmarks
from .search_display import format_search_report, search_report_html, search_report_json
from .storage import save_search_reports
from .campus import load_campus_graph
from .campus_display import format_route_report
from .events import apply_replan, plan_event
from .events_display import format_replan_report


def _tokens(text: str) -> list[str]:
    return [item for item in re.split(r"[\s,，、;；]+", text.strip()) if item]


def run_filter(courses: list | dict, students: list | dict,
               activities: list | dict, classrooms: list | dict) -> None:
    """詢問 F5 六項條件，顯示篩選報告；非法輸入顯示錯誤，不修改資料。"""
    print("\n--- F5 多條件課程篩選與可行性檢查 ---")
    sid = input("學號：").strip()
    desired = _tokens(input("希望修習課程（逗號或空白分隔，可留空）："))
    required = _tokens(input("必修課程（逗號或空白分隔，可留空）："))
    minimum = input("最低學分（預設 0）：").strip()
    maximum = input("最高學分（預設為學生上限）：").strip()
    blocked = _tokens(input("不可上課時段（如 2-3,5-a；星期五全天輸入 5-*）："))
    preferred = _tokens(input("偏好星期（如 1,2,3；留空不限）："))
    try:
        student_rows = students.get("records", []) if isinstance(students, dict) else students
        student = next((item for item in student_rows
                        if str(item.get("student_id", item.get("studentId", ""))).strip().upper() == sid.upper()), {})
        limit = student.get("credit_limit", student.get("maxCredits", 25))
        expanded = []
        for slot in blocked:
            if re.fullmatch(r"[1-7]-\*", slot):
                expanded.extend(f"{slot[0]}-{period}" for period in PERIODS)
            else:
                expanded.append(slot)
        criteria = FilterCriteria(desired, required, int(minimum or 0),
                                  int(maximum) if maximum else limit, expanded,
                                  [int(day) for day in preferred])
    except (ValueError, TypeError):
        print("[INVALID_VALUE] 學分與偏好星期必須輸入整數。")
        return
    print(format_filter_report(filterCourses(sid, criteria, courses, students, activities, classrooms)))


def show_load_report(report) -> None:
    """顯示五類檔案載入摘要與錯誤，檔案不完整時提示唯讀保護。"""
    print(report.format_text())
    if not report.safe_to_save:
        print("資料檔有錯誤，本次工作階段暫停修改與儲存；請確認報告與備份後重新啟動。")


def _read_search_options(data: SystemData):
    sid = input("學號：").strip().upper()
    desired = _tokens(input("候選選修課程（逗號或空白分隔，可留空）："))
    required = _tokens(input("必修課程（逗號或空白分隔，可留空）："))
    minimum = input("最低總學分（預設 0，包含已選）：").strip()
    maximum = input("最高總學分（預設學生上限）：").strip()
    blocked = _tokens(input("不可上課時段（如 2-3,5-a；星期五全天 5-*）："))
    days = _tokens(input("偏好星期（如 1,2,3；留空不限）："))
    preferred = _tokens(input("偏好課程（留空採候選選修清單）："))
    limit = input("顯示前幾組（預設 5；all 為全部）：").strip().lower()
    weight_text = _tokens(input("權重：到校天數,空堂,早八,跨度,偏好課程,偏好星期（預設 5,2,3,1,10,5）："))
    try:
        student = data.students.get(sid)
        credit_limit = record_dict(student)["credit_limit"] if student else 25
        forbidden = []
        for slot in blocked:
            forbidden.extend([f"{slot[0]}-{p}" for p in PERIODS]
                             if re.fullmatch(r"[1-7]-\*", slot) else [slot])
        criteria = FilterCriteria(desired, required, int(minimum or 0),
                                  int(maximum) if maximum else credit_limit,
                                  forbidden, [int(day) for day in days])
        if weight_text and len(weight_text) != 6:
            raise ValueError("權重須輸入六個數值")
        weights = ScoreWeights(*map(float, weight_text)) if weight_text else ScoreWeights()
        top_k = None if limit == "all" else int(limit or 5)
    except (ValueError, TypeError) as exc:
        print(f"[INVALID_VALUE] 輸入格式錯誤：{exc}")
        return
    return sid, criteria, dict(weights=weights, preferred_courses=preferred or None, top_k=top_k)


def _load_graph():
    """讀取 F9 校園地圖；失敗時顯示錯誤並回傳 None。"""
    loaded = load_campus_graph()
    if not loaded.ok:
        print("\n".join(f"[{e.code}] {e.message}" for e in loaded.errors))
    return loaded.data


def run_optimizer(data: SystemData, check_travel: bool = False) -> None:
    """收集 F7 條件與可調權重，顯示排名、課表及錯誤，不儲存資料。

    check_travel=True 時載入 F9 校園地圖，排除下課時間來不及走到下一棟的課表。
    """
    print("\n--- F7 最佳課表搜尋" + ("（含 F9 移動時間）" if check_travel else "") + " ---")
    graph = _load_graph() if check_travel else None
    if check_travel and graph is None:
        return
    options = _read_search_options(data)
    if options is None:
        return
    sid, criteria, keywords = options
    result = search_best_timetables(data, sid, criteria, campus_graph=graph,
                                     strict_travel=check_travel, **keywords)
    print(format_optimizer_report(result))


def run_route_query() -> None:
    """F9：輸入兩棟建築（或教室代號），顯示 BFS 與 Dijkstra 路徑，不儲存資料。"""
    graph = _load_graph()
    if graph is None:
        return
    print("\n--- F9 校園路徑查詢 ---")
    print("建築：" + "、".join(f"{code} {name}" for code, name in graph.buildings.items()))
    start = input("出發建築（如 EE 或 EE-101）：").strip().split("-")[0]
    goal = input("目的建築（如 GYM 或 GYM-101）：").strip().split("-")[0]
    print(format_route_report(graph, start, goal))


def run_search_comparison(data: SystemData, check_travel: bool = False) -> None:
    """以目前資料比較F8兩種搜尋，顯示結果但不存檔。

    check_travel=True 時載入 F9 校園地圖，兩種搜尋都排除移動時間不足的組合。
    """
    print("\n--- F8 搜尋演算法比較" + ("（含 F9 移動時間）" if check_travel else "") + " ---")
    graph = _load_graph() if check_travel else None
    if check_travel and graph is None:
        return
    options = _read_search_options(data)
    if options is None:
        return
    sid, criteria, keywords = options
    try:
        seconds = float(input("每種演算法上限秒數（預設60）：").strip() or 60)
    except ValueError:
        print("[INVALID_VALUE] 秒數須為正數。")
        return
    print(format_search_report(compare_searches(
        data, sid, criteria, time_limit=seconds, campus_graph=graph,
        strict_travel=check_travel, **keywords)))


def run_benchmark_cli(repetitions: int = 3, time_limit: float = 60,
                       report_dir: str = "test-results/f8") -> int:
    """執行獨立基準，儲存HTML/JSON並顯示實際完成狀態。"""
    result = run_benchmarks(repetitions=repetitions, time_limit=time_limit)
    print(format_search_report(result))
    if result.data is None:
        return 1
    saved = save_search_reports(search_report_json(result), search_report_html(result), report_dir)
    if saved.ok:
        print(f"報告已儲存：{report_dir}/f8-report.html、f8-results.json")
    else:
        print("\n".join(f"[{e.code}] {e.message}" for e in saved.errors))
    return 0 if result.ok and saved.ok else 1


def search_benchmark_main() -> int:
    """F8獨立基準命令列，參數錯誤或未完成時回傳非零結束碼。"""
    import argparse
    parser = argparse.ArgumentParser(description="F8 窮舉與回溯搜尋效能比較")
    parser.add_argument("--repetitions", type=int, default=3, help="每組重複次數，1至20")
    parser.add_argument("--time-limit", type=float, default=60, help="每種演算法的上限秒數")
    parser.add_argument("--report-dir", default="test-results/f8", help="HTML與JSON報告資料夾")
    args = parser.parse_args()
    return run_benchmark_cli(args.repetitions, args.time_limit, args.report_dir)


def v13_main() -> int:
    """v1.3 整合示範、效能實驗或互動入口；所有人機及檔案操作留在CLI／儲存層。"""
    import argparse
    from .integration_benchmark import create_integration_case, integration_rows, run_integration_benchmarks
    from .integration_display import format_integration_report, integration_report_csv, integration_report_html
    from .storage import load_all, save_integration_reports
    from .version import __version__
    parser=argparse.ArgumentParser(description='第13週 F7/F8/F9 整合版')
    parser.add_argument('--version',action='version',version=__version__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--demo',action='store_true')
    mode.add_argument('--benchmark',action='store_true')
    parser.add_argument('--repetitions',type=int,default=6)
    parser.add_argument('--time-limit',type=float,default=60)
    parser.add_argument('--report-dir',default='test-results/v13')
    parser.add_argument('--data-dir',default='data')
    args=parser.parse_args()
    if args.demo or args.benchmark:
        graph=_load_graph()
        if graph is None:return 1
        if args.demo:
            data,sid,criteria,preferred=create_integration_case(8)
            keywords=dict(preferred_courses=preferred,campus_graph=graph,strict_travel=True,top_k=3)
            best=search_best_timetables(data,sid,criteria,**keywords)
            compared=compare_searches(data,sid,criteria,**keywords)
            print(format_optimizer_report(best));print(format_search_report(compared))
            return 0 if best.ok and compared.ok else 1
        result=run_integration_benchmarks(graph,repetitions=args.repetitions,time_limit=args.time_limit)
        print(format_integration_report(result))
        if result.data is None:return 1
        result.data['summary']=integration_rows(result)
        saved=save_integration_reports(search_report_json(result),integration_report_html(result),
                                          integration_report_csv(result),args.report_dir)
        if not saved.ok:print('\n'.join(f'[{e.code}] {e.message}' for e in saved.errors))
        return 0 if result.ok and saved.ok else 1
    data,report=load_all(args.data_dir)
    show_load_report(report);run(data,args.data_dir,writable=report.safe_to_save)
    return 0


def show_initialization(result: Result) -> None:
    """顯示示範資料初始化結果，不隱藏覆寫保護錯誤。"""
    print(result.data if result.ok else "\n".join(f"[{error.code}] {error.message}" for error in result.errors))


def _read_mandatory_activity():
    activity = dict(activity_id=input('活動代號（如 EV011）：').strip(), name=input('活動名稱：').strip(),
                    date=input('日期（YYYY-MM-DD）：').strip(), start_time=input('開始時間（HH:MM）：').strip(),
                    end_time=input('結束時間（HH:MM）：').strip(),
                    recurrence=input('重複方式（once/weekly，預設 once）：').strip() or 'once',
                    room_id=input('配置教室：').strip())
    students = _tokens(input('必須參加的學號（逗號或空白分隔）：'))
    activity['expected_attendees'] = int(input('活動人數上限（預設 20）：').strip() or 20)
    activity['required_equipment'] = _tokens(input('需求設備（如 projector，留空不限）：'))
    activity['organizer'] = input('主辦人（預設系辦）：').strip() or '系辦'
    return dict(event_type='mandatory_activity', activity=activity, student_ids=students)


def _read_dynamic_event():
    print('1. 課程額滿需改選  2. 教師改時間  3. 教室停用  4. 新增必要活動')
    choice = input('事件類型：').strip()
    if choice == '1':
        return dict(event_type='course_full', course_code=input('已額滿的課程代號：').strip(),
                    student_ids=_tokens(input('尚未選上、需改選的學號：')))
    if choice == '2':
        return dict(event_type='course_time_change', course_code=input('改時間的課程代號：').strip(),
                    slots=_tokens(input('新的所有時段（如 2-3,2-4）：')))
    if choice == '3':
        return dict(event_type='room_unavailable', room_id=input('停用教室：').strip(),
                    slots=_tokens(input('停用時段（如 2-3；留空代表整間停用）：')))
    if choice == '4':
        return _read_mandatory_activity()
    raise ValueError('事件類型須選擇 1–4')


def _read_replan_criteria(data, event):
    custom = input('自訂個別學生條件？（y/N；預設維持原學分、必修並搜尋所有課程）：').strip().lower()
    if custom not in ('', 'n', 'y'):
        raise ValueError('請輸入 y 或 n')
    rules = {}
    while custom == 'y':
        sid = input('設定條件的學號（留空結束）：').strip().upper()
        if not sid:
            break
        if sid not in data.students:
            raise ValueError(f'學生 {sid} 不存在')
        student = record_dict(data.students[sid])
        minimum = sum(record_dict(data.courses[c])['credits'] for c in student['enrolled_courses'])
        target = str(event.get('course_code', '')).strip().upper()
        if event['event_type'] == 'course_full' and target in data.courses:
            minimum += record_dict(data.courses[target])['credits']
        desired = _tokens(input('可接受的替代選修（留空代表只有原課程）：'))
        required = _tokens(input('額外必修課程（原已選必修自動保留）：'))
        low = int(input(f'最低總學分（預設 {minimum}）：').strip() or minimum)
        high = int(input(f'最高總學分（預設 {student["credit_limit"]}）：').strip() or student['credit_limit'])
        blocked = _tokens(input('不可上課時段（如 2-3,5-a）：'))
        days = [int(d) for d in _tokens(input('偏好星期（留空不限）：'))]
        rules[sid] = FilterCriteria(desired, required, low, high, blocked, days)
    return rules or None


def run_events(data: SystemData, data_dir: str = 'data', writable: bool = True) -> None:
    """F10：先預覽並選擇方案，確認後才透過 F6 一次儲存；取消或錯誤不寫檔。"""
    print('\n--- F10 動態事件重新規劃 ---')
    loaded = load_campus_graph()
    if not loaded.ok:
        print('\n'.join(f'[{e.code}] {e.message}' for e in loaded.errors))
        return
    try:
        event = _read_dynamic_event()
        rules = _read_replan_criteria(data, event)
        result = plan_event(data, event, rules, campus_graph=loaded.data,
                            strict_travel=True, relocate_rooms=True)
        print(format_replan_report(result))
        if not result.ok:
            return
        if not writable:
            print('[SAVE_FAILED] 目前為唯讀模式，只提供預覽，拒絕修改與儲存。')
            return
        selection = input('確認套用方案編號（留空取消，不儲存）：').strip()
        if not selection:
            print('已取消；事件與選課資料未修改。')
            return
        operation = apply_replan(data, result.data, plan_index=int(selection) - 1)
        saved = commit_operation(data, operation, data_dir)
        print('事件、改選及選課歷程已儲存。' if saved.ok else '\n'.join(f'[{e.code}] {e.message}' for e in saved.errors))
    except (ValueError, TypeError) as exc:
        print(f'[INVALID_VALUE] {exc}')
    except (EOFError, KeyboardInterrupt):
        print('\n已取消；事件與選課資料未修改。')


def events_main() -> int:
    """F10 獨立入口；--demo 只使用記憶體示範，正式操作沿用 F6 五檔。"""
    import argparse
    from .event_demo import create_event_demo
    from .storage import load_all
    parser = argparse.ArgumentParser(description='F10 動態事件重新規劃')
    from .version import __version__
    parser.add_argument('--version', action='version', version=__version__)
    types = ['course_full', 'course_time_change', 'room_unavailable', 'mandatory_activity']
    parser.add_argument('--demo', choices=['all'] + types, help='獨立記憶體示範，不修改任何 JSON')
    parser.add_argument('--data-dir', default='data', help='F6 五類 JSON 資料夾')
    args = parser.parse_args()
    if args.demo:
        loaded = load_campus_graph()
        if not loaded.ok:
            print('\n'.join(f'[{e.code}] {e.message}' for e in loaded.errors))
            return 1
        success = True
        for name in types if args.demo == 'all' else [args.demo]:
            data, event, rules = create_event_demo(name)
            result = plan_event(data, event, rules, campus_graph=loaded.data,
                                strict_travel=True, relocate_rooms=True)
            print(format_replan_report(result) + '\n')
            success = success and result.ok
        print('示範結束；未讀取或修改正式選課資料。')
        return 0 if success else 1
    data, report = load_all(args.data_dir)
    show_load_report(report)
    run_events(data, args.data_dir, writable=report.safe_to_save)
    return 0


def commit_operation(data, operation: Result, data_dir: str) -> Result:
    """只在五檔儲存成功後更新目前工作階段，失敗時保留原記憶體資料。"""
    if not operation.ok:
        return operation
    saved = save_all(operation.data, data_dir)
    if saved.ok:
        data.__dict__.update(operation.data.__dict__)
    return saved


def _show_courses(data) -> None:
    for code, value in sorted(data.courses.items()):
        course = record_dict(value)
        count = sum(code in record_dict(student)["enrolled_courses"] for student in data.students.values())
        print(f"{code} {course['name']} {course['credits']}學分 {count}/{course['capacity']}人 {course['status']}")
    if not data.courses:
        print("目前沒有課程；可先使用 --init-demo --data-dir demo-data 建立獨立示範資料。")


def run(data, data_dir: str = "data", writable: bool = True) -> None:
    """F6 整合選單：每次成功修改自動儲存，檢查或錯誤操作不寫檔。"""
    actions = {"2": "add", "3": "drop", "4": "register", "7": "cancel_activity"}
    while True:
        print("\n--- v1.3 選課系統／F6 資料儲存 ---")
        print("1. 查詢課程  2. 加選  3. 退選  4. 報名活動  5. F5篩選")
        print("6. 資料摘要  7. 取消活動  8. 手動儲存  9. F7最佳課表搜尋  0. 離開")
        print("10. F8搜尋演算法比較  11. F8效能實驗（8/12/16門）")
        print("12. F9校園路徑查詢  13. F7最佳課表搜尋（含F9移動時間）")
        print("14. F10動態事件重新規劃（先預覽，再確認儲存）")
        print("15. F8搜尋演算法比較（含F9移動時間）")
        try:
            choice = input("請選擇操作：").strip()
            if choice == "0":
                return
            if choice == "1":
                _show_courses(data)
            elif choice == "5":
                views = legacy_views(data)
                run_filter(views["courses"], views["students"], views["activities"], views["classrooms"])
            elif choice == "6":
                print(f"課程 {len(data.courses)}、學生 {len(data.students)}、教室 {len(data.classrooms)}、活動 {len(data.activities)}、選課紀錄 {len(data.enrollment_log)}")
            elif choice == "9":
                run_optimizer(data)
            elif choice == "10":
                run_search_comparison(data)
            elif choice == "11":
                run_benchmark_cli()
            elif choice == "12":
                run_route_query()
            elif choice == "13":
                run_optimizer(data, check_travel=True)
            elif choice == "14":
                run_events(data, data_dir, writable=writable)
            elif choice == "15":
                run_search_comparison(data, check_travel=True)
            elif choice in actions or choice == "8":
                if not writable:
                    print("[SAVE_FAILED] 載入資料不完整，拒絕修改與儲存。")
                    continue
                if choice == "8":
                    result = save_all(data, data_dir)
                else:
                    sid = "" if choice == "7" else input("學號：").strip()
                    code = input("課程代號：" if choice in ("2", "3") else "活動代號：").strip()
                    result = commit_operation(data, apply_operation(data, actions[choice], sid, code), data_dir)
                if result.ok:
                    print("操作成功，已儲存五類資料。")
                else:
                    print("\n".join(f"[{error.code}] {error.message}" for error in result.errors))
            else:
                print("無效的選項。")
        except (EOFError, KeyboardInterrupt):
            print("\n離開系統；未提交的操作沒有儲存。")
            return


def _legacy_commit(filename, records, previous):
    from .storage import save_legacy_file
    result = save_legacy_file(filename, records)
    if not result.ok:
        records[:] = previous
        print("\n".join(f"[{error.code}] {error.message}" for error in result.errors))
    return result.ok


def run_legacy():
    from copy import deepcopy
    from f1_system import loadData, addCourse, deleteCourse, queryCourses, getEnrolledCount
    from f2_system import (
        checkEnrollment, enrollCourse, checkActivityParticipation, joinActivity,
        checkClassroomConflicts, formatResult, DAYS,
    )

    courses = loadData("courses.json")
    students = loadData("students.json")
    classrooms = loadData("classrooms.json")
    activities = loadData("activities.json")

    for records in (courses, students, classrooms, activities):
        for error in getattr(records, "load_errors", []):
            print(error)

    while True:
        previous_courses, previous_students = deepcopy(courses), deepcopy(students)
        print("\n--- 課程與學生資料管理 (F1)／多層次衝堂與選課檢查 (F2) ---")
        print("1. 新增課程")
        print("2. 刪除課程")
        print("3. 查詢課程")
        print("4. 列出所有學生")
        print("5. 檢查加選（不儲存）")
        print("6. 加選課程")
        print("7. 檢查活動（不儲存）")
        print("8. 參加活動")
        print("9. 檢查所有教室衝堂")
        print("10. 列出活動")
        print("11. 多條件課程篩選與可行性檢查 (F5)")
        print("12. 最佳課表搜尋 (F7)")
        print("13. 搜尋演算法比較 (F8)")
        print("14. 搜尋效能實驗 (F8，8/12/16門)")
        print("15. 校園路徑查詢 (F9)")
        print("16. 最佳課表搜尋＋移動時間 (F7+F9)")
        print("17. 搜尋演算法比較＋移動時間 (F8+F9)")
        print("0. 離開系統")

        choice = input("請選擇操作: ").strip()

        if choice in ("1", "2", "6", "8") and any(
            getattr(records, "load_errors", []) for records in (courses, students, classrooms, activities)
        ):
            print("[SAVE_FAILED] 資料載入失敗，本次拒絕修改與儲存；請修復資料後重新啟動。")
            continue

        if choice == "1":
            courseId = input("課程代號: ").strip()
            name = input("課程名稱: ").strip()

            # 防止學分輸入非數字時造成程式中斷。
            try:
                credits = int(input("學分: "))
                maxStudents = int(input("人數上限: "))
                day = int(input("星期 (1-7): "))
            except ValueError:
                print("錯誤：學分、人數上限及星期必須輸入整數。")
                continue

            isReqStr = input("是否必修 (y/n): ").strip().lower()
            if isReqStr not in ("y", "n"):
                print("錯誤：請輸入 y 或 n。")
                continue

            isReq = isReqStr == "y"
            teacher = input("授課教師: ").strip()
            room = input("教室代號: ").strip()
            period = input("節次 (1-9,a,b,c): ").strip().lower()

            newCourse = {
                "courseId": courseId,
                "name": name,
                "credits": credits,
                "isRequired": isReq,
                "teacher": teacher,
                "maxStudents": maxStudents,
                "roomId": room,
                "schedules": [{"day": day, "period": period}],
            }

            success, msg = addCourse(newCourse, courses, classrooms)
            print(msg)

            if success:
                _legacy_commit("courses.json", courses, previous_courses)

        elif choice == "2":
            courseId = input("輸入欲刪除的課程代號: ").strip()

            success, msg = deleteCourse(courseId, courses, students)
            print(msg)

            if success:
                _legacy_commit("courses.json", courses, previous_courses)

        elif choice == "3":
            print("直接按 Enter 略過該條件")

            qId = input("課程代號: ").strip() or None
            qTeacher = input("教師名稱: ").strip() or None
            qDay = input("星期: ").strip() or None

            qReqStr = input("是否必修 (y/n): ").strip().lower()

            if qReqStr == "y":
                qReq = True
            elif qReqStr == "n":
                qReq = False
            else:
                qReq = None

            qVacStr = (
                input("是否須有剩餘名額 (y/n，Enter 略過): ").strip().lower()
            )

            # 修正：n 代表只查詢額滿課程；Enter 才是不篩選。
            if qVacStr == "y":
                qVac = True
            elif qVacStr == "n":
                qVac = False
            else:
                qVac = None

            results = queryCourses(
                courses, students, qId, qTeacher, qDay, qReq, qVac
            )

            print(f"\n--- 查詢結果 (共 {len(results)} 筆) ---")

            for result in results:
                print(
                    f"[{result['courseId']}] {result['name']}\n"
                    f"{result['teacher']} "
                    f"(學分:{result['credits']}, "
                    f"上限:{result['maxStudents']})"
                )

                enrolled = getEnrolledCount(result["courseId"], students)
                remaining = result["maxStudents"] - enrolled

                print(
                    f"已選修人數：{enrolled}，"
                    f"剩餘名額：{remaining}"
                )

        elif choice == "4":
            print(f"\n--- 學生列表 (共 {len(students)} 筆) ---")

            for student in students:
                print(
                    f"{student['studentId']}\n"
                    f"{student['name']} "
                    f"({student['department']})"
                )

        elif choice in ("5", "6", "7", "8"):
            studentId = input("學號: ").strip()
            isCourse = choice in ("5", "6")
            targetId = input("課程代號: " if isCourse else "活動代號: ").strip()
            operation = {
                "5": checkEnrollment, "6": enrollCourse,
                "7": checkActivityParticipation, "8": joinActivity,
            }[choice]
            result = operation(studentId, targetId, courses, students, activities, classrooms)
            print(formatResult(result))
            if result["success"] and choice in ("6", "8"):
                if not _legacy_commit("students.json", students, previous_students):
                    continue
                print("加選成功，已儲存。" if isCourse else "活動報名成功，已儲存。")

        elif choice == "9":
            result = checkClassroomConflicts(courses, activities)
            for number, conflict in enumerate(result["conflicts"], 1):
                print(
                    f"衝突{number}：教室 {conflict['roomId']} "
                    f"星期{DAYS[conflict['day'] - 1]}第{conflict['period']}節\n"
                    f"{conflict['targetId']} {conflict['targetName']}／"
                    f"{conflict['otherId']} {conflict['otherName']}"
                )
            for message in result["errors"]:
                print(f"錯誤：{message}")
            if result["success"]:
                print("所有教室配置檢查通過。")

        elif choice == "10":
            for activity in activities:
                print(f"{activity['activityId']} {activity['name']}（教室 {activity.get('roomId', '未設定')}）")
            if not activities:
                print("尚無活動，請依 README 格式設定 activities.json。")

        elif choice == "11":
            from scheduler.cli import run_filter
            run_filter(courses, students, activities, classrooms)

        elif choice in ("12", "13"):
            from .adapters import system_data_from_records
            try:
                data = system_data_from_records(courses, students, activities, classrooms)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                print(f"[INVALID_VALUE] 資料無法載入：{exc}")
                continue
            (run_optimizer if choice == "12" else run_search_comparison)(data)

        elif choice == "14":
            run_benchmark_cli()

        elif choice == "15":
            run_route_query()

        elif choice == "16":
            from .adapters import system_data_from_records
            try:
                data = system_data_from_records(courses, students, activities, classrooms)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                print(f"[INVALID_VALUE] 資料無法載入：{exc}")
                continue
            run_optimizer(data, check_travel=True)

        elif choice == "17":
            from .adapters import system_data_from_records
            try:
                data = system_data_from_records(courses, students, activities, classrooms)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                print(f"[INVALID_VALUE] 資料無法載入：{exc}")
                continue
            run_search_comparison(data, check_travel=True)

        elif choice == "0":
            print("系統結束。")
            break

        else:
            print("無效的選項。")
