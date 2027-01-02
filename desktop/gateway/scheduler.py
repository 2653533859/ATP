"""Desktop cron scheduler syncing GET /api/v1/client-tasks and executing local USB special tasks."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any

from croniter import croniter  # type: ignore[import-untyped]

from desktop.gateway.dispatcher import DesktopDispatchWorker, run_worker_thread

logger = logging.getLogger(__name__)


def cron_matches(cron_expression: str, dt: datetime) -> bool:
    """Return True if a standard 5-field cron expression matches ``dt`` (minute precision)."""
    # Older caches may include random fields. Only the server knows their selected time.
    fields = (cron_expression or "").lower().split()
    if len(fields) != 5 or any(field.startswith("r") for field in fields):
        return False
    try:
        return croniter.match(cron_expression, dt)
    except (ValueError, KeyError, OverflowError):
        return False


class DesktopTaskScheduler:
    """Synchronizes cron tasks from the central server and triggers local USB runs reliably."""

    def __init__(
        self,
        dispatch_worker: DesktopDispatchWorker,
        *,
        sync_interval_sec: float = 60.0,
        tick_interval_sec: float = 15.0,
    ) -> None:
        self.dispatch_worker = dispatch_worker
        self.sync_service = dispatch_worker.sync_service
        self.sync_interval_sec = max(5.0, float(sync_interval_sec))
        self.tick_interval_sec = max(1.0, float(tick_interval_sec))
        self.cached_tasks: list[dict[str, Any]] = list(
            self.sync_service.outbox.get_state("cached_client_tasks", []) or []
        )

    async def sync_tasks(self) -> list[dict[str, Any]]:
        """Pull enabled client tasks from GET /api/v1/client-tasks and cache them in SQLite."""
        scope = self.sync_service.outbox_scope
        if not scope:
            return []
        proto = self.dispatch_worker._build_protocol_client(scope)
        tasks = await run_worker_thread(proto.list_client_tasks)
        if scope != self.sync_service.outbox_scope:
            return []
        self.cached_tasks = [{**task, "_scope": scope} for task in tasks]
        self.sync_service.outbox.set_state("cached_client_tasks", self.cached_tasks)
        return self.cached_tasks

    async def tick(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Evaluate cached scheduled tasks against ``now`` and run due tasks sequentially."""
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        minute_key = current.strftime("%Y-%m-%dT%H:%M")
        triggered: list[dict[str, Any]] = []
        for task in list(self.cached_tasks):
            if not task.get("schedule_enabled") or task.get("device_id") is None:
                continue
            if self.sync_service.config.server_url:
                scope = task.get("_scope")
                if not scope or not scope.startswith(self.sync_service.outbox_prefix):
                    continue
                if self.sync_service._has_auth_credentials() and scope != self.sync_service.outbox_scope:
                    continue
            cron_expr = str(task.get("cron_expression") or "").strip()
            if not cron_expr or not cron_matches(cron_expr, current):
                continue
            task_id = int(task["task_id"])
            dedup_key = f"cron_last_minute:{task_id}"
            if self.sync_service.outbox.get_state(dedup_key) == minute_key:
                continue
            serial = str(task.get("device_serial") or task.get("config", {}).get("device_serial") or "").strip()
            if not serial or serial not in self.sync_service.local_serials:
                continue
            try:
                res = await run_worker_thread(
                    self.dispatch_worker.execute_scheduled_special_task_sync,
                    task,
                    minute_key=minute_key,
                )
            except Exception:
                logger.exception("Failed to schedule desktop task %s", task_id)
                continue
            # Fast path for subsequent ticks and older clients. WAL insertion is the atomic claim.
            self.sync_service.outbox.set_state(dedup_key, minute_key)
            if res["scheduled"]:
                triggered.append(res)
        return triggered

    async def run_loop(self, stop_event: asyncio.Event) -> None:
        last_sync = 0.0
        while not stop_event.is_set():
            now_mono = asyncio.get_running_loop().time()
            if (now_mono - last_sync) >= self.sync_interval_sec:
                try:
                    await self.sync_tasks()
                    if self.sync_service.outbox_scope:
                        last_sync = now_mono
                except Exception as exc:
                    logger.debug("Desktop scheduled task sync skipped: %s", exc)
            try:
                await self.tick()
            except Exception as exc:
                logger.debug("Desktop scheduled task tick error: %s", exc)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self.tick_interval_sec)
            except TimeoutError:
                pass
