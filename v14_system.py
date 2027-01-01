"""系統v1.4入口：--demo all 展示四事件，或--data-dir data使用正式資料。"""
from scheduler.cli import events_main


if __name__=='__main__':
    raise SystemExit(events_main())
