"""F9 校園移動路徑規劃：建築物為節點、步行路線為邊；BFS 與 Dijkstra。"""
from collections import deque
from dataclasses import dataclass
import heapq
import json
from pathlib import Path

from .result import ErrorItem, Result
from .timeslot import DAYS, PERIODS

DEFAULT_GRAPH_FILE = Path(__file__).resolve().parent / "campus_graph.json"


@dataclass(frozen=True)
class CampusGraph:
    buildings: dict    # 建築代號 -> 名稱
    neighbors: dict    # 建築代號 -> {相鄰建築代號: 步行分鐘}

    @property
    def route_count(self) -> int:
        return sum(len(items) for items in self.neighbors.values()) // 2


@dataclass(frozen=True)
class RoutePlan:
    algorithm: str
    path: list
    minutes: int
    hops: int


def travel_parameter_errors(graph: CampusGraph | None, strict: bool) -> list[ErrorItem]:
    """F7/F8 共用移動檢查參數；不合法回傳 INVALID_VALUE。"""
    if type(strict) is not bool or (graph is not None and not isinstance(graph, CampusGraph)):
        return [ErrorItem('INVALID_VALUE', '校園地圖須為 CampusGraph，嚴格檢查須為布林值')]
    if strict and graph is None:
        return [ErrorItem('INVALID_VALUE', '嚴格移動檢查必須提供校園地圖')]
    return []


def _graph_structure_errors(records: object) -> list[ErrorItem]:
    """驗證 JSON 結構，避免在正式語意檢查前發生 AttributeError／TypeError。"""
    if not isinstance(records, dict):
        return [ErrorItem("INVALID_VALUE", "地圖最外層須為物件")]
    for field in ("buildings", "routes"):
        values = records.get(field, [])
        if not isinstance(values, list) or any(not isinstance(item, dict) for item in values):
            return [ErrorItem("INVALID_VALUE", f"{field} 須為物件清單")]
    for item in records.get("buildings", []):
        if not isinstance(item.get("building"), str):
            return [ErrorItem("INVALID_VALUE", "建築代號須為字串")]
        if "name" in item and (not isinstance(item["name"], str) or not item["name"].strip()):
            return [ErrorItem("INVALID_VALUE", "建築名稱須為非空字串")]
    for route in records.get("routes", []):
        if any(not isinstance(route.get(field), str) for field in ("from", "to")):
            return [ErrorItem("INVALID_VALUE", "路線端點須為字串")]
    return []


def build_campus_graph(records: dict) -> Result:
    """由 {"buildings": [...], "routes": [...]} 建立 Graph；不合法回傳 INVALID_VALUE。"""
    errors = _graph_structure_errors(records)
    if errors:
        return Result(False, errors=errors)
    buildings = {}
    for item in records.get("buildings", []):
        code = str(item.get("building", "")).strip().upper()
        if not code or code in buildings:
            return Result(False, errors=[ErrorItem("INVALID_VALUE", f"建築代號 {code!r} 空白或重複")])
        buildings[code] = str(item.get("name", code))
    neighbors = {code: {} for code in buildings}
    for route in records.get("routes", []):
        a = str(route.get("from", "")).strip().upper()
        b = str(route.get("to", "")).strip().upper()
        minutes = route.get("minutes")
        if a not in buildings or b not in buildings:
            return Result(False, errors=[ErrorItem("INVALID_VALUE", f"路線 {a}-{b} 的建築不存在")])
        if a == b:
            return Result(False, errors=[ErrorItem("INVALID_VALUE", f"路線 {a}-{b} 不能連到自己")])
        if type(minutes) is not int or minutes <= 0:
            return Result(False, errors=[ErrorItem("INVALID_VALUE", f"路線 {a}-{b} 的分鐘數須為正整數")])
        if b in neighbors[a]:
            return Result(False, errors=[ErrorItem("INVALID_VALUE", f"路線 {a}-{b} 重複")])
        neighbors[a][b] = minutes
        neighbors[b][a] = minutes
    return Result(True, CampusGraph(buildings, neighbors))


def load_campus_graph(path=None) -> Result:
    """讀取校園 Graph JSON；預設為 scheduler/campus_graph.json。"""
    try:
        text = Path(path or DEFAULT_GRAPH_FILE).read_text(encoding="utf-8")
        records = json.loads(text)
    except (OSError, ValueError) as exc:
        return Result(False, errors=[ErrorItem("INVALID_VALUE", f"校園地圖無法讀取：{exc}")])
    return build_campus_graph(records)


def _unknown_buildings(graph: CampusGraph, start: str, goal: str) -> list:
    """起點或終點不在地圖上時回傳 UNKNOWN_BUILDING。"""
    return [ErrorItem("UNKNOWN_BUILDING", f"找不到建築 {code}")
            for code in dict.fromkeys((start, goal)) if code not in graph.buildings]


def _rebuild_path(previous: dict, goal: str) -> list:
    """沿著 previous（每個點是從哪裡走來的）倒推回起點。"""
    path = [goal]
    while previous[path[-1]] is not None:
        path.append(previous[path[-1]])
    path.reverse()
    return path


def bfs_route(graph: CampusGraph, start: str, goal: str) -> Result:
    """BFS：找經過路線數最少的路徑（每條路線成本視為相同）。"""
    start, goal = start.strip().upper(), goal.strip().upper()
    errors = _unknown_buildings(graph, start, goal)
    if errors:
        return Result(False, errors=errors)
    previous = {start: None}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        if current == goal:
            break
        for nxt in sorted(graph.neighbors[current]):
            if nxt not in previous:
                previous[nxt] = current
                queue.append(nxt)
    if goal not in previous:
        return Result(False, errors=[ErrorItem("NO_ROUTE", f"{start} 與 {goal} 之間沒有路線")])
    path = _rebuild_path(previous, goal)
    minutes = sum(graph.neighbors[a][b] for a, b in zip(path, path[1:]))
    return Result(True, RoutePlan("BFS", path, minutes, len(path) - 1))


def dijkstra_route(graph: CampusGraph, start: str, goal: str) -> Result:
    """Dijkstra：找步行分鐘數最少的路徑。"""
    start, goal = start.strip().upper(), goal.strip().upper()
    errors = _unknown_buildings(graph, start, goal)
    if errors:
        return Result(False, errors=errors)
    best = {start: 0}
    previous = {start: None}
    heap = [(0, start)]
    while heap:
        minutes, current = heapq.heappop(heap)
        if current == goal:
            break
        if minutes > best[current]:
            continue
        for nxt, cost in sorted(graph.neighbors[current].items()):
            if minutes + cost < best.get(nxt, float("inf")):
                best[nxt] = minutes + cost
                previous[nxt] = current
                heapq.heappush(heap, (minutes + cost, nxt))
    if goal not in previous:
        return Result(False, errors=[ErrorItem("NO_ROUTE", f"{start} 與 {goal} 之間沒有路線")])
    path = _rebuild_path(previous, goal)
    return Result(True, RoutePlan("Dijkstra", path, best[goal], len(path) - 1))


# ---------- 移動時間納入課表可行性 ----------
# 節次 i 為 (8+i):10–(9+i):00，所以連堂之間只有 10 分鐘下課；
# 中間每空一節，多出 50 分鐘上課 + 10 分鐘下課 = 60 分鐘。
BREAK_MINUTES = 10
EMPTY_PERIOD_MINUTES = 60


def building_of_room(classrooms: dict, room_id) -> str | None:
    """教室所屬建築：先看教室資料的 building，沒有就取代號「-」前面；都沒有回傳 None。"""
    if not room_id:
        return None
    record = classrooms.get(room_id) or {}
    building = record.get("building") if isinstance(record, dict) else getattr(record, "building", None)
    if building:
        return str(building).strip().upper()
    if "-" in room_id:
        return room_id.split("-")[0].strip().upper()
    return None


def unchecked_travel_items(occupancies: list, classrooms: dict, graph: CampusGraph) -> list:
    """列出無法判斷所在建築、因此不會檢查移動時間的課程與活動，依代號排序且不重複。"""
    return sorted({f"{item.source_id}（{item.room_id or '未配置教室'}）" for item in occupancies
                   if building_of_room(classrooms, item.room_id) not in graph.buildings})


def travel_conflicts(occupancies: list, classrooms: dict, graph: CampusGraph) -> list:
    """檢查同一天前後相鄰的兩個占用，下課時間是否夠走到下一棟；回傳 TRAVEL_TIME_EXCEEDED。

    單次活動（有 date）只和每週課程及同日期的活動比較。地點不明或不在地圖上的占用略過。
    """
    errors, seen = [], set()
    dates = sorted({item.date for item in occupancies if item.date})
    for date in [None] + dates:
        items = [item for item in occupancies if item.date is None or item.date == date]
        for day in range(1, 8):
            entries = sorted((period, item.source_type, item.source_id, item)
                             for item in items for d, period in item.slots if d == day)
            for (p1, _, _, a), (p2, _, _, b) in zip(entries, entries[1:]):
                key = (day, p1, p2, a.source_type, a.source_id, b.source_type, b.source_id)
                if a is b or p1 == p2 or key in seen:
                    continue
                seen.add(key)
                error = _travel_error(day, p1, a, p2, b, classrooms, graph)
                if error:
                    errors.append(error)
    return errors


def _travel_error(day, p1, a, p2, b, classrooms, graph):
    """a 在第 p1 節結束、b 在第 p2 節開始；走不到回傳 ErrorItem，否則回傳 None。"""
    from_building = building_of_room(classrooms, a.room_id)
    to_building = building_of_room(classrooms, b.room_id)
    if (from_building is None or to_building is None or from_building == to_building
            or from_building not in graph.buildings or to_building not in graph.buildings):
        return None
    available = BREAK_MINUTES + EMPTY_PERIOD_MINUTES * (p2 - p1 - 1)
    route = dijkstra_route(graph, from_building, to_building)
    if route.ok and route.data.minutes <= available:
        return None
    walk = f"最短步行 {route.data.minutes} 分鐘" if route.ok else "兩棟之間沒有路線"
    return ErrorItem(
        "TRAVEL_TIME_EXCEEDED",
        f"星期{DAYS[day - 1]}第 {PERIODS[p1]} 節 {a.source_id}（{graph.buildings[from_building]}）"
        f"到第 {PERIODS[p2]} 節 {b.source_id}（{graph.buildings[to_building]}）{walk}，"
        f"但只有 {available} 分鐘",
        [(day, p1), (day, p2)], b.source_id)
