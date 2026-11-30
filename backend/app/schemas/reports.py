"""Project-level test report contracts."""

from datetime import datetime

from pydantic import BaseModel, Field


class ReportTrendItem(BaseModel):
    date: str
    total: int
    passed: int
    failed: int
    error: int
    pass_rate: float
    avg_duration_ms: float | None = None


class ReportCaseTypeItem(BaseModel):
    case_type: str
    total_runs: int
    passed_runs: int
    failed_runs: int
    error_runs: int
    pass_rate: float


class ReportRunItem(BaseModel):
    id: int
    project_id: int
    case_id: int
    case_name: str
    case_type: str
    status: str
    duration_ms: int | None = None
    error_message: str | None = None
    created_at: datetime


class ReportOverviewOut(BaseModel):
    project_id: int | None = None
    days: int = Field(ge=1)
    total_cases: int
    executed_cases: int
    coverage_rate: float
    total_runs: int
    passed_runs: int
    failed_runs: int
    error_runs: int
    pass_rate: float
    avg_duration_ms: float | None = None
    open_defects: int
    defect_health_rate: float
    quality_score: float
    trend: list[ReportTrendItem] = Field(default_factory=list)
    case_type_stats: list[ReportCaseTypeItem] = Field(default_factory=list)
    recent_runs: list[ReportRunItem] = Field(default_factory=list)


class ReportRunSnapshot(BaseModel):
    id: int
    project_id: int
    case_id: int
    case_name: str
    case_type: str
    status: str
    duration_ms: int | None = None
    total_steps: int
    passed_steps: int
    failed_steps: int
    error_steps: int
    error_message: str | None = None
    created_at: datetime


class ReportCompareMetric(BaseModel):
    key: str
    label: str
    baseline: float
    current: float
    delta: float
    unit: str | None = None


class ReportCompareStepSide(BaseModel):
    id: int | None = None
    step_index: int
    step_name: str
    status: str
    duration_ms: int | None = None
    error_message: str | None = None


class ReportCompareStepRow(BaseModel):
    step_order: int
    step_name: str
    change: str  # regressed | fixed | still_failing | status_changed | unchanged | added | removed
    name_changed: bool = False
    duration_delta_ms: int | None = None
    base: ReportCompareStepSide | None = None
    current: ReportCompareStepSide | None = None


class ReportCompareStepSummary(BaseModel):
    regressed: int = 0
    fixed: int = 0
    still_failing: int = 0
    status_changed: int = 0
    unchanged: int = 0
    added: int = 0
    removed: int = 0


class ReportCompareOut(BaseModel):
    project_id: int
    baseline: ReportRunSnapshot
    current: ReportRunSnapshot
    metrics: list[ReportCompareMetric] = Field(default_factory=list)
    has_regression: bool
    step_summary: ReportCompareStepSummary = Field(default_factory=ReportCompareStepSummary)
    step_diffs: list[ReportCompareStepRow] = Field(default_factory=list)
