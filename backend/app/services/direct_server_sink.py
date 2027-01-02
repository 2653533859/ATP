"""Server-side ExecutionSink bridging Android executors to DB persistence and WS events."""

from __future__ import annotations

import logging
from typing import Any

from atp_device_engine.models import ArtifactRef, RoundResult, RunSummary, StepEvent
from atp_device_engine.sink import ExecutionSink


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
