"""Standalone cross-platform models for the ATP device execution engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class DeviceInfo:
    """Normalized ADB/USB device snapshot discovered on a desktop host."""

    serial: str
    status: str  # "device" | "offline" | "unauthorized"
    model: str | None = None
    brand: str | None = None
    os_version: str | None = None
    sdk_version: str | None = None
    resolution: str | None = None
    ip_address: str | None = None
    port: int | None = None
    battery_level: int | None = None
    temperature_c: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class StepEvent:
    """Single step execution telemetry emitted by a local runner."""

    step_index: int
    name: str
    status: str  # "passed" | "failed" | "error" | "skipped"
    duration_ms: int | None = None
    request_data: dict[str, Any] | None = None
    response_data: dict[str, Any] | None = None
    screenshot_path: str | None = None
    screenshot_url: str | None = None
    error_message: str | None = None
    idempotency_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RoundResult:
    """Single round/iteration summary (for startup, fluency, or stability runs)."""

    round_index: int
    status: str = "completed"
    duration_ms: int | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    idempotency_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ArtifactRef:
    """Reference to a locally captured file artifact pending upload."""

    artifact_type: str  # "screenshot" | "replay" | "trace" | "raw_log" | "csv" | "json" | "template"
    local_path: str
    file_name: str
    content_type: str = "application/octet-stream"
    size_bytes: int | None = None
    idempotency_key: str = ""
    upload_id: str = ""
    cleanup_after_sync: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RunSummary:
    """Final run result emitted upon completion or failure."""

    status: str
    duration_ms: int | None = None
    error_message: str | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    idempotency_key: str = ""
    metrics: list[dict[str, Any]] = field(default_factory=list)
    incidents: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    rounds: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DispatchJobPayload:
    """Claimed dispatch task delivered from the central control plane."""

    job_id: int
    job_type: str
    project_id: int
    target_run_id: int | None
    device_id: int | None
    device_serial: str
    lease_token: str | None = None
    lease_expires_at: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
