"""本次 F9 Code Review 新增的結構驗證案例；非原作者既有 TDD。"""
from copy import deepcopy
import json

import pytest

from scheduler.campus import build_campus_graph, load_campus_graph

BAD = [
    pytest.param([], id='root-list'),
    pytest.param(None, id='root-null'),
    pytest.param(42, id='root-number'),
    pytest.param('bad', id='root-string'),
    pytest.param({'buildings': None, 'routes': []}, id='buildings-null'),
    pytest.param({'buildings': {}, 'routes': []}, id='buildings-object'),
    pytest.param({'buildings': [None], 'routes': []}, id='null-building-record'),
    pytest.param({'buildings': ['EE'], 'routes': []}, id='string-building-record'),
    pytest.param({'buildings': [{'building': ['EE']}], 'routes': []}, id='list-building-id'),
    pytest.param({'buildings': [{'building': 'EE', 'name': []}], 'routes': []}, id='list-building-name'),
    pytest.param({'buildings': [{'building': 'EE'}], 'routes': None}, id='routes-null'),
    pytest.param({'buildings': [{'building': 'EE'}], 'routes': [None]}, id='null-route-record'),
]


@pytest.mark.error
@pytest.mark.parametrize('records', BAD)
def test_build_rejects_invalid_graph_structure(records):
    """R-F9-01 結構不合法應回傳 INVALID_VALUE，不拋出未捕捉例外。"""
    before=deepcopy(records)
    result=build_campus_graph(records)
    assert not result.ok and result.data is None
    assert result.errors[0].code == 'INVALID_VALUE'
    assert records == before


@pytest.mark.error
@pytest.mark.parametrize('records', BAD)
def test_load_valid_json_with_invalid_structure_returns_result(records, tmp_path):
    """R-F9-02 JSON 語法正確但結構錯誤時，讀檔入口也應安全拒絕。"""
    path=tmp_path/'campus.json'
    path.write_text(json.dumps(records),encoding='utf-8')
    original=path.read_bytes()
    result=load_campus_graph(path)
    assert not result.ok and result.errors[0].code == 'INVALID_VALUE'
    assert path.read_bytes() == original


@pytest.mark.normal
@pytest.mark.parametrize('reader', ['build','load'])
def test_valid_graph_remains_usable(reader, tmp_path):
    """R-F9-03 加入結構驗證後，合法地圖與最短路徑仍可用。"""
    from scheduler.campus import bfs_route, dijkstra_route
    records={'buildings':[{'building':'EE','name':'電機館'},{'building':'SCI','name':'科學館'}],
             'routes':[{'from':'EE','to':'SCI','minutes':4}]}
    if reader == 'load':
        path=tmp_path/'valid.json'
        path.write_text(json.dumps(records),encoding='utf-8')
        result=load_campus_graph(path)
    else:
        result=build_campus_graph(records)
    assert result.ok
    assert bfs_route(result.data,'EE','SCI').data.minutes == 4
    assert dijkstra_route(result.data,'SCI','EE').data.path == ['SCI','EE']
