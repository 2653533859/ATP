"""Desktop cron scheduler syncing GET /api/v1/client-tasks and executing local USB special tasks."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any

from desktop.gateway.dispatcher import DesktopDispatchWorker

logger = logging.getLogger(__name__)


def _parse_cron_field(expr: str, minimum: int, maximum: int, *, sunday_seven: bool = False) -> set[int]:
    values: set[int] = set()
    for part in expr.split(","):
        token = part.strip()
        if not token:
            continue
        step = 1
        if "/" in token:
            base, step_str = token.split("/", 1)
            step = max(1, int(step_str))
        else:
            base = token
        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            lo_s, hi_s = base.split("-", 1)
            start, end = int(lo_s), int(hi_s)
        else:
            val = int(base)
            if sunday_seven and val == 7:
                val = 0
            values.add(val)
            continue
        for val in range(start, end + 1, step):
            values.add(0 if (sunday_seven and val == 7) else val)
    return values


def cron_matches(cron_expression: str, dt: datetime) -> bool:
    """Return True if a standard 5-field cron expression matches ``dt`` (minute precision)."""
    parts = [p for p in (cron_expression or "").strip().split() if p]
    if len(parts) != 5:
        return False
    minute_s, hour_s, dom_s, month_s, dow_s = parts
    try:
        mins = _parse_cron_field(minute_s, 0, 59)
        hours = _parse_cron_field(hour_s, 0, 23)
        doms = _parse_cron_field(dom_s, 1, 31)
        months = _parse_cron_field(month_s, 1, 12)
        dows = _parse_cron_field(dow_s, 0, 7, sunday_seven=True)
    except ValueError:
        return False

    # Python weekday(): Monday=0..Sunday=6 -> cron Sunday=0..Saturday=6
    cron_dow = (dt.weekday() + 1) % 7
    return dt.minute in mins and dt.hour in hours and dt.day in doms and dt.month in months and cron_dow in dows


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
        if not self.sync_service.config.server_url or not self.sync_service._has_auth_credentials():
            return self.cached_tasks
        proto = self.dispatch_worker._build_protocol_client()
        tasks = await asyncio.to_thread(proto.list_client_tasks)
        self.cached_tasks = tasks
        self.sync_service.outbox.set_state("cached_client_tasks", tasks)
        return tasks

    async def tick(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Evaluate cached scheduled tasks against ``now`` and run due tasks sequentially."""
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        minute_key = current.strftime("%Y-%m-%dT%H:%M")
        triggered: list[dict[str, Any]] = []
        for task in list(self.cached_tasks):
            if not task.get("schedule_enabled"):
                continue
            cron_expr = str(task.get("cron_expression") or "").strip()
            if not cron_expr or not cron_matches(cron_expr, current):
                continue
            task_id = int(task["task_id"])
            dedup_key = f"cron_last_minute:{task_id}"
            if self.sync_service.outbox.get_state(dedup_key) == minute_key:
                continue
            serial = str(task.get("device_serial") or task.get("config", {}).get("device_serial") or "").strip()
            if serial and serial not in self.sync_service.local_serials:
                continue
            self.sync_service.outbox.set_state(dedup_key, minute_key)
            res = await asyncio.to_thread(
                self.dispatch_worker.execute_scheduled_special_task_sync,
                task,
                minute_key=minute_key,
            )
            triggered.append(res)
        return triggered

    async def run_loop(self, stop_event: asyncio.Event) -> None:
        last_sync = 0.0
        while not stop_event.is_set():
            now_mono = asyncio.get_running_loop().time()
            if (now_mono - last_sync) >= self.sync_interval_sec:
                try:
                    await self.sync_tasks()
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
