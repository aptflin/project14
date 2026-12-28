"""F9 路徑查詢與移動時間提示文字；只產生字串，不執行輸入輸出。"""
from .campus import CampusGraph, bfs_route, dijkstra_route


def unchecked_notice(items: list) -> list:
    """F7／F8 報告共用：有地點不明的項目時回傳一行提示，否則回傳空清單。"""
    return ["教室地點不明，未檢查移動時間：" + "、".join(items)] if items else []


def format_route_report(graph: CampusGraph, start: str, goal: str) -> str:
    """同時用 BFS（路線數最少）與 Dijkstra（時間最短）查詢並排版。"""
    lines = [f"--- F9 校園路徑：{start.strip().upper()} → {goal.strip().upper()} ---"]
    for title, route in (("BFS（經過路線最少）", bfs_route), ("Dijkstra（步行時間最短）", dijkstra_route)):
        result = route(graph, start, goal)
        if not result.ok:
            lines.append(f"{title}：" + "；".join(f"[{e.code}] {e.message}" for e in result.errors))
            continue
        plan = result.data
        names = " → ".join(graph.buildings[code] for code in plan.path)
        lines.append(f"{title}：{names}　共 {plan.hops} 段路線、{plan.minutes} 分鐘")
    return "\n".join(lines)
