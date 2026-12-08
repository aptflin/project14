"""F8 舊資料轉接與獨立8/12/16門效能實驗入口。"""
from scheduler.adapters import system_data_from_records
from scheduler.models import FilterCriteria, ScoreWeights
from scheduler.result import ErrorItem, Result
from scheduler.search import compare_searches


def compareSearchAlgorithms(studentId: str, criteria: FilterCriteria | dict,
                            courses: list | dict, students: list | dict,
                            activities: list | dict, classrooms: list | dict,
                            *, weights: ScoreWeights | dict | None = None,
                            preferred_courses: list[str] | None = None,
                            top_k: int | None = 5, time_limit: float = 60) -> Result:
    """轉接舊/v1資料比較兩種搜尋；輸出SearchComparison，格式錯誤為INVALID_VALUE。"""
    try:
        data = system_data_from_records(courses, students, activities, classrooms)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return Result(False, errors=[ErrorItem("INVALID_VALUE", f"資料無法載入：{exc}")])
    return compare_searches(data, studentId, criteria, weights=weights,
                             preferred_courses=preferred_courses, top_k=top_k, time_limit=time_limit)


if __name__ == "__main__":
    from scheduler.cli import search_benchmark_main
    raise SystemExit(search_benchmark_main())
