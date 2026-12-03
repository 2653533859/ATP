from pydantic import BaseModel, Field
from datetime import datetime
from app.models.suite import SuiteStatus, SuiteRunStatus


class SuiteCaseItem(BaseModel):
    case_id: int
    sort: int = 0


class TestSuiteCreate(BaseModel):
    command_id: str | None = Field(default=None, min_length=16, max_length=64, pattern=r"^[a-zA-Z0-9-]+$")
    name: str
    description: str | None = None
    project_id: int
    case_ids: list[SuiteCaseItem] = Field(default_factory=list)
    parameterization: dict | None = None
    config: dict = Field(default_factory=dict)


class TestSuiteUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    case_ids: list[SuiteCaseItem] | None = None
    parameterization: dict | None = None
    config: dict | None = None
    status: SuiteStatus | None = None


class TestSuiteOut(BaseModel):
    id: int
    name: str
    description: str | None
    project_id: int
    status: SuiteStatus
    creator_id: int
    case_ids: list[dict]
    parameterization: dict | None
    config: dict
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SuiteRunTrigger(BaseModel):
    command_id: str | None = Field(default=None, min_length=16, max_length=64, pattern=r"^[a-zA-Z0-9-]+$")
    env_id: int | None = None
    extra_vars: dict = Field(default_factory=dict)


class SuiteRunOut(BaseModel):
    id: int
    suite_id: int
    triggered_by: int
    trace_id: str | None = None
    status: SuiteRunStatus
    cancel_requested_at: datetime | None = None
    environment: str | None
    duration_ms: int | None
    error_message: str | None
    result_summary: dict
    case_run_ids: list[dict]
    created_at: datetime

    model_config = {"from_attributes": True}


class SuiteRunListOut(BaseModel):
    items: list[SuiteRunOut]
    total: int
    page: int
    page_size: int


class SuiteBatchDeleteIn(BaseModel):
    suite_ids: list[int] = Field(min_length=1, max_length=200)


class SuiteBatchCopyIn(BaseModel):
    suite_ids: list[int] = Field(min_length=1, max_length=200)
    suffix: str = " - 副本"


class SuiteBatchOpOut(BaseModel):
    requested: int
    processed: int
    skipped_ids: list[int] = Field(default_factory=list)
    created_ids: list[int] = Field(default_factory=list)
