"""Best-effort Prometheus signals for run success-rate SLOs."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_TERMINAL_OUTCOME_STATUSES = {"passed", "failed", "error", "skipped", "cancelled"}


def record_run_outcome(entity_type: str, status: object) -> None:
    """Count a terminal run outcome once per completion.

    Metrics are best-effort: an exporter failure must never change run results.
    """
    status_value = getattr(status, "value", str(status))
    if status_value not in _TERMINAL_OUTCOME_STATUSES:
        return
    try:
        from app.core.metrics import RUN_OUTCOMES

        RUN_OUTCOMES.labels(entity_type=entity_type, status=status_value).inc()
    except Exception:
        logger.exception("Failed to record run outcome metric")
