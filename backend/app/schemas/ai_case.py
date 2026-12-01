"""AI 用例生成相关 schemas。

两个核心场景：
  1. parse-schema：上传/粘贴 OpenAPI / Postman / cURL / 接口样例文本，返回结构化接口清单
  2. generate：根据接口清单 + 用户需求，调用 LLM 生成用例草稿
"""

from datetime import datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.models.case import CaseType
from app.schemas.case import CasePriority, CaseLevel


SchemaSourceType = Literal["openapi", "postman", "curl", "sample"]


class AIParseSchemaIn(BaseModel):
    """解析 API 描述文件，返回标准化接口清单。"""

    source_type: SchemaSourceType
    content: str = Field(min_length=1, max_length=2_000_000)
    external_ref_policy: Literal["warn", "reject"] = "warn"


class AIEndpointParameter(BaseModel):
    name: str
    location: Literal["path", "query", "header", "body"]
    required: bool = False
    schema_type: str | None = None
    description: str | None = None
    example: object | None = None


class AIEndpointSummary(BaseModel):
    """单个接口的归一化描述。"""

    method: str
    path: str
    base_url: str | None = None
    summary: str | None = None
    description: str | None = None
    operation_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    parameters: list[AIEndpointParameter] = Field(default_factory=list)
    request_body_example: object | None = None
    response_example: object | None = None
    response_status: int | None = Field(default=None, ge=100, le=599)


class AIParseSchemaOut(BaseModel):
    endpoints: list[AIEndpointSummary]
    warnings: list[str] = Field(default_factory=list)


class AICaseGenerateIn(BaseModel):
    """根据接口 + 业务需求生成用例草稿。"""

    project_id: int
    module_id: int | None = None
    endpoints: list[AIEndpointSummary] = Field(default_factory=list, max_length=20)
    user_requirement: str = Field(default="", max_length=4000)
    case_type: CaseType = CaseType.api
    priority: CasePriority = "P2"
    case_level: CaseLevel = "regression"
    max_cases: int = Field(default=5, ge=1, le=20)
    dataset_id: int | None = None
    dataset_version: int | None = Field(default=None, ge=1)
    mock_rule_ids: list[int] = Field(default_factory=list, max_length=20)


class AICaseStepDraft(BaseModel):
    action: str
    test_data: str | None = None
    expected_result: str | None = None
    is_key_step: bool = False
    remarks: str | None = None


class AICaseDraft(BaseModel):
    """单条用例草稿（前端用于填入 CaseFormDrawer 后再保存）。"""

    name: str
    summary: str | None = None
    description: str | None = None
    case_type: CaseType
    priority: CasePriority = "P2"
    case_level: CaseLevel = "regression"
    tags: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    steps: list[AICaseStepDraft] = Field(default_factory=list)
    config: dict = Field(default_factory=dict)
    dataset_id: int | None = None
    dataset_version: int | None = None


class AICaseGenerationSource(BaseModel):
    """Safe, non-secret provenance summary for an AI generation session."""

    config_id: int
    provider: str
    model_name: str
    endpoint_count: int = Field(ge=0)
    dataset_id: int | None = None
    dataset_version: int | None = None
    mock_rule_ids: list[int] = Field(default_factory=list)
    generated_at: datetime


class AICaseGenerateOut(BaseModel):
    project_id: int
    module_id: int | None = None
    drafts: list[AICaseDraft]
    source: AICaseGenerationSource
    raw_response: str | None = None
    warnings: list[str] = Field(default_factory=list)


class AICaseFunnelStatsOut(BaseModel):
    generated_sessions: int
    generated_drafts: int
    saved_drafts: int
    failed_generations: int
    warning_count: int
    save_rate: float
    latest_event_at: str | None = None


class AIAssertionSuggestion(BaseModel):
    target: Literal["status_code", "body", "header", "duration"] = "body"
    operator: Literal["eq", "ne", "contains", "gt", "lt", "exists"] = "eq"
    expected: str = ""
    expression: str = ""
    description: str = ""


class AIExtractionSuggestion(BaseModel):
    variable: str = ""
    type: Literal["jsonpath", "regex", "header"] = "jsonpath"
    expression: str = ""
    description: str = ""


class AIAssertionSuggestIn(BaseModel):
    project_id: int | None = None
    method: str = "GET"
    url: str = ""
    status_code: int | None = None
    response_body: object | None = None
    response_headers: dict[str, str] | None = None
    request_body: object | None = None
    existing_assertions: list[dict[str, Any]] | None = None
    existing_extractions: list[dict[str, Any]] | None = None
    business_goal: str = Field(default="", max_length=500)
    downstream_referenced_paths: list[str] = Field(default_factory=list)
    secret_values: list[str] = Field(default_factory=list)


class AIAssertionSuggestOut(BaseModel):
    assertions: list[AIAssertionSuggestion] = Field(default_factory=list)
    extractions: list[AIExtractionSuggestion] = Field(default_factory=list)
    source: Literal["llm", "heuristic"] = "heuristic"
    filtered_count: int = 0
    filtered_reasons: list[str] = Field(default_factory=list)
    already_exists_count: int = 0
    truncated_count: int = 0


class AIScenarioBatchStepSuggestion(BaseModel):
    step_uid: str
    step_index: int
    step_name: str
    failure_kind: Literal["none", "response_error", "assertion_mismatch", "not_executed"] = "none"
    note: str = ""
    assertions: list[AIAssertionSuggestion] = Field(default_factory=list)
    extractions: list[AIExtractionSuggestion] = Field(default_factory=list)
    filtered_count: int = 0
    filtered_reasons: list[str] = Field(default_factory=list)
    already_exists_count: int = 0


class AIScenarioBatchSuggestIn(BaseModel):
    project_id: int
    debug_session_id: str
    steps: list[dict[str, Any]] = Field(default_factory=list)
    business_goal: str = Field(default="", max_length=500)


class AIScenarioBatchSuggestOut(BaseModel):
    debug_session_id: str
    items: list[AIScenarioBatchStepSuggestion] = Field(default_factory=list)
    source: Literal["llm", "heuristic"] = "heuristic"


class WebAssertionStepIn(BaseModel):
    action: str
    name: str = ""
    params: dict[str, Any] = Field(default_factory=dict)


class WebAssertionSuggestion(BaseModel):
    action: Literal["assert_text", "assert_visible"] = "assert_text"
    name: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class AIWebAssertionSuggestIn(BaseModel):
    project_id: int | None = None
    start_url: str = ""
    current_url: str = ""
    page_title: str = ""
    dom_summary: str = ""
    steps: list[WebAssertionStepIn] = Field(default_factory=list)


class AIWebAssertionSuggestOut(BaseModel):
    assertions: list[WebAssertionSuggestion] = Field(default_factory=list)
    source: Literal["llm", "heuristic"] = "heuristic"


_ANDROID_PACKAGE_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")


class AIAndroidStepsGenerateIn(BaseModel):
    project_id: int = Field(ge=1)
    prompt: str = Field(min_length=2, max_length=2000)
    app_package: str | None = Field(default=None, max_length=256)
    strict_replay: bool = False

    @field_validator("app_package")
    @classmethod
    def _validate_app_package(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        if not _ANDROID_PACKAGE_RE.match(trimmed):
            raise ValueError("app_package 须为合法的 Android 包名（如 com.example.app）")
        return trimmed


class AIAndroidStepDraft(BaseModel):
    action: str
    name: str
    params: dict[str, Any] = Field(default_factory=dict)
    error_strategy: Literal["abort", "continue", "ignore"] = "abort"
    retry_count: int = Field(default=0, ge=0, le=3)


class AIAndroidStepsGenerateOut(BaseModel):
    project_id: int
    steps: list[AIAndroidStepDraft] = Field(default_factory=list)
    source: Literal["llm", "heuristic"] = "heuristic"
    warnings: list[str] = Field(default_factory=list)
