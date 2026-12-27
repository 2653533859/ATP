"""Pydantic schemas for the ATP-Desktop pure HTTPS client protocol."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ClientRegisterIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    machine_name: str = Field(..., min_length=1, max_length=128)
    platform: Literal["windows", "darwin", "linux"]
    app_version: str | None = Field(default=None, max_length=64)
    engine_version: str | None = Field(default=None, max_length=64)
    capabilities: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ClientNodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: str
    owner_id: int | None = None
    machine_name: str
    platform: str
    app_version: str | None = None
    engine_version: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    status: str
    last_heartbeat_at: datetime
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ClientDeviceSnapshotIn(BaseModel):
    serial: str = Field(..., min_length=1, max_length=128)
    status: Literal["online", "offline", "unauthorized"] = "online"
    model: str | None = Field(default=None, max_length=128)
    brand: str | None = Field(default=None, max_length=64)
    os_version: str | None = Field(default=None, max_length=32)
    sdk_version: str | None = Field(default=None, max_length=16)
    resolution: str | None = Field(default=None, max_length=32)
    ip_address: str | None = Field(default=None, max_length=64)
    port: int | None = None
    battery_level: int | None = Field(default=None, ge=0, le=100)
    temperature_c: float | None = None
    name: str | None = Field(default=None, max_length=128)


class ClientIosDeviceSnapshotIn(BaseModel):
    udid: str = Field(..., min_length=1, max_length=256)
    status: Literal["online", "offline", "busy"] = "online"
    name: str | None = Field(default=None, max_length=128)
    model: str | None = Field(default=None, max_length=128)
    os_version: str | None = Field(default=None, max_length=32)
    wda_local_port: int | None = Field(default=8100, ge=1, le=65535)


class ClientDeviceRegisterIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    machine_name: str = Field(..., min_length=1, max_length=128)
    platform: Literal["windows", "darwin", "linux"]
    app_version: str | None = Field(default=None, max_length=64)
    engine_version: str | None = Field(default=None, max_length=64)
    capabilities: list[str] = Field(default_factory=list)
    devices: list[ClientDeviceSnapshotIn] = Field(default_factory=list)
    ios_devices: list[ClientIosDeviceSnapshotIn] = Field(default_factory=list)


class ClientDeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    serial: str
    client_id: str | None = None
    owner_id: int | None = None
    connection_mode: str
    name: str | None = None
    model: str | None = None
    brand: str | None = None
    os_version: str | None = None
    sdk_version: str | None = None
    resolution: str | None = None
    status: str
    last_seen_at: datetime | None = None


class ClientDeviceRegisterOut(BaseModel):
    node: ClientNodeOut
    devices: list[ClientDeviceOut]


class ClientDeviceHeartbeatIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    devices: list[ClientDeviceSnapshotIn] = Field(default_factory=list)
    ios_devices: list[ClientIosDeviceSnapshotIn] = Field(default_factory=list)
    capabilities: list[str] | None = None


class ClientDeviceHeartbeatOut(BaseModel):
    status: str
    server_time: datetime
    online_device_count: int
    queued_job_count: int
    cancel_job_ids: list[int] = Field(default_factory=list)


class ClientDeviceLogoutIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)


class ClientDeviceLogoutOut(BaseModel):
    client_id: str
    offlined_devices: int
    released_leases: int


class ClientAgentStepIn(BaseModel):
    client_id: str = Field(min_length=1, max_length=128)
    phase: Literal["claim", "authorize", "finish"]
    command_id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    response: dict[str, Any] | None = None


class ClientDispatchEventsOut(BaseModel):
    woken: bool
    queued_job_count: int
    cancel_job_ids: list[int] = Field(default_factory=list)


class ClientDispatchJobCreateIn(BaseModel):
    job_type: Literal["case_run", "ios_case_run", "web_case_run", "mobile_special", "startup", "fluency", "stability"]
    project_id: int = Field(..., ge=1)
    client_id: str | None = Field(default=None, max_length=128)
    device_id: int | None = Field(default=None, ge=1)
    device_serial: str | None = Field(default=None, max_length=256)
    target_run_id: int | None = Field(default=None, ge=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=128)


class ClientDispatchClaimIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    supported_job_types: list[str] | None = None


class ClientDispatchJobOut(BaseModel):
    id: int
    job_type: str
    project_id: int
    target_run_id: int | None = None
    target_client_id: str
    device_id: int | None = None
    device_serial: str
    status: str
    cancel_requested: bool
    lease_token: str | None = None
    lease_expires_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    progress: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    attempt_count: int
    claimed_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class ClientDispatchProgressIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    lease_token: str = Field(..., min_length=1, max_length=96)
    progress: dict[str, Any] = Field(default_factory=dict)
    extend_lease_seconds: int = Field(default=90, ge=30, le=300)


class ClientDispatchProgressOut(BaseModel):
    job_id: int
    status: str
    cancel_requested: bool
    lease_expires_at: datetime | None = None


class ClientRunStepItemIn(BaseModel):
    step_index: int = Field(..., ge=0)
    name: str = Field(..., min_length=1, max_length=256)
    status: Literal["passed", "failed", "error", "skipped"]
    duration_ms: int | None = None
    request_data: dict[str, Any] | None = None
    response_data: dict[str, Any] | None = None
    screenshot_url: str | None = Field(default=None, max_length=512)
    error_message: str | None = None


class ClientDispatchRecoverIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    final_status: Literal["completed", "failed", "cancelled"] | None = None
    duration_ms: int | None = None
    steps: list[ClientRunStepItemIn] = Field(default_factory=list)
    rounds: list[dict[str, Any]] = Field(default_factory=list)
    metrics: list["ClientSpecialMetricIn"] = Field(default_factory=list)
    incidents: list["ClientSpecialIncidentIn"] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None


class ClientDispatchRecoverOut(BaseModel):
    job_id: int
    status: str
    recovered_steps: int
    recovered_rounds: int
    deduplicated: bool = False


class ClientDispatchFallbackIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    lease_token: str = Field(..., min_length=1, max_length=96)
    reason: str = Field(..., min_length=1, max_length=500)


class ClientDispatchFallbackOut(BaseModel):
    job_id: int
    run_id: int | None = None
    fallback_status: str
    server_queue: str


class ClientRunCreateIn(BaseModel):
    project_id: int = Field(..., ge=1)
    case_id: int = Field(..., ge=1)
    client_id: str = Field(..., min_length=1, max_length=128)
    device_id: int | None = None
    device_serial: str | None = Field(default=None, max_length=128)
    environment: str | None = Field(default=None, max_length=64)
    dispatch_job_id: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class ClientRunOut(BaseModel):
    id: int
    case_id: int
    status: str
    duration_ms: int | None = None
    error_message: str | None = None
    result_summary: dict[str, Any] = Field(default_factory=dict)
    deduplicated: bool = False


class ClientRunStepsIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    steps: list[ClientRunStepItemIn] = Field(default_factory=list)


class ClientRunStepsOut(BaseModel):
    run_id: int
    upserted: int
    deduplicated: bool = False


class ClientRunFinishIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    status: Literal["passed", "failed", "error", "skipped", "cancelled"]
    duration_ms: int | None = None
    error_message: str | None = None
    result_summary: dict[str, Any] = Field(default_factory=dict)
    dispatch_job_id: int | None = None
    lease_token: str | None = None


class ClientSpecialCreateIn(BaseModel):
    task_id: int = Field(..., ge=1)
    claim_id: str | None = Field(default=None, max_length=32, min_length=32)
    client_id: str = Field(..., min_length=1, max_length=128)
    device_id: int | None = None
    device_serial: str | None = Field(default=None, max_length=128)
    dispatch_job_id: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class ClientSpecialRunOut(BaseModel):
    id: int
    task_id: int
    task_type: str
    status: str
    device_id: int | None = None
    device_serial: str | None = None
    duration_ms: int | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    deduplicated: bool = False


class ClientSpecialMetricIn(BaseModel):
    metric_type: Literal[
        "cpu_pct",
        "mem_mb",
        "fps",
        "jank_count",
        "frame_time_ms",
        "battery_pct",
        "temperature_c",
        "network_rx_kb",
        "network_tx_kb",
    ]
    metric_value: float
    sample_time: datetime | None = None
    source: str | None = Field(default=None, max_length=128)
    extra: dict[str, Any] = Field(default_factory=dict)


class ClientSpecialIncidentIn(BaseModel):
    incident_type: Literal["crash", "anr", "fatal_log", "watchdog"]
    event_time: datetime | None = None
    title: str | None = Field(default=None, max_length=512)
    detail: str | None = None
    process_name: str | None = Field(default=None, max_length=256)
    thread_name: str | None = Field(default=None, max_length=256)
    artifact_path: str | None = Field(default=None, max_length=512)


class ClientSpecialEventIn(BaseModel):
    event_type: str = Field(..., min_length=1, max_length=64)
    phase: str | None = Field(default=None, max_length=64)
    action: str | None = Field(default=None, max_length=128)
    level: str | None = Field(default="info", max_length=16)
    message: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int | None = None
    event_time: datetime | None = None


class ClientSpecialFinishIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    status: Literal["completed", "failed", "stopped"]
    duration_ms: int | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    metrics: list[ClientSpecialMetricIn] = Field(default_factory=list)
    incidents: list[ClientSpecialIncidentIn] = Field(default_factory=list)
    events: list[ClientSpecialEventIn] = Field(default_factory=list)
    dispatch_job_id: int | None = None
    lease_token: str | None = None


class ClientArtifactChunkStatusOut(BaseModel):
    upload_id: str
    run_id: int
    total_chunks: int | None = None
    uploaded_chunks: list[int] = Field(default_factory=list)


class ClientArtifactChunkUploadOut(BaseModel):
    upload_id: str
    chunk_index: int
    total_chunks: int
    size_bytes: int
    uploaded_chunks: list[int] = Field(default_factory=list)


class ClientArtifactChunkCompleteIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    upload_id: str = Field(..., min_length=1, max_length=128)
    artifact_type: Literal["csv", "json", "screenshot", "raw_log", "trace", "replay"]
    file_name: str = Field(..., min_length=1, max_length=256)
    total_chunks: int = Field(..., ge=1, le=5000)
    idempotency_key: str = Field(..., min_length=1, max_length=128)
    content_type: str | None = Field(default=None, max_length=128)
    expected_sha256: str | None = Field(default=None, max_length=128)


class ClientArtifactUploadOut(BaseModel):
    artifact_id: int
    object_name: str
    url: str
    file_name: str
    file_size: int
    artifact_type: str
    deduplicated: bool = False


class ClientTemplateUploadOut(BaseModel):
    object_name: str
    url: str
    file_name: str
    file_size: int


class ClientTaskOut(BaseModel):
    task_id: int
    name: str
    project_id: int
    task_type: str
    device_id: int | None = None
    device_serial: str | None = None
    app_package: str | None = None
    apk_id: int | None = None
    cron_expression: str | None = None
    schedule_enabled: bool
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    config: dict[str, Any] = Field(default_factory=dict)
