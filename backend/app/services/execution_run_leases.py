"""Worker-owned leases and lost-worker recovery for execution runs."""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
import uuid
from contextlib import AbstractContextManager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from sqlalchemy import event, inspect, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.execution_run_lease import ExecutionRunLease

logger = logging.getLogger(__name__)

SUPPORTED_TASK_TYPES = frozenset({"case", "suite", "plan", "android", "performance"})
_LOST_WORKER_ERROR = "Execution worker heartbeat expired; the run was recovered as failed."


class ExecutionLeaseConflict(RuntimeError):
    """Raised when another live delivery already owns the same run."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _validate_task_type(task_type: str) -> None:
    if task_type not in SUPPORTED_TASK_TYPES:
        raise ValueError(f"Unsupported execution lease task type: {task_type}")


def acquire_execution_run_lease(
    session: Session,
    *,
    task_type: str,
    run_id: int,
    lease_token: str,
    worker_id: str,
    celery_task_id: str | None,
    ttl_seconds: int,
    now: datetime | None = None,
    run_identity: str | None = None,
) -> ExecutionRunLease:
    """Claim a run, rejecting a duplicate delivery while its lease is live."""
    _validate_task_type(task_type)
    current_time = now or _utcnow()
    if task_type == "android" and run_identity is not None:
        from app.models.mobile_special import MobileSpecialRun

        same_run = session.scalar(
            select(MobileSpecialRun.id).where(
                MobileSpecialRun.id == run_id,
                MobileSpecialRun.config_snapshot["_schedule_identity"].as_string() == run_identity,
            )
        )
        if same_run is None:
            raise ExecutionLeaseConflict("mobile schedule changed before lease acquisition")
    elif task_type == "performance" and run_identity is not None:
        # HA 改派与抢占租约锁定同一分片，旧队列的延迟消息不能抢走新节点的执行权。
        from app.models.performance import PerformanceRun

        assigned = session.scalar(
            select(PerformanceRun.id)
            .where(
                PerformanceRun.id == run_id,
                PerformanceRun.status == "pending",
                PerformanceRun.performance_node_id == int(run_identity),
            )
            .with_for_update()
        )
        if assigned is None:
            raise ExecutionLeaseConflict("performance shard already started or reassigned")
    elif run_identity is not None:
        from app.models.suite import SuiteRun
        from app.models.plan import PlanRun

        from app.models.case import TestRun

        if task_type not in {"case", "suite", "plan"}:
            raise ValueError("invalid task type for UUID-aware lease")
        model: Any = {"case": TestRun, "suite": SuiteRun, "plan": PlanRun}[task_type]
        same_run = session.scalar(select(model.id).where(model.id == run_id, model.identity_token == run_identity))
        if same_run is None:
            raise ExecutionLeaseConflict("run identity changed before lease acquisition")
    lease = session.scalar(
        select(ExecutionRunLease)
        .where(ExecutionRunLease.task_type == task_type, ExecutionRunLease.run_id == run_id)
        .with_for_update()
    )
    if lease is not None:
        if run_identity is not None and lease.run_identity != run_identity:
            raise ExecutionLeaseConflict("existing lease identity cannot be verified; reconcile explicitly")
        if lease.status == "active" and _as_utc(lease.expires_at) <= current_time:
            lease.status = "expired"
            lease.released_at = current_time
            lease.failure_reason = _LOST_WORKER_ERROR
            _recover_run(session, task_type, run_id, run_identity=run_identity)
            session.commit()
            raise ExecutionLeaseConflict(
                f"{task_type} run {run_id} has an expired lease; create a new run for an explicit retry"
            )
        raise ExecutionLeaseConflict(
            f"{task_type} run {run_id} already has a {lease.status} lease owned by {lease.worker_id}"
        )

    expires_at = current_time + timedelta(seconds=ttl_seconds)
    lease = ExecutionRunLease(
        task_type=task_type,
        run_id=run_id,
        run_identity=run_identity,
        lease_token=lease_token,
        worker_id=worker_id,
        celery_task_id=celery_task_id,
        status="active",
        acquired_at=current_time,
        heartbeat_at=current_time,
        expires_at=expires_at,
    )
    session.add(lease)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        winner = session.scalar(
            select(ExecutionRunLease).where(
                ExecutionRunLease.task_type == task_type,
                ExecutionRunLease.run_id == run_id,
            )
        )
        if winner is not None:
            raise ExecutionLeaseConflict(
                f"{task_type} run {run_id} already has a {winner.status} lease owned by {winner.worker_id}"
            ) from exc
        raise
    return lease


def heartbeat_execution_run_lease(
    session: Session,
    *,
    task_type: str,
    run_id: int,
    lease_token: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> bool:
    """Extend a lease only when the caller still owns its fencing token."""
    current_time = now or _utcnow()
    result = session.execute(
        update(ExecutionRunLease)
        .where(
            ExecutionRunLease.task_type == task_type,
            ExecutionRunLease.run_id == run_id,
            ExecutionRunLease.lease_token == lease_token,
            ExecutionRunLease.status == "active",
            ExecutionRunLease.expires_at > current_time,
        )
        .values(
            heartbeat_at=current_time,
            expires_at=current_time + timedelta(seconds=ttl_seconds),
        )
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return (cast(CursorResult[Any], result).rowcount or 0) == 1


def release_execution_run_lease(
    session: Session,
    *,
    task_type: str,
    run_id: int,
    lease_token: str,
    now: datetime | None = None,
) -> bool:
    """Release a lease only if its fencing token is still current."""
    current_time = now or _utcnow()
    result = session.execute(
        update(ExecutionRunLease)
        .where(
            ExecutionRunLease.task_type == task_type,
            ExecutionRunLease.run_id == run_id,
            ExecutionRunLease.lease_token == lease_token,
            ExecutionRunLease.status == "active",
        )
        .values(status="released", released_at=current_time, expires_at=current_time)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return (cast(CursorResult[Any], result).rowcount or 0) == 1


def _recover_run(
    session: Session, task_type: str, run_id: int, *, force: bool = False, run_identity: str | None = None
) -> bool:
    """Move one domain run to its safe terminal state."""
    now = _utcnow()
    if task_type == "case":
        from app.models.case import RunStatus, TestRun

        if hasattr(session, "execute"):
            conditions = [
                TestRun.id == run_id,
                TestRun.status.in_([RunStatus.pending, RunStatus.running]),
            ]
            if run_identity is not None:
                conditions.append(TestRun.identity_token == run_identity)
            result = session.execute(
                update(TestRun)
                .where(*conditions)
                .values(status=RunStatus.error, error_message=_LOST_WORKER_ERROR)
                .execution_options(synchronize_session=False)
            )
            if getattr(result, "rowcount", 0) != 1:
                return False
            case_run = session.get(TestRun, run_id)
        else:
            case_run = session.get(TestRun, run_id)
            case_active = {RunStatus.pending, RunStatus.running}
            if case_run is None or case_run.status not in case_active:
                return False
            if run_identity is not None and case_run.identity_token != run_identity:
                return False
            case_run.status = RunStatus.error
            case_run.error_message = _LOST_WORKER_ERROR
        if case_run is not None and _release_android_case_device_lease(session, case_run):
            case_run.result_summary = {
                **(case_run.result_summary or {}),
                "execution_recovery": {
                    "reason": "worker_heartbeat_expired",
                    "device_lease_released": True,
                },
            }
    elif task_type == "suite":
        from app.models.suite import SuiteRun, SuiteRunStatus

        if run_identity is not None:
            # A stale guard must not overwrite a replacement or a known terminal
            # result, even when its heartbeat/release failed.
            result = session.execute(
                update(SuiteRun)
                .where(
                    SuiteRun.id == run_id,
                    SuiteRun.identity_token == run_identity,
                    SuiteRun.status.in_([SuiteRunStatus.pending, SuiteRunStatus.running]),
                )
                .values(status=SuiteRunStatus.error, error_message=_LOST_WORKER_ERROR)
                .execution_options(synchronize_session=False)
            )
            return getattr(result, "rowcount", 0) == 1
        suite_run = session.get(SuiteRun, run_id)
        suite_active = {SuiteRunStatus.pending, SuiteRunStatus.running}
        if suite_run is None or suite_run.status not in suite_active:
            return False
        suite_run.status = SuiteRunStatus.error
        suite_run.error_message = _LOST_WORKER_ERROR
    elif task_type == "plan":
        from app.models.plan import PlanRun, PlanRunStatus

        if run_identity is not None:
            result = session.execute(
                update(PlanRun)
                .where(
                    PlanRun.id == run_id,
                    PlanRun.identity_token == run_identity,
                    PlanRun.status.in_([PlanRunStatus.pending, PlanRunStatus.running]),
                )
                .values(status=PlanRunStatus.error, error_message=_LOST_WORKER_ERROR)
                .execution_options(synchronize_session=False)
            )
            return getattr(result, "rowcount", 0) == 1
        plan_run = session.get(PlanRun, run_id)
        plan_active = {PlanRunStatus.pending, PlanRunStatus.running}
        if plan_run is None or plan_run.status not in plan_active:
            return False
        plan_run.status = PlanRunStatus.error
        plan_run.error_message = _LOST_WORKER_ERROR
    elif task_type == "android":
        from app.models.mobile_special import MobileSpecialRun, RunStatus as MobileRunStatus

        mobile_run = session.get(MobileSpecialRun, run_id)
        mobile_active = {MobileRunStatus.pending, MobileRunStatus.running}
        if mobile_run is None or mobile_run.status not in mobile_active:
            return False
        if run_identity is not None and (mobile_run.config_snapshot or {}).get("_schedule_identity") != run_identity:
            return False
        mobile_run.status = MobileRunStatus.failed
        mobile_run.finished_at = now
        mobile_run.summary_json = {**(mobile_run.summary_json or {}), "error_message": _LOST_WORKER_ERROR}
    else:
        from app.models.performance import PerformanceRun, PerformanceRunStatus

        performance_run = session.get(PerformanceRun, run_id)
        performance_active = {
            PerformanceRunStatus.pending.value,
            PerformanceRunStatus.running.value,
            PerformanceRunStatus.cancelling.value,
        }
        if performance_run is None or performance_run.status not in performance_active:
            return False
        if run_identity is not None:
            try:
                expected_node_id = int(run_identity)
            except (TypeError, ValueError):
                return False
            if getattr(performance_run, "performance_node_id", None) != expected_node_id:
                return False
        performance_run.status = (
            PerformanceRunStatus.cancelled.value
            if performance_run.status == PerformanceRunStatus.cancelling.value
            else PerformanceRunStatus.failed.value
        )
        performance_run.finished_at = now
        performance_run.error_message = _LOST_WORKER_ERROR
        parent_run_id = getattr(performance_run, "parent_run_id", None)
        if parent_run_id:
            session.flush()
            _aggregate_sharded_performance_parent(session, parent_run_id, now)
    return True


def _aggregate_sharded_performance_parent(session: Session, parent_run_id: int, now: datetime) -> None:
    """Finalize a sharded parent PerformanceRun if all shards reached a terminal state during recovery."""
    from app.models.performance import PerformanceRun, PerformanceRunStatus
    from app.services.performance_sharding import aggregate_performance_summaries

    parent = session.get(PerformanceRun, parent_run_id, with_for_update=True)
    if parent is None:
        return
    shards = session.scalars(
        select(PerformanceRun).where(PerformanceRun.parent_run_id == parent_run_id).with_for_update()
    ).all()
    terminal = {
        PerformanceRunStatus.success.value,
        PerformanceRunStatus.failed.value,
        PerformanceRunStatus.cancelled.value,
    }
    if not shards or any(shard.status not in terminal for shard in shards):
        return
    ordered = sorted(
        shards,
        key=lambda shard: (shard.summary or {}).get(
            "shard_index", (shard.summary or {}).get("__shard_index", shard.id)
        ),
    )
    parent.summary = aggregate_performance_summaries(
        [
            {
                "run_id": shard.id,
                "node_id": shard.performance_node_id,
                "status": shard.status,
                **(shard.summary or {}),
            }
            for shard in ordered
        ]
    )
    parent.status = (
        PerformanceRunStatus.failed.value
        if any(shard.status == PerformanceRunStatus.failed.value for shard in shards)
        else PerformanceRunStatus.cancelled.value
        if any(shard.status == PerformanceRunStatus.cancelled.value for shard in shards)
        else PerformanceRunStatus.success.value
    )
    parent.started_at = min((shard.started_at for shard in shards if shard.started_at), default=parent.started_at)
    parent.finished_at = max((shard.finished_at for shard in shards if shard.finished_at), default=now)
    parent.duration_ms = max((shard.duration_ms or 0 for shard in shards), default=0)
    parent.error_message = next((shard.error_message for shard in shards if shard.error_message), None)
    if any("节点" in (shard.error_message or "") for shard in shards):
        parent.summary["node_issue"] = True
    for shard in ordered:
        if (shard.summary or {}).get("circuit_breaker"):
            parent.summary["circuit_breaker"] = shard.summary["circuit_breaker"]
            parent.error_message = shard.error_message
            break


def _release_android_case_device_lease(session: Session, case_run: Any) -> bool:
    """Release the exact Android device lease owned by an abandoned case run."""
    from app.models.case import CaseType, TestCase
    from app.models.device import Device, DeviceLease, DeviceStatus

    case = session.get(TestCase, case_run.case_id)
    if case is None or case.case_type != CaseType.android:
        return False
    owner_label = f"case-run:{case_run.id}"
    lease_hint = session.scalar(select(DeviceLease).where(DeviceLease.owner_label == owner_label))
    if lease_hint is None:
        return False

    # Match the acquisition path's Device -> DeviceLease lock order. The second
    # lease lookup also protects against a concurrent explicit release after the hint.
    device = session.scalar(select(Device).where(Device.id == lease_hint.device_id).with_for_update())
    if device is None:
        return False
    device_lease = session.scalar(
        select(DeviceLease).where(
            DeviceLease.device_id == device.id,
            DeviceLease.owner_label == owner_label,
        )
    )
    if device_lease is None:
        return False

    session.delete(device_lease)
    if device.status == DeviceStatus.busy:
        device.status = DeviceStatus.online
    return True


def reconcile_expired_execution_run_leases(
    session: Session,
    *,
    now: datetime | None = None,
    limit: int = 500,
) -> dict[str, int]:
    """Expire abandoned leases and recover runs that are still non-terminal."""
    current_time = now or _utcnow()
    leases = list(
        session.scalars(
            select(ExecutionRunLease)
            .where(ExecutionRunLease.status == "active", ExecutionRunLease.expires_at <= current_time)
            .order_by(ExecutionRunLease.expires_at, ExecutionRunLease.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    counts = {task_type: 0 for task_type in sorted(SUPPORTED_TASK_TYPES)}
    for lease in leases:
        lease.status = "expired"
        lease.released_at = current_time
        lease.failure_reason = _LOST_WORKER_ERROR
        # Old suite leases have no durable UUID. Do not infer their ownership
        # from the current numeric ID after deletion/replacement.
        verified = lease.task_type not in {"suite", "plan"} or lease.run_identity is not None
        if verified and _recover_run(session, lease.task_type, lease.run_id, run_identity=lease.run_identity):
            counts[lease.task_type] += 1
    counts["leases"] = len(leases)
    counts["runs"] = sum(counts[task_type] for task_type in SUPPORTED_TASK_TYPES)
    return counts


class ExecutionRunLeaseGuard(AbstractContextManager["ExecutionRunLeaseGuard"]):
    """Maintain a run lease from a daemon thread while a worker body executes."""

    def __init__(
        self, task_type: str, run_id: int, celery_task: Any = None, *, run_identity: str | None = None
    ) -> None:
        _validate_task_type(task_type)
        self.task_type = task_type
        self.run_id = run_id
        self.run_identity = run_identity
        self.lease_token = uuid.uuid4().hex
        request = getattr(celery_task, "request", None)
        task_id = getattr(request, "id", None)
        hostname = getattr(request, "hostname", None) or socket.gethostname()
        self.celery_task_id = str(task_id) if task_id else None
        self.worker_id = f"{hostname}:{task_id or self.lease_token[:12]}"
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def heartbeat_interval(self) -> int:
        """Keep the configured heartbeat safely below the expiry window."""
        return min(
            settings.EXECUTION_RUN_LEASE_HEARTBEAT_SECONDS,
            max(5, settings.EXECUTION_RUN_LEASE_TTL_SECONDS // 3),
        )

    def __enter__(self) -> "ExecutionRunLeaseGuard":
        from app.core.database import sync_session_factory

        with sync_session_factory() as session:
            acquire_execution_run_lease(
                session,
                task_type=self.task_type,
                run_id=self.run_id,
                lease_token=self.lease_token,
                worker_id=self.worker_id,
                celery_task_id=self.celery_task_id,
                ttl_seconds=settings.EXECUTION_RUN_LEASE_TTL_SECONDS,
                run_identity=self.run_identity,
            )
        self._thread = threading.Thread(
            target=self._heartbeat_loop,
            name=f"execution-lease-{self.task_type}-{self.run_id}",
            daemon=True,
        )
        self._thread.start()
        return self

    def protect_case_writes(self, session: Session) -> None:
        """执行器自行提交终态，在本次任务的会话中统一检查归属。"""
        from app.models.case import RunStatus, TestRun

        @event.listens_for(session, "before_flush")
        def check_ownership(db: Session, _context: Any, _instances: Any) -> None:
            for run in db.dirty:
                if not isinstance(run, TestRun) or run.id != self.run_id:
                    continue
                if not inspect(run).attrs.status.history.has_changes():
                    continue
                # 与巡检采用相同的加锁顺序，直到当前终态写入事务提交才解锁。
                expires_at = db.scalar(
                    select(ExecutionRunLease.expires_at)
                    .where(
                        ExecutionRunLease.task_type == "case",
                        ExecutionRunLease.run_id == self.run_id,
                        ExecutionRunLease.run_identity == self.run_identity,
                        ExecutionRunLease.lease_token == self.lease_token,
                        ExecutionRunLease.status == "active",
                    )
                    .with_for_update()
                )
                if expires_at is None or self._lost.is_set() or _as_utc(expires_at) <= _utcnow():
                    raise ExecutionLeaseConflict(f"case run {self.run_id} lost its lease before commit")
                current = db.scalar(
                    select(TestRun.id)
                    .where(
                        TestRun.id == self.run_id,
                        TestRun.identity_token == self.run_identity,
                        TestRun.status == RunStatus.running,
                    )
                    .with_for_update()
                )
                if current is None:
                    raise ExecutionLeaseConflict(f"case run {self.run_id} was replaced or already finished")

    def check_case_action(self) -> None:
        """用独立的读事务检查编排器终态和当前投递租约，不沿用执行器的 ORM 缓存。"""
        from app.core.database import sync_session_factory
        from app.models.case import RunStatus, TestRun

        if self._lost.is_set():
            raise ExecutionLeaseConflict(f"case run {self.run_id} lost its lease")
        with sync_session_factory() as db:
            expires_at = db.scalar(
                select(ExecutionRunLease.expires_at)
                .join(TestRun, TestRun.id == ExecutionRunLease.run_id)
                .where(
                    ExecutionRunLease.task_type == "case",
                    ExecutionRunLease.run_id == self.run_id,
                    ExecutionRunLease.run_identity == self.run_identity,
                    ExecutionRunLease.lease_token == self.lease_token,
                    ExecutionRunLease.status == "active",
                    TestRun.identity_token == self.run_identity,
                    TestRun.status == RunStatus.running,
                )
            )
        if expires_at is None or _as_utc(expires_at) <= _utcnow():
            raise ExecutionLeaseConflict(f"case run {self.run_id} stopped or lost its lease before action")

    def _heartbeat_loop(self) -> None:
        from app.core.database import sync_session_factory

        while not self._stop.wait(self.heartbeat_interval):
            try:
                with sync_session_factory() as session:
                    owned = heartbeat_execution_run_lease(
                        session,
                        task_type=self.task_type,
                        run_id=self.run_id,
                        lease_token=self.lease_token,
                        ttl_seconds=settings.EXECUTION_RUN_LEASE_TTL_SECONDS,
                    )
                if not owned:
                    self._lost.set()
                    return
            except Exception:
                logger.exception("Execution lease heartbeat failed for %s run %s", self.task_type, self.run_id)

    def __exit__(self, exc_type, exc_value, traceback) -> bool | None:
        from app.core.database import sync_session_factory

        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self.heartbeat_interval + 1)
        try:
            with sync_session_factory() as session:
                released = release_execution_run_lease(
                    session,
                    task_type=self.task_type,
                    run_id=self.run_id,
                    lease_token=self.lease_token,
                )
                if exc_type is not None or self._lost.is_set() or not released:
                    _recover_run(session, self.task_type, self.run_id, force=True, run_identity=self.run_identity)
                    session.commit()
        except Exception:
            logger.exception("Execution lease finalization failed for %s run %s", self.task_type, self.run_id)
        return None


def execution_run_lease(
    task_type: str, run_id: int, celery_task: Any = None, *, run_identity: str | None = None
) -> ExecutionRunLeaseGuard:
    return ExecutionRunLeaseGuard(task_type, run_id, celery_task, run_identity=run_identity)


# 仅在领取用例的 Worker 协程中绑定，数据集、并发变体和 to_thread 自动继承所属的根租约。
current_case_lease: ContextVar[ExecutionRunLeaseGuard | None] = ContextVar("current_case_lease", default=None)


async def check_case_action() -> None:
    guard = current_case_lease.get()
    if guard is not None:
        await asyncio.to_thread(guard.check_case_action)
