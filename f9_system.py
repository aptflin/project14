"""F9 校園路徑查詢入口：python f9_system.py EE GYM。"""
import sys

from scheduler.campus import load_campus_graph
from scheduler.campus_display import format_route_report


def main(argv: list[str]) -> int:
    loaded = load_campus_graph()
    if not loaded.ok:
        print("\n".join(f"[{e.code}] {e.message}" for e in loaded.errors))
        return 1
    graph = loaded.data
    if len(argv) != 2:
        print("用法：python f9_system.py 出發建築 目的建築（例如 EE GYM）")
        print("建築：" + "、".join(f"{code} {name}" for code, name in graph.buildings.items()))
        return 1
    print(format_route_report(graph, argv[0], argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
