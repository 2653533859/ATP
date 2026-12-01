"""Server-side ExecutionSink bridging Android executors to DB persistence and WS events."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import logging
from typing import Any, Protocol, runtime_checkable

try:
    from atp_device_engine.models import ArtifactRef, RoundResult, RunSummary, StepEvent
    from atp_device_engine.sink import ExecutionSink
except ModuleNotFoundError:  # pragma: no cover - fallback for isolated backend-only container builds

    @dataclass(slots=True)
    class StepEvent:  # type: ignore[no-redef]
        step_index: int
        name: str
        status: str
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
    class RoundResult:  # type: ignore[no-redef]
        round_index: int
        status: str = "completed"
        duration_ms: int | None = None
        metrics: dict[str, Any] = field(default_factory=dict)
        error_message: str | None = None
        idempotency_key: str = ""

        def to_dict(self) -> dict[str, Any]:
            return asdict(self)

    @dataclass(slots=True)
    class ArtifactRef:  # type: ignore[no-redef]
        artifact_type: str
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
    class RunSummary:  # type: ignore[no-redef]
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

    @runtime_checkable
    class ExecutionSink(Protocol):  # type: ignore[no-redef]
        def on_step(self, run_id: int, event: Any) -> None: ...

        def on_progress(self, job_id: int, progress: dict[str, Any]) -> None: ...

        def on_round(self, run_id: int, result: Any) -> None: ...

        def on_artifact(self, run_id: int, artifact: Any) -> None: ...

        def on_finish(self, run_id: int, summary: Any) -> None: ...


logger = logging.getLogger(__name__)


class DirectServerSink:
    """In-process server ``ExecutionSink`` recording execution milestones and optional hooks."""

    def __init__(
        self,
        *,
        run_id: int,
        delegate: ExecutionSink | None = None,
    ) -> None:
        self.run_id = run_id
        self.delegate = delegate
        self.steps: list[StepEvent] = []
        self.artifacts: list[ArtifactRef] = []
        self.progress_events: list[dict[str, Any]] = []
        self.summary: RunSummary | None = None

    def on_step(self, run_id: int, event: StepEvent) -> None:
        self.steps.append(event)
        if self.delegate is not None:
            self.delegate.on_step(run_id, event)

    def on_progress(self, job_id: int, progress: dict[str, Any]) -> None:
        self.progress_events.append(dict(progress))
        if self.delegate is not None:
            self.delegate.on_progress(job_id, progress)

    def on_round(self, run_id: int, result: RoundResult) -> None:
        if self.delegate is not None:
            self.delegate.on_round(run_id, result)

    def on_artifact(self, run_id: int, artifact: ArtifactRef) -> None:
        self.artifacts.append(artifact)
        if self.delegate is not None:
            self.delegate.on_artifact(run_id, artifact)

    def on_finish(self, run_id: int, summary: RunSummary) -> None:
        self.summary = summary
        if self.delegate is not None:
            self.delegate.on_finish(run_id, summary)
