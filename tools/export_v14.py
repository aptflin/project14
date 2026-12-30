"""從已提交Git內容匯出獨立v1.4，不複製本機未提交選課資料。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--revision',default='HEAD')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];out=Path(args.out_dir).resolve()
    if out==root or root.is_relative_to(out) or out.is_relative_to(root) or (out.exists() and any(out.iterdir())):
        raise SystemExit('輸出須為專案外的獨立空資料夾')
    git=lambda *a:subprocess.check_output(['git',*a],cwd=root)
    sha=git('rev-parse',args.revision+'^{commit}').decode().strip()
    names=[n for n in git('ls-tree','-r','-z','--name-only',sha).decode('utf8').split('\0') if n]
    out.mkdir(parents=True,exist_ok=True);excluded=[]
    for name in names:
        if name.startswith(('docs/week13/','test-results/','.test-deps/')) or name.endswith(('.zip','.docx')):
            excluded.append(name);continue
        destination=out/name;destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_bytes(git('show',sha+':'+name))
    (out/'README.md').write_text('''# project14 系統v1.4.0：F10動態事件重新規劃

此為F1–F10目前實作的獨立快照。四事件為課程額滿、課程改時、教室停用、新增必要活動。
正式入口預設啟用教室重新配置及嚴格F9移動檢查。課表以最少退課、最少加退、最少搬教室及F7偏好排序。

```powershell
python -m pip install -r requirements.txt
python main.py --version
python v14_system.py --demo all
python main.py --data-dir data
python -B -X utf8 run_tests.py
```

主選單14為F10；或執行python v14_system.py --data-dir data。預覽後才選擇方案儲存，Enter取消。
data/提供20課程、15學生、5教室與10活動示範資料；未複製個人未提交修改。
API的相容預設與v1.4建議呼叫、搜尋範圍及限制見docs/v14.md，真實先行紀錄見docs/v14-tdd/。
F1既有學生CRUD與課程修改尚未全部提供，測試通過不等於所有F1需求已完成。
RELEASE_MANIFEST.json記錄來源、排除的歷史交付檔及逐檔SHA-256；本快照無Git中繼資料。
''',encoding='utf8')
    sys.path.insert(0,str(out))
    from scheduler.storage import initialize_demo
    result=initialize_demo(str(out/'data'))
    if not result.ok:raise RuntimeError([e.message for e in result.errors])
    files=[{'path':p.relative_to(out).as_posix(),'bytes':p.stat().st_size,
            'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(out.rglob('*'))
           if p.is_file() and '__pycache__' not in p.parts]
    manifest={'version':'1.4.0','profile':'Iteration 6A F1-F10','source_commit':sha,
        'local_student_edits_included':False,'excluded':excluded,'transformed':['README.md'],'files':files}
    (out/'RELEASE_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'path':str(out),'version':'1.4.0','source_commit':sha,'files':len(files)},ensure_ascii=False))


if __name__=='__main__':main()
