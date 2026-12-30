"""規格 v1 資料與 F5/F7 規劃結果；不儲存衍生人數與學生報名名單。"""
from dataclasses import asdict, dataclass, field, is_dataclass

from .result import ErrorItem, Slot


class RecordMixin:
    """資料類別相容舊版 record['field']，比較時忽略非儲存快取。"""
    _transient_fields = ()

    def __getitem__(self, key):
        if key not in self.__dataclass_fields__:
            raise KeyError(key)
        return getattr(self, key)

    def __setitem__(self, key, value):
        if key not in self.__dataclass_fields__:
            raise KeyError(key)
        setattr(self, key, value)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def __eq__(self, other):
        if isinstance(other, dict):
            record = dict(other)
        elif is_dataclass(other) and not isinstance(other, type):
            record = asdict(other)
        else:
            return NotImplemented
        current = asdict(self)
        for key in self._transient_fields:
            current.pop(key, None)
            record.pop(key, None)
        return current == record


@dataclass(eq=False)
class Course(RecordMixin):
    code: str
    name: str
    credits: int
    type: str
    teacher: str
    capacity: int
    room_id: str
    slots: list[str]
    status: str = "open"


@dataclass(eq=False)
class Student(RecordMixin):
    student_id: str
    name: str
    dept_year: str
    credit_limit: int = 25
    enrolled_courses: list[str] = field(default_factory=list)


@dataclass(eq=False)
class Activity(RecordMixin):
    _transient_fields = ("slots",)
    activity_id: str
    name: str
    date: str
    start_time: str
    end_time: str
    recurrence: str = "once"
    room_id: str | None = None
    participants: list[str] = field(default_factory=list)
    status: str = "scheduled"
    # 僅供舊資料轉接或載入後快取；不是規格 JSON 的儲存欄位。
    slots: list[str] = field(default_factory=list, repr=False)
    activity_type: str = "other"
    expected_attendees: int = 20
    required_equipment: list[str] = field(default_factory=list)
    organizer: str = "未指定"


@dataclass
class SystemData:
    courses: dict[str, Course] = field(default_factory=dict)
    students: dict[str, Student] = field(default_factory=dict)
    classrooms: dict[str, dict] = field(default_factory=dict)
    activities: dict[str, Activity] = field(default_factory=dict)
    enrollment_log: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class Occupancy:
    source_type: str
    source_id: str
    name: str
    slots: frozenset[Slot]
    date: str | None = None
    room_id: str | None = None


@dataclass
class FilterCriteria:
    desired_courses: list[str] = field(default_factory=list)
    required_courses: list[str] = field(default_factory=list)
    min_credits: int = 0
    max_credits: int = 25
    forbidden_slots: list[str] = field(default_factory=list)
    preferred_days: list[int] = field(default_factory=list)


@dataclass
class CourseOption:
    code: str
    name: str
    credits: int = 0
    required: bool = False
    preferred: bool = True
    slots: list[Slot] = field(default_factory=list)
    reasons: list[ErrorItem] = field(default_factory=list)


@dataclass
class FilterReport:
    student_id: str
    student_name: str
    criteria: FilterCriteria
    candidates: list[CourseOption] = field(default_factory=list)
    excluded: list[CourseOption] = field(default_factory=list)
    already_enrolled: list[str] = field(default_factory=list)
    current_credits: int = 0
    required_credits: int = 0
    available_credits: int = 0
    feasible: bool = False


@dataclass(frozen=True)
class ScoreWeights:
    """F7 軟性偏好的非負權重；總分愈高愈好。"""
    days: float = 5
    gaps: float = 2
    early: float = 3
    span: float = 1
    preferred_courses: float = 10
    preferred_days: float = 5


@dataclass(frozen=True)
class ScheduleScore:
    days: int
    gaps: int
    early: int
    span: int
    preferred_course_ratio: float
    preferred_day_ratio: float
    total: float


@dataclass
class ScheduleOption:
    course_codes: list[str]
    added_courses: list[str]
    total_credits: int
    score: ScheduleScore
    occupancies: list[Occupancy] = field(default_factory=list)


@dataclass
class OptimizerReport:
    student_id: str
    student_name: str
    filter_report: FilterReport
    weights: ScoreWeights
    preferred_courses: list[str]
    top_k: int | None
    schedules: list[ScheduleOption] = field(default_factory=list)
    feasible_count: int = 0
    visited_nodes: int = 0
    # F9：是否檢查教室間移動時間，以及因此被排除的組數
    travel_checked: bool = False
    travel_rejected: int = 0
    # F9：教室地點不明、沒有檢查到移動時間的項目，如「PE101（R101）」
    travel_unchecked: list[str] = field(default_factory=list)
    strict_travel: bool = False


@dataclass
class SearchContext:
    """F7/F8 共用的驗證結果；只持有正規化後的獨立資料。"""
    data: SystemData
    report: OptimizerReport
    baseline: list[Occupancy]
    # F9：有值時，F8 搜尋會排除移動時間不足的組合
    campus_graph: object = None


@dataclass
class AlgorithmRun:
    algorithm: str
    completed: bool = True
    visited_nodes: int = 0
    leaf_nodes: int = 0
    pruned_branches: int = 0
    travel_rejected: int = 0  # F9：因移動時間不足被排除的組數
    elapsed_seconds: float = 0
    solution_keys: set[tuple[str, ...]] = field(default_factory=set)
    schedules: list[ScheduleOption] = field(default_factory=list)


@dataclass
class SearchComparison:
    student_id: str
    candidate_count: int
    context: OptimizerReport
    time_limit: float
    preparation_seconds: float
    execution_order: list[str]
    exhaustive: AlgorithmRun
    backtracking: AlgorithmRun
    equivalent: bool | None = None
    only_exhaustive: list[tuple[str, ...]] = field(default_factory=list)
    only_backtracking: list[tuple[str, ...]] = field(default_factory=list)


@dataclass
class BenchmarkCase:
    candidate_count: int
    comparisons: list[SearchComparison] = field(default_factory=list)


@dataclass
class BenchmarkReport:
    repetitions: int
    time_limit: float
    environment: dict[str, str]
    cases: list[BenchmarkCase] = field(default_factory=list)


@dataclass
class DynamicEvent:
    """F10 模擬事件；slots 空清單代表教室整間停用。"""
    event_type: str
    course_code: str | None = None
    student_ids: list[str] = field(default_factory=list)
    slots: list[str] = field(default_factory=list)
    room_id: str | None = None
    activity: Activity | dict | None = None


@dataclass
class StudentReplan:
    student_id: str
    original_courses: list[str]
    criteria: FilterCriteria
    issues: list[ErrorItem] = field(default_factory=list)
    excluded: list[CourseOption] = field(default_factory=list)
    errors: list[ErrorItem] = field(default_factory=list)


@dataclass
class ScheduleChange:
    schedule: ScheduleOption
    kept_courses: list[str]
    dropped_courses: list[str]
    added_courses: list[str]


@dataclass
class RoomChange:
    source_type: str
    source_id: str
    from_room_id: str
    to_room_id: str


@dataclass
class ReplanOption:
    students: dict[str, ScheduleChange]
    dropped_count: int = 0
    change_count: int = 0
    room_changes: list[RoomChange] = field(default_factory=list)

    @property
    def kept_count(self) -> int:
        return sum(len(c.kept_courses) for c in self.students.values())

    @property
    def original_count(self) -> int:
        return sum(len(c.kept_courses) + len(c.dropped_courses) for c in self.students.values())

    @property
    def retention_ratio(self) -> float:
        return self.kept_count / self.original_count if self.original_count else 1.0


@dataclass
class ReplanReport:
    event: DynamicEvent
    affected_students: list[str]
    source_data: SystemData = field(repr=False)
    event_data: SystemData = field(repr=False)
    students: dict[str, StudentReplan] = field(default_factory=dict)
    plans: list[ReplanOption] = field(default_factory=list)
    completed: bool = True
    travel_checked: bool = False
    feasible_count: int = 0
    visited_nodes: int = 0
    campus_graph: object = field(default=None, repr=False)
    strict_travel: bool = False
    relocate_rooms: bool = False
    elapsed_seconds: float = 0.0
