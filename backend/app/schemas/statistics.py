from pydantic import BaseModel


class OverviewOut(BaseModel):
    total_cases: int
    pending_reviews: int = 0
    total_runs: int
    pass_rate: float
    recent_runs_7d: int


class PassRateTrendItem(BaseModel):
    date: str
    total: int
    passed: int
    rate: float


class DurationTrendItem(BaseModel):
    date: str
    avg_duration_ms: float
    max_duration_ms: int
    run_count: int


class FailureTopItem(BaseModel):
    case_id: int
    project_id: int
    module_id: int
    case_name: str
    case_type: str
    failure_count: int


class ExecutorTopItem(BaseModel):
    user_id: int | None
    username: str
    run_count: int


class TriggerTypeStatItem(BaseModel):
    trigger_type: str
    count: int


class AggregateTrendItem(BaseModel):
    date: str
    total: int
    passed: int
    rate: float


class ModuleDefectItem(BaseModel):
    project_id: int
    module_id: int | None
    module_name: str | None
    total: int


class CaseTypeDistributionItem(BaseModel):
    case_type: str
    total: int
    passed: int
    failed: int
    error: int
    pass_rate: float
