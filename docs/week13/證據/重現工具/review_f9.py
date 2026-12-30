"""Reproduce the focused F9 review without Git or private local data."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--system-dir',type=Path,default=Path(__file__).resolve().parents[2]/'系統_v1.3')
    p.add_argument('--report-dir',type=Path,default=Path('test-results/f9-review'))
    args=p.parse_args()
    sys.path.insert(0,str(args.system_dir.resolve()))
    from scheduler import campus
    from scheduler.integration_benchmark import create_integration_case
    from scheduler.search import compare_searches
    loaded=campus.load_campus_graph()
    if not loaded.ok:raise RuntimeError(loaded.errors)
    graph=loaded.data
    distance={a:{b:0 if a==b else graph.neighbors[a].get(b,float('inf')) for b in graph.buildings} for a in graph.buildings}
    for k in distance:
        for a in distance:
            for b in distance:
                distance[a][b]=min(distance[a][b],distance[a][k]+distance[k][b])
    pairs=[];bfs_larger=[]
    for a in graph.buildings:
        for b in graph.buildings:
            result=campus.dijkstra_route(graph,a,b)
            assert result.ok and result.data.minutes==distance[a][b]
            assert result.data.path[0]==a and result.data.path[-1]==b
            assert result.data.minutes==sum(graph.neighbors[x][y] for x,y in zip(result.data.path,result.data.path[1:]))
            pairs.append({'from':a,'to':b,'minutes':result.data.minutes,'path':result.data.path})
            bfs=campus.bfs_route(graph,a,b)
            assert bfs.ok
            if bfs.data.minutes>result.data.minutes:bfs_larger.append([a,b,bfs.data.minutes,result.data.minutes])
    data,sid,rules,preferred=create_integration_case(16)
    calls=Counter();original=campus.dijkstra_route
    def counted(g,a,b):
        calls[(a,b)]+=1
        return original(g,a,b)
    campus.dijkstra_route=counted
    try:
        result=compare_searches(data,sid,rules,preferred_courses=preferred,top_k=None,campus_graph=graph,strict_travel=True)
    finally:
        campus.dijkstra_route=original
    assert result.ok and result.data.equivalent and len(result.data.exhaustive.solution_keys)==231
    report={'ordered_pairs':len(pairs),'all_pairs_passed':True,'pairs':pairs,
            'bfs_larger_cost_pairs':bfs_larger,'instrumented_dijkstra_calls':sum(calls.values()),
            'distinct_ordered_pairs':len(calls),'solutions_per_algorithm':231,
            'included_in_formal_benchmark':False,
            'calls_by_pair':[{'from':a,'to':b,'calls':n} for (a,b),n in sorted(calls.items())]}
    args.report_dir.mkdir(parents=True,exist_ok=True)
    (args.report_dir/'f9-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(f'F9 Review: {len(pairs)} ordered pairs passed; {sum(calls.values())} calls, {len(calls)} distinct pairs; 231 solutions per algorithm.')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
