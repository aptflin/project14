"""F9 測試先行：校園 Graph、BFS／Dijkstra 最短路徑、移動時間可行性及 F7 整合。"""
import json
from pathlib import Path

import pytest

from scheduler.campus import (
    bfs_route, build_campus_graph, dijkstra_route, load_campus_graph,
)

GRAPH_FILE = Path(__file__).resolve().parent.parent / "scheduler" / "campus_graph.json"


@pytest.fixture
def graph():
    result = load_campus_graph()
    assert result.ok, result.errors
    return result.data


def floyd_warshall(records, unit=False):
    """獨立比對用：以 Floyd–Warshall 算出所有點對最短距離。"""
    ids = [item["building"] for item in records["buildings"]]
    inf = float("inf")
    dist = {a: {b: (0 if a == b else inf) for b in ids} for a in ids}
    for route in records["routes"]:
        cost = 1 if unit else route["minutes"]
        dist[route["from"]][route["to"]] = dist[route["to"]][route["from"]] = cost
    for k in ids:
        for i in ids:
            for j in ids:
                dist[i][j] = min(dist[i][j], dist[i][k] + dist[k][j])
    return dist


# ---------- 循環 1：Graph 資料與最短路徑 ----------

@pytest.mark.normal
def test_graph_file_has_enough_buildings_and_routes(graph):
    """T-F9-01 規格：至少 10 個建築物節點、15 條路線。"""
    assert len(graph.buildings) >= 10
    assert graph.route_count >= 15


@pytest.mark.normal
def test_dijkstra_finds_shortest_walking_time(graph):
    """T-F9-02 電機館到體育館最短 15 分鐘（規格範例的 15 分鐘）。"""
    result = dijkstra_route(graph, "EE", "GYM")
    assert result.ok
    assert result.data.path == ["EE", "ENG", "GYM"]
    assert result.data.minutes == 15
    assert result.data.hops == 2


@pytest.mark.normal
def test_bfs_fewest_routes_differs_from_dijkstra_shortest_time(graph):
    """T-F9-03 BFS 只看路線數，Dijkstra 看步行時間，兩者答案可不同。"""
    bfs = bfs_route(graph, "GATE", "DORM")
    fast = dijkstra_route(graph, "GATE", "DORM")
    assert bfs.data.path == ["GATE", "DORM"] and bfs.data.hops == 1 and bfs.data.minutes == 20
    assert fast.data.path == ["GATE", "ADM", "STU", "CAF", "DORM"] and fast.data.minutes == 17


@pytest.mark.normal
def test_all_pairs_match_independent_floyd_warshall(graph):
    """T-F9-04 所有點對結果與獨立的 Floyd–Warshall 一致。"""
    records = json.loads(GRAPH_FILE.read_text(encoding="utf-8"))
    by_time, by_hops = floyd_warshall(records), floyd_warshall(records, unit=True)
    for a in graph.buildings:
        for b in graph.buildings:
            assert dijkstra_route(graph, a, b).data.minutes == by_time[a][b]
            assert bfs_route(graph, a, b).data.hops == by_hops[a][b]


@pytest.mark.boundary
def test_same_building_and_case_insensitive(graph):
    """T-F9-05 同一棟為 0 分鐘；代號不分大小寫與前後空白。"""
    result = dijkstra_route(graph, " ee ", "EE")
    assert result.ok and result.data.path == ["EE"] and result.data.minutes == 0


@pytest.mark.boundary
def test_routes_are_two_way(graph):
    """T-F9-06 路線為雙向，反方向時間相同。"""
    there, back = dijkstra_route(graph, "EE", "GYM"), dijkstra_route(graph, "GYM", "EE")
    assert back.data.minutes == there.data.minutes
    assert back.data.path == list(reversed(there.data.path))


@pytest.mark.error
@pytest.mark.parametrize("route", [bfs_route, dijkstra_route])
def test_unknown_building(graph, route):
    """T-F9-07 未知建築回傳 UNKNOWN_BUILDING。"""
    result = route(graph, "EE", "MARS")
    assert not result.ok and result.errors[0].code == "UNKNOWN_BUILDING"


@pytest.mark.error
@pytest.mark.parametrize("route", [bfs_route, dijkstra_route])
def test_unreachable_building(route):
    """T-F9-08 兩區沒有路線相連時回傳 NO_ROUTE。"""
    records = {"buildings": [{"building": x, "name": x} for x in "ABC"],
               "routes": [{"from": "A", "to": "B", "minutes": 3}]}
    graph = build_campus_graph(records).data
    result = route(graph, "A", "C")
    assert not result.ok and result.errors[0].code == "NO_ROUTE"


@pytest.mark.error
@pytest.mark.parametrize("bad_route", [
    {"from": "A", "to": "Z", "minutes": 3},      # 端點不存在
    {"from": "A", "to": "B", "minutes": 0},      # 時間非正
    {"from": "A", "to": "B", "minutes": -2},
    {"from": "A", "to": "B", "minutes": True},   # 布林不是數字
    {"from": "A", "to": "A", "minutes": 3},      # 自己連自己
    {"from": "B", "to": "A", "minutes": 4},      # 與 A-B 重複
])
def test_invalid_graph_records(bad_route):
    """T-F9-09 Graph 資料不合法時回傳 INVALID_VALUE，不建立 Graph。"""
    records = {"buildings": [{"building": x, "name": x} for x in "AB"],
               "routes": [{"from": "A", "to": "B", "minutes": 3}, bad_route]}
    result = build_campus_graph(records)
    assert not result.ok and result.data is None
    assert result.errors[0].code == "INVALID_VALUE"


@pytest.mark.error
def test_duplicate_building_rejected():
    """T-F9-10 重複建築代號回傳 INVALID_VALUE。"""
    records = {"buildings": [{"building": "A", "name": "A"}, {"building": "a", "name": "A2"}],
               "routes": []}
    assert build_campus_graph(records).errors[0].code == "INVALID_VALUE"


# ---------- 循環 2：移動時間納入課表可行性與 F7 ----------

from scheduler.campus import building_of_room, travel_conflicts  # noqa: E402
from scheduler.models import Activity, Course, FilterCriteria, Occupancy, Student, SystemData  # noqa: E402
from scheduler.optimizer import search_best_timetables  # noqa: E402
from scheduler.optimizer_display import format_optimizer_report  # noqa: E402
from scheduler.timeslot import parse_slot  # noqa: E402


def occ(source_id, room, *slots, date=None, kind="course"):
    return Occupancy(kind, source_id, source_id, frozenset(parse_slot(s) for s in slots), date, room)


@pytest.mark.normal
def test_back_to_back_needs_15_minutes_but_break_is_10(graph):
    """T-F9-11 規格範例：下課只有 10 分鐘，最短要走 15 分鐘 → 不可行。"""
    errors = travel_conflicts([occ("CS101", "EE-101", "1-1"), occ("PE101", "GYM-101", "1-2")], {}, graph)
    assert [e.code for e in errors] == ["TRAVEL_TIME_EXCEEDED"]
    assert "15" in errors[0].message and "10" in errors[0].message
    assert errors[0].slots == [(1, 0), (1, 1)]


@pytest.mark.normal
def test_short_walk_is_fine(graph):
    """T-F9-12 電機館到科學館 4 分鐘，連堂可行。"""
    assert travel_conflicts([occ("A", "EE-101", "1-1"), occ("B", "SCI-201", "1-2")], {}, graph) == []


@pytest.mark.boundary
def test_one_free_period_gives_70_minutes(graph):
    """T-F9-13 中間空一節，有 70 分鐘可走，不算違規；順序顛倒也一樣判斷。"""
    assert travel_conflicts([occ("A", "EE-101", "1-1"), occ("B", "GYM-101", "1-3")], {}, graph) == []
    reverse = travel_conflicts([occ("B", "GYM-101", "1-1"), occ("A", "EE-101", "1-2")], {}, graph)
    assert [e.code for e in reverse] == ["TRAVEL_TIME_EXCEEDED"]


@pytest.mark.boundary
def test_same_building_other_day_or_unknown_room_skipped(graph):
    """T-F9-14 同棟、不同天、地點不明（舊資料 R101）都不判為違規。"""
    assert travel_conflicts([occ("A", "EE-101", "1-1"), occ("B", "EE-201", "1-2")], {}, graph) == []
    assert travel_conflicts([occ("A", "EE-101", "1-1"), occ("B", "GYM-101", "2-2")], {}, graph) == []
    assert travel_conflicts([occ("A", "R101", "1-1"), occ("B", "GYM-101", "1-2")], {}, graph) == []


@pytest.mark.boundary
def test_single_date_activities_follow_date_rule(graph):
    """T-F9-15 兩個不同日期的單次活動不相鄰；單次活動與每週課程同星期則要檢查。"""
    a = occ("EV1", "EE-101", "1-1", date="2026-12-07", kind="activity")
    b = occ("EV2", "GYM-101", "1-2", date="2026-12-14", kind="activity")
    assert travel_conflicts([a, b], {}, graph) == []
    weekly = occ("PE101", "GYM-101", "1-2")
    assert [e.code for e in travel_conflicts([a, weekly], {}, graph)] == ["TRAVEL_TIME_EXCEEDED"]


@pytest.mark.normal
def test_building_of_room_prefers_classroom_record():
    """T-F9-16 先用教室資料的 building，沒有才取代號前綴；都沒有回傳 None。"""
    rooms = {"X-1": {"room_id": "X-1", "building": "gym"}}
    assert building_of_room(rooms, "X-1") == "GYM"
    assert building_of_room(rooms, "EE-101") == "EE"
    assert building_of_room(rooms, "R101") is None
    assert building_of_room(rooms, None) is None


def travel_data():
    """CS101 在電機館 1-1；PE101（體育館 1-2）與 SC101（科學館 1-2）擇一。"""
    return SystemData(
        courses={
            "CS101": Course("CS101", "程式設計", 3, "required", "王老師", 10, "EE-101", ["1-1"]),
            "PE101": Course("PE101", "體育", 2, "elective", "林老師", 10, "GYM-101", ["1-2"]),
            "SC101": Course("SC101", "物理", 2, "elective", "陳老師", 10, "SCI-201", ["1-2"]),
        },
        students={"S001": Student("S001", "學生", "資工二", 25, ["CS101"])},
    )


@pytest.mark.normal
def test_f7_rejects_travel_infeasible_schedule_only_when_graph_given(graph):
    """T-F9-17 F7 加上 campus_graph 後排除走不到的組合；沒給 Graph 時結果與原本相同。"""
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    old = search_best_timetables(travel_data(), "S001", criteria, top_k=None)
    new = search_best_timetables(travel_data(), "S001", criteria, top_k=None, campus_graph=graph)
    assert sorted(o.added_courses for o in old.data.schedules) == [["PE101"], ["SC101"]]
    assert [o.added_courses for o in new.data.schedules] == [["SC101"]]
    assert new.data.travel_rejected == 1 and old.data.travel_rejected == 0
    assert "移動時間" in format_optimizer_report(new)


@pytest.mark.error
def test_f7_no_schedule_when_every_option_too_far(graph):
    """T-F9-18 唯一候選走不到時回傳 NO_FEASIBLE_TIMETABLE，並說明是移動時間。"""
    criteria = FilterCriteria(["PE101"], [], 5, 5)
    result = search_best_timetables(travel_data(), "S001", criteria, campus_graph=graph)
    assert not result.ok
    assert result.errors[0].code == "NO_FEASIBLE_TIMETABLE"
    assert "移動時間" in result.errors[0].message


@pytest.mark.error
def test_f7_reports_already_enrolled_travel_problem(graph):
    """T-F9-19 已選課程彼此就走不到時，直接回報 TRAVEL_TIME_EXCEEDED。"""
    data = travel_data()
    data.students["S001"].enrolled_courses = ["CS101", "PE101"]
    result = search_best_timetables(data, "S001", FilterCriteria([], [], 0, 25), campus_graph=graph)
    assert not result.ok and "TRAVEL_TIME_EXCEEDED" in [e.code for e in result.errors]


@pytest.mark.boundary
def test_f7_travel_check_does_not_change_data(graph):
    """T-F9-20 搜尋只提供建議，不修改學生選課資料。"""
    data = travel_data()
    data.activities["EV001"] = Activity("EV001", "社團", "2026-12-07", "08:10", "09:00",
                                        "weekly", "GYM-101", ["S001"])
    before = list(data.students["S001"].enrolled_courses)
    search_best_timetables(data, "S001", FilterCriteria(["SC101"], [], 0, 25), campus_graph=graph)
    assert data.students["S001"].enrolled_courses == before


# ---------- 循環 3：路徑查詢文字報告 ----------

from scheduler.campus_display import format_route_report  # noqa: E402


@pytest.mark.normal
def test_route_report_shows_both_algorithms(graph):
    """T-F9-21 文字報告同時列出 BFS 與 Dijkstra 的路徑、路線數與分鐘數。"""
    text = format_route_report(graph, "gate", "dorm")
    assert "BFS" in text and "Dijkstra" in text
    assert "校門 → 宿舍" in text and "20 分鐘" in text
    assert "校門 → 行政大樓 → 學生活動中心 → 學生餐廳 → 宿舍" in text and "17 分鐘" in text


@pytest.mark.error
def test_route_report_shows_error(graph):
    """T-F9-22 查不到建築時顯示錯誤代碼，不拋出例外。"""
    assert "[UNKNOWN_BUILDING]" in format_route_report(graph, "EE", "MARS")


# ---------- 循環 4：F8 兩種搜尋納入移動時間 ----------

from itertools import combinations  # noqa: E402

from scheduler import cli  # noqa: E402
from scheduler.search import compare_searches  # noqa: E402
from scheduler.search_display import format_search_report  # noqa: E402

PERIOD_ORDER = "123456789abc"


def mixed_campus_data():
    """八門選修分布在七棟建築，含衝堂、連堂走不到與空一節可走到的組合。"""
    rows = [("C1", "EE-101", ["1-1"]), ("C2", "GYM-101", ["1-2"]), ("C3", "SCI-201", ["1-2"]),
            ("C4", "DORM-101", ["1-4"]), ("C5", "LIB-101", ["2-1", "2-2"]), ("C6", "GYM-102", ["2-3"]),
            ("C7", "HUM-101", ["2-3"]), ("C8", "CAF-101", ["2-4"])]
    return SystemData(
        courses={code: Course(code, code, 2, "elective", "老師", 10, room, slots) for code, room, slots in rows},
        students={"S001": Student("S001", "學生", "資工二", 25)},
    )


def independent_solutions(data, minimum, maximum):
    """獨立比對用：不呼叫 F8／F9 服務，自行枚舉組合並以 Floyd–Warshall 檢查移動時間。"""
    dist = floyd_warshall(json.loads(GRAPH_FILE.read_text(encoding="utf-8")))
    found = set()
    for size in range(len(data.courses) + 1):
        for codes in combinations(sorted(data.courses), size):
            chosen = [data.courses[code] for code in codes]
            used = sorted((int(slot[0]), PERIOD_ORDER.index(slot[2]), course.room_id.split("-")[0])
                          for course in chosen for slot in course.slots)
            if len({item[:2] for item in used}) != len(used):
                continue
            if not minimum <= sum(course.credits for course in chosen) <= maximum:
                continue
            if any(a[0] == b[0] and dist[a[2]][b[2]] > 10 + 60 * (b[1] - a[1] - 1)
                   for a, b in zip(used, used[1:])):
                continue
            found.add(codes)
    return found


@pytest.mark.normal
def test_f8_rejects_travel_infeasible_schedule_only_when_graph_given(graph):
    """T-F9-23 F8 給 campus_graph 時兩種搜尋都排除走不到的組合；沒給時結果不變。"""
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    old = compare_searches(travel_data(), "S001", criteria)
    new = compare_searches(travel_data(), "S001", criteria, campus_graph=graph)
    assert old.data.exhaustive.solution_keys == {("CS101", "PE101"), ("CS101", "SC101")}
    assert old.data.exhaustive.travel_rejected == 0
    for run in (new.data.exhaustive, new.data.backtracking):
        assert run.solution_keys == {("CS101", "SC101")}
        assert run.travel_rejected == 1
    assert new.ok and new.data.equivalent


@pytest.mark.normal
@pytest.mark.parametrize("minimum,maximum", [(0, 25), (4, 6), (8, 8)])
def test_f8_matches_f7_and_independent_enumeration_with_travel(graph, minimum, maximum):
    """T-F9-24 含移動時間的窮舉、回溯、F7 與獨立枚舉四者解集合完全相同。"""
    data = mixed_campus_data()
    criteria = FilterCriteria(list(data.courses), [], minimum, maximum)
    expected = independent_solutions(data, minimum, maximum)
    compared = compare_searches(data, "S001", criteria, campus_graph=graph)
    best = search_best_timetables(data, "S001", criteria, top_k=None, campus_graph=graph)
    assert expected
    assert compared.data.exhaustive.solution_keys == expected
    assert compared.data.backtracking.solution_keys == expected
    assert {tuple(option.course_codes) for option in best.data.schedules} == expected


@pytest.mark.boundary
def test_f8_all_options_too_far_is_equal_empty_set(graph):
    """T-F9-25 唯一候選走不到時，兩種搜尋都得到空集合，仍算比較成功。"""
    result = compare_searches(travel_data(), "S001", FilterCriteria(["PE101"], [], 5, 5), campus_graph=graph)
    assert result.ok and result.data.equivalent
    assert result.data.exhaustive.solution_keys == result.data.backtracking.solution_keys == set()
    assert result.data.backtracking.travel_rejected == 1


@pytest.mark.error
def test_f8_reports_already_enrolled_travel_problem(graph):
    """T-F9-26 已選課程彼此就走不到時，F8 與 F7 一樣直接回報 TRAVEL_TIME_EXCEEDED。"""
    data = travel_data()
    data.students["S001"].enrolled_courses = ["CS101", "PE101"]
    result = compare_searches(data, "S001", FilterCriteria([], [], 0, 25), campus_graph=graph)
    assert not result.ok
    assert [error.code for error in result.errors] == ["TRAVEL_TIME_EXCEEDED"]


@pytest.mark.normal
def test_f8_report_shows_travel_check(graph):
    """T-F9-27 F8 報告標示是否檢查移動時間及排除組數。"""
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    old = format_search_report(compare_searches(travel_data(), "S001", criteria))
    new = format_search_report(compare_searches(travel_data(), "S001", criteria, campus_graph=graph))
    assert "移動時間檢查" not in old
    assert "移動時間檢查：已啟用，窮舉排除 1 組、回溯排除 1 組" in new


@pytest.mark.normal
def test_new_menu_compares_searches_with_travel(monkeypatch, capsys, tmp_path):
    """T-F9-28 新選單第 15 項執行含移動時間的 F8 比較，唯讀且不改資料。"""
    data = travel_data()
    answers = iter(["15", "S001", "PE101 SC101", "", "5", "5", "", "", "", "1", "", "60", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(cli, "save_all", lambda *_: pytest.fail("F8 比較不應儲存資料"))
    cli.run(data, str(tmp_path), writable=False)
    output = capsys.readouterr().out
    assert "移動時間檢查：已啟用" in output and "完整可行解集合：一致" in output
    assert data == travel_data() and not list(tmp_path.iterdir())


@pytest.mark.normal
def test_legacy_menu_compares_searches_with_travel(monkeypatch, capsys):
    """T-F9-29 舊選單第 17 項同樣可執行含移動時間的 F8 比較。"""
    import f1_system
    from scheduler.storage_bridge import legacy_views
    views = legacy_views(travel_data())
    monkeypatch.setattr(f1_system, "loadData", lambda path: views[path.removesuffix(".json")])
    answers = iter(["17", "S001", "PE101 SC101", "", "5", "5", "", "", "", "1", "", "60", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    cli.run_legacy()
    assert "移動時間檢查：已啟用" in capsys.readouterr().out


# ---------- 循環 5：明確列出無法判斷地點、沒有檢查移動時間的課程 ----------

def unknown_room_data():
    """CS101 在電機館；PE101 的教室 R101 沒有建築資訊；SC101 在科學館。"""
    data = travel_data()
    data.courses["PE101"].room_id = "R101"
    return data


@pytest.mark.boundary
def test_f7_report_lists_courses_without_known_building(graph):
    """T-F9-30 啟用移動時間檢查時，F7 報告列出教室地點不明、實際沒檢查到的課程。"""
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    result = search_best_timetables(unknown_room_data(), "S001", criteria, campus_graph=graph)
    assert "教室地點不明，未檢查移動時間：PE101（R101）" in format_optimizer_report(result)


@pytest.mark.boundary
def test_f8_report_lists_courses_without_known_building(graph):
    """T-F9-31 F8 比較報告同樣列出沒有檢查到移動時間的課程。"""
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    result = compare_searches(unknown_room_data(), "S001", criteria, campus_graph=graph)
    assert "教室地點不明，未檢查移動時間：PE101（R101）" in format_search_report(result)


@pytest.mark.boundary
def test_unchecked_list_covers_enrolled_activity_and_unknown_building(graph):
    """T-F9-32 已選課程、未配置教室的活動及地圖上沒有的建築都要列出，依代號排序不重複。"""
    data = unknown_room_data()
    data.courses["CS101"].room_id = "MARS-101"
    data.activities["EV001"] = Activity("EV001", "社團", "2026-12-08", "08:10", "10:00",
                                        "weekly", None, ["S001"])
    result = search_best_timetables(data, "S001", FilterCriteria(["PE101", "SC101"], [], 0, 25),
                                    campus_graph=graph)
    assert result.ok
    assert result.data.travel_unchecked == ["CS101（MARS-101）", "EV001（未配置教室）", "PE101（R101）"]


@pytest.mark.normal
def test_no_unchecked_notice_when_all_known_or_not_enabled(graph):
    """T-F9-33 地點都已知，或沒有啟用移動時間檢查時，不顯示這項提示。"""
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    known = search_best_timetables(travel_data(), "S001", criteria, campus_graph=graph)
    disabled = search_best_timetables(unknown_room_data(), "S001", criteria)
    assert known.data.travel_unchecked == disabled.data.travel_unchecked == []
    assert "未檢查移動時間" not in format_optimizer_report(known)
    assert "未檢查移動時間" not in format_optimizer_report(disabled)


@pytest.mark.normal
def test_classroom_building_record_makes_course_checkable(graph):
    """T-F9-34 教室資料補上 building 後就能檢查：R101 在體育館時 PE101 被排除，且不再列入提示。"""
    data = unknown_room_data()
    data.classrooms["R101"] = {"room_id": "R101", "name": "R101", "building": "GYM", "capacity": 40,
                               "equipment": [], "unavailable_slots": [], "status": "active"}
    criteria = FilterCriteria(["PE101", "SC101"], [], 5, 5)
    best = search_best_timetables(data, "S001", criteria, campus_graph=graph)
    compared = compare_searches(data, "S001", criteria, campus_graph=graph)
    assert best.data.travel_unchecked == []
    assert [option.added_courses for option in best.data.schedules] == [["SC101"]]
    assert compared.data.backtracking.solution_keys == {("CS101", "SC101")}


@pytest.mark.error
def test_enrolled_travel_problem_uses_classroom_building_record(graph):
    """T-F9-35 已選課程的建築只記在教室資料時，F7、F8 仍要回報 TRAVEL_TIME_EXCEEDED。"""
    data = unknown_room_data()
    data.classrooms["R101"] = {"room_id": "R101", "name": "R101", "building": "GYM", "capacity": 40,
                               "equipment": [], "unavailable_slots": [], "status": "active"}
    data.students["S001"].enrolled_courses = ["CS101", "PE101"]
    criteria = FilterCriteria([], [], 0, 25)
    for service in (search_best_timetables, compare_searches):
        result = service(data, "S001", criteria, campus_graph=graph)
        assert [error.code for error in result.errors] == ["TRAVEL_TIME_EXCEEDED"]
