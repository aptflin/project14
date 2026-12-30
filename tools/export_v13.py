"""Export an isolated F1-F9 week13 release from a committed tree; never copy local enrollment edits."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def without_nodes(source, names):
    tree=ast.parse(source);lines=source.splitlines(keepends=True);remove=set()
    for node in tree.body:
        if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in names:
            start=min([node.lineno]+[d.lineno for d in node.decorator_list])
            remove.update(range(start-1,node.end_lineno))
    return ''.join(line for i,line in enumerate(lines) if i not in remove)


def transform(name, content):
    text=content.decode('utf-8')
    if name=='scheduler/cli.py':
        text=without_nodes(text,{'_read_mandatory_activity','_read_dynamic_event','_read_replan_criteria','run_events','events_main'})
        text=''.join(line for line in text.splitlines(keepends=True)
                     if not line.startswith(('from .events import','from .events_display import'))
                     and '14. F10動態事件重新規劃' not in line)
        text=text.replace('            elif choice == "14":\n                run_events(data, data_dir, writable=writable)\n','')
        text=text.replace('F1–F10 命令列','F1–F9 命令列')
    elif name=='scheduler/models.py':
        text=without_nodes(text,{'DynamicEvent','StudentReplan','ScheduleChange','ReplanOption','ReplanReport'})
    elif name=='scheduler/search.py':
        text=without_nodes(text,{'search_backtracking'})
    return text.encode('utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--revision',default='74fbf09ed58024b08c7ec989153b2e06c44b27ac',
                        help='歷史v1.3來源；預設固定已驗證的第13週提交，避免混入後續功能')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];out=Path(args.out_dir).resolve()
    if out==root or root.is_relative_to(out) or (out.exists() and any(out.iterdir())):
        raise SystemExit('輸出目錄須為獨立且空的資料夾')
    out.mkdir(parents=True,exist_ok=True)
    git=lambda *args:subprocess.check_output(['git',*args],cwd=root)
    sha=git('rev-parse',args.revision+'^{commit}').decode().strip()
    names=[n for n in git('ls-tree','-r','-z','--name-only',sha).decode('utf-8').split('\0') if n]
    excluded=[];transformed=[]
    for name in names:
        if (name.startswith(('docs/f10','scheduler/event','test-results/','.test-deps/')) or
            name in {'f10_system.py','scheduler/replanning.py','tests/test_f10_events.py'}):
            excluded.append(name);continue
        content=git('show',sha+':'+name)
        if name in {'scheduler/cli.py','scheduler/models.py','scheduler/search.py'}:
            content=transform(name,content);transformed.append(name)
        target=out/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
    # Replace the historical README with the scoped week13 instructions; source history stays in Git.
    (out/'README.md').write_text('''# project14 系統 v1.3.0：第13週 F7/F8/F9 整合

此交付包是F1-F9的獨立週次快照；程式、測試與資料都可在本資料夾重現。

```powershell
python -m pip install -r requirements.txt
python main.py --version
python main.py --data-dir data
python v13_system.py --demo
python v13_system.py --benchmark --repetitions 6 --time-limit 60
python -B -X utf8 run_tests.py
```

主選單13是含移動時間的F7搜尋，15是含移動時間的F8比較。兩者嚴格檢查所有輸入地點；
地點缺漏時先補教室building。API的strict_travel=False保留舊版提示模式。
data/含20課程、15學生、5教室、10活動的獨立示範資料；未複製個人加退選修改。
JSON/HTML/CSV效能報告預設輸出test-results/v13。規則及測試說明見docs/v13.md。
RELEASE_MANIFEST.json記錄來源提交、交付範圍及逐檔雜湊；本快照沒有Git中繼資料。
''',encoding='utf-8')
    sys.path.insert(0,str(root))
    from scheduler.storage import initialize_demo
    result=initialize_demo(str(out/'data'))
    if not result.ok:raise RuntimeError([e.message for e in result.errors])
    records=[dict(path=p.relative_to(out).as_posix(),bytes=p.stat().st_size,
                  sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(out.rglob('*')) if p.is_file()]
    manifest=dict(version='1.3.0',profile='week13 F1-F9',source_commit=sha,
                  excluded=excluded,transformed=transformed,local_student_edits_included=False,files=records)
    (out/'RELEASE_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(path=str(out),version='1.3.0',source_commit=sha,files=len(records)),ensure_ascii=False))


if __name__=='__main__':main()
