"""Best-effort run event publishing shared by executors."""

from __future__ import annotations

import logging

from app.core.redis_client import publish_run_event


async def safe_publish_run_event(
    run_id: int,
    payload: dict,
    *,
    run_type: str = "case",
    on_error_logger: logging.Logger | None = None,
) -> None:
    """Publish a run event without ever failing the execution path."""
    try:
        if run_type == "case":
            await publish_run_event(run_id, payload)
        else:
            await publish_run_event(run_id, payload, run_type=run_type)
    except Exception:
        if on_error_logger is not None:
            on_error_logger.debug("Failed to publish run event", exc_info=True)
