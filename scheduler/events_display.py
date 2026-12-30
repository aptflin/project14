"""F10 報告文字格式化；不讀寫資料或呼叫 input／print。"""
from .models import ReplanReport
from .result import Result


def format_replan_report(result: Result) -> str:
    """將 F10 Result 轉為繁體中文報告，含所有問題、替代方案及無解原因。"""
    names = {'course_full': '課程額滿需改選', 'course_time_change': '教師改時間',
             'room_unavailable': '教室停用', 'mandatory_activity': '新增必須參加的活動'}
    lines = ['F10 動態事件重新規劃']
    report = result.data
    if isinstance(report, ReplanReport):
        lines.extend([f'事件：{names[report.event.event_type]}',
                      '受影響學生：' + ('、'.join(report.affected_students) or '無'),
                      '移動時間檢查：' + ('已套用 F9' if report.travel_checked else '未提供校園地圖'),
                      f'搜尋狀態：{"完整完成" if report.completed else "未完成（不得套用）"}'])
        if report.strict_travel:
            lines.append('嚴格移動檢查：地點必須可確認。')
        for sid, student in report.students.items():
            lines.append(f'\n學生：{sid}；原課程：' + ('、'.join(student.original_courses) or '無'))
            for index, error in enumerate(student.issues, 1):
                lines.append(f'問題 {index}：[{error.code}] {error.message}')
            for excluded in student.excluded:
                reasons = '；'.join(f'[{e.code}] {e.message}' for e in excluded.reasons)
                lines.append(f'排除 {excluded.code}：{reasons}')
        lines.append(f'\n共同可行方案：{report.feasible_count} 組；顯示 {len(report.plans)} 組')
        for index, plan in enumerate(report.plans, 1):
            lines.append(f'方案 {index}：退選 {plan.dropped_count} 門，加退選合計 {plan.change_count} 次')
            lines.append(f'原課程保留：{plan.kept_count}/{plan.original_count}（{plan.retention_ratio:.1%}）；'
                         f'教室重新配置 {len(plan.room_changes)} 項')
            for change in plan.room_changes:
                lines.append(f'  {change.source_type} {change.source_id}：{change.from_room_id} → {change.to_room_id}')
            if not plan.students:
                lines.append('無須改選；確認後只套用事件。')
            for sid, change in sorted(plan.students.items()):
                lines.append(f'  {sid} 保留：' + ('、'.join(change.kept_courses) or '無'))
                lines.append('       退選：' + ('、'.join(change.dropped_courses) or '無'))
                lines.append('       加選：' + ('、'.join(change.added_courses) or '無'))
                lines.append(f'       總學分：{change.schedule.total_credits}；F7 分數：{change.schedule.score.total:g}')
    lines.extend(f'[{e.code}] {e.message}' for e in result.errors)
    lines.extend(f'提醒：{message}' for message in result.warnings)
    return '\n'.join(lines)
