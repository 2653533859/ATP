"""Transactional case, suite, plan and scheduled mobile intents with bounded publication.

Only never-attempted intents are claimed. Broker exceptions and expired claims
are uncertain, not automatically retried.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import Event, Thread
from typing import Any, Literal
from uuid import uuid4

from cryptography.fernet import InvalidToken
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.encryption import decrypt, encrypt
from app.models.execution_dispatch import ExecutionDispatch
from app.models.case import TestCase, TestRun
from app.models.mobile_special import MobileSpecialRun, MobileSpecialTask
from app.models.project import Module
from app.models.plan import PlanRun, TestPlan
from app.models.suite import SuiteRun, TestSuite

logger = logging.getLogger(__name__)
_stop = Event()
_wake = Event()
_thread: Thread | None = None
_CLAIM_TIMEOUT = timedelta(minutes=5)
_RECONCILE_INTERVAL_SEC = 20.0
_last_reconcile_at: float = 0.0


def _mode() -> str:
    return "server"


def _session() -> Session:
    from app.core.database import sync_session_factory

    return sync_session_factory()


def delivery_target(task_name: str) -> tuple[Any, Any]:
    """返回执行模型及其项目归属查询，发布和消费共用同一映射。"""
    if task_name == "run_mobile_special_task":
        return MobileSpecialRun, select(MobileSpecialRun.id).join(
            MobileSpecialTask, MobileSpecialTask.id == MobileSpecialRun.task_id
        )
    if task_name == "run_test_suite":
        return SuiteRun, select(SuiteRun.id).join(TestSuite, TestSuite.id == SuiteRun.suite_id)
    if task_name == "run_test_plan":
        return PlanRun, select(PlanRun.id).join(TestPlan, TestPlan.id == PlanRun.plan_id)
    if task_name == "run_test_case":
        return TestRun, select(TestRun.id).join(TestCase, TestCase.id == TestRun.case_id).join(
            Module, Module.id == TestCase.module_id
        )
    raise _DispatchRejected("UNSUPPORTED_TASK")


def owned_run_query(task_name: str, project_id: int) -> Any:
    _, query = delivery_target(task_name)
    owner: Any = {
        "run_test_suite": TestSuite,
        "run_test_plan": TestPlan,
        "run_test_case": Module,
        "run_mobile_special_task": MobileSpecialTask,
    }[task_name]
    return query.where(owner.project_id == project_id)


def record_suite_dispatch(
    db: AsyncSession, *, run: SuiteRun, project_id: int, extra_vars: dict, queue: str
) -> ExecutionDispatch:
    return record_dispatch(
        db, run=run, task_name="run_test_suite", project_id=project_id, extra_vars=extra_vars, queue=queue
    )


def record_dispatch(
    db: AsyncSession,
    *,
    run: SuiteRun | PlanRun | TestRun | MobileSpecialRun,
    task_name: str,
    project_id: int,
    extra_vars: dict,
    queue: str,
) -> ExecutionDispatch:
    """Add to the caller's transaction; never commit or publish here."""
    if not run.id or run.status != "pending":
        raise ValueError("dispatch requires a flushed pending run")
    if not queue or len(queue) > 128 or queue.strip().startswith("client:"):
        raise ValueError("invalid execution queue configuration")
    args: list[Any]
    if isinstance(run, MobileSpecialRun):
        # Mobile workers accept a single run ID. Bind the intent to this schedule's snapshot.
        identity = (run.config_snapshot or {}).get("_schedule_identity")
        args = [run.id]
    else:
        identity = run.identity_token
        args = [run.id, extra_vars, run.trace_id]
    if not identity:
        raise ValueError("dispatch requires a flushed pending run")
    intent = ExecutionDispatch(
        project_id=project_id,
        run_id=run.id,
        run_identity=identity,
        task_name=task_name,
        queue=queue,
        mode=_mode(),
        args_ciphertext=encrypt(json.dumps(args, ensure_ascii=False)),
    )
    db.add(intent)
    return intent


async def stage_execution(
    db: AsyncSession,
    *,
    task_name: str,
    run: TestRun | PlanRun | SuiteRun,
    project_id: int,
    extra_vars: dict,
    queue: str,
) -> None:
    """将运行与加密投递意图放入调用方的同一事务。"""
    db.add(run)
    await db.flush()
    record_dispatch(db, task_name=task_name, run=run, project_id=project_id, extra_vars=extra_vars, queue=queue)


async def get_suite_dispatch(db: AsyncSession, run: SuiteRun | PlanRun) -> ExecutionDispatch | None:
    return await db.scalar(
        select(ExecutionDispatch).where(
            ExecutionDispatch.task_name == ("run_test_plan" if isinstance(run, PlanRun) else "run_test_suite"),
            ExecutionDispatch.run_id == run.id,
            ExecutionDispatch.run_identity == run.identity_token,
        )
    )


class _DispatchRejected(ValueError):
    def __init__(self, code: str, state: Literal["blocked", "skipped"] = "blocked") -> None:
        super().__init__(code)
        self.code = code
        self.state = state


@dataclass(frozen=True)
class _Publication:
    id: str
    claim_token: str
    task_name: str
    queue: str
    run_identity: str
    args: tuple[Any, ...] = field(repr=False)


def _prepare(db: Session, intent: ExecutionDispatch) -> tuple[Any, ...]:
    model, _ = delivery_target(intent.task_name)
    if not intent.queue or len(intent.queue) > 128 or intent.queue.strip().startswith("client:"):
        raise _DispatchRejected("INVALID_QUEUE")
    run = db.get(model, intent.run_id)
    if run is None:
        raise _DispatchRejected("RESOURCE_MISSING", "skipped")
    mobile = isinstance(run, MobileSpecialRun)
    identity = (run.config_snapshot or {}).get("_schedule_identity") if mobile else run.identity_token
    if not intent.run_identity or identity != intent.run_identity:
        raise _DispatchRejected("RESOURCE_CHANGED")
    if db.scalar(owned_run_query(intent.task_name, intent.project_id).where(model.id == run.id)) is None:
        raise _DispatchRejected("PROJECT_CHANGED")
    if run.status != "pending":
        raise _DispatchRejected("RUN_NOT_PENDING", "skipped")
    try:
        args = json.loads(decrypt(intent.args_ciphertext))
    except (InvalidToken, ValueError, TypeError, UnicodeError):
        raise _DispatchRejected("PAYLOAD_INVALID") from None
    if mobile:
        if args != [intent.run_id] or type(args[0]) is not int:
            raise _DispatchRejected("PAYLOAD_INVALID")
        return (run.id,)
    if (
        not isinstance(args, list)
        or len(args) != 3
        or type(args[0]) is not int
        or args[0] != intent.run_id
        or not isinstance(args[1], dict)
        or (args[2] is not None and not isinstance(args[2], str))
    ):
        raise _DispatchRejected("PAYLOAD_INVALID")
    return tuple(args)


def _outcome(db: Session, intent_id: str, token: str, status: str, error_code: str | None = None) -> None:
    now = datetime.now(timezone.utc)
    db.execute(
        update(ExecutionDispatch)
        .where(
            ExecutionDispatch.id == intent_id,
            ExecutionDispatch.claim_token == token,
            ExecutionDispatch.status.in_(["publishing", "uncertain"]),
        )
        .values(
            status=status,
            error_code=error_code,
            submitted_at=now if status == "submitted" else None,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )


def process_next_dispatch() -> bool:
    """Claim one pending intent; at most one publisher wins the compare-and-set."""
    publication: _Publication | None = None
    with _session() as db:
        intent = db.scalar(
            select(ExecutionDispatch)
            .where(ExecutionDispatch.mode == _mode(), ExecutionDispatch.status == "pending")
            .order_by(ExecutionDispatch.created_at, ExecutionDispatch.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if intent is None:
            return False
        token = uuid4().hex
        claimed = db.execute(
            update(ExecutionDispatch)
            .where(
                ExecutionDispatch.id == intent.id,
                ExecutionDispatch.mode == _mode(),
                ExecutionDispatch.status == "pending",
            )
            .values(
                status="publishing",
                claim_token=token,
                claimed_at=datetime.now(timezone.utc),
                attempt_count=ExecutionDispatch.attempt_count + 1,
                error_code=None,
            )
            .execution_options(synchronize_session=False)
        )
        if not getattr(claimed, "rowcount", 0):
            db.rollback()
            return False
        try:
            args = _prepare(db, intent)
            publication = _Publication(intent.id, token, intent.task_name, intent.queue, intent.run_identity, args)
        except _DispatchRejected as exc:
            _outcome(db, intent.id, token, exc.state, exc.code)
        # Server claims commit BEFORE publication so an uncertain send is never
        # rolled back into pending and automatically published a second time.
        db.commit()
    if publication is None:
        return True
    try:
        from app.worker.celery_app import celery_app

        celery_app.send_task(
            publication.task_name,
            args=publication.args,
            queue=publication.queue,
            task_id=publication.id,
            # Preserve each task's positional arguments for older consumers.
            headers={"atp_dispatch_id": publication.id, "atp_run_identity": publication.run_identity},
            retry=False,
        )
    except Exception:
        with _session() as db:
            _outcome(db, publication.id, publication.claim_token, "uncertain", "BROKER_RESULT_UNKNOWN")
            db.commit()
        logger.warning("Execution dispatch %s requires broker/result verification", publication.id)
    else:
        with _session() as db:
            _outcome(db, publication.id, publication.claim_token, "submitted")
            db.commit()
    return True


def reconcile_expired_publications() -> None:
    """An expired claim may already be accepted; preserve that uncertainty."""
    with _session() as db:
        db.execute(
            update(ExecutionDispatch)
            .where(
                ExecutionDispatch.mode == _mode(),
                ExecutionDispatch.status == "publishing",
                ExecutionDispatch.claimed_at < datetime.now(timezone.utc) - _CLAIM_TIMEOUT,
            )
            .values(status="uncertain", error_code="PUBLICATION_TIMEOUT")
            .execution_options(synchronize_session=False)
        )
        db.commit()


def _loop() -> None:
    global _last_reconcile_at
    while not _stop.is_set():
        try:
            now_mono = time.monotonic()
            if (now_mono - _last_reconcile_at) >= _RECONCILE_INTERVAL_SEC:
                reconcile_expired_publications()
                _last_reconcile_at = now_mono
            if process_next_dispatch():
                continue
        except Exception:
            # No exception payload: database/broker errors can include secrets.
            logger.warning("Execution dispatch polling failed; verify migration and database connectivity")
            _stop.wait(5)
        _wake.wait(1)
        _wake.clear()


def wake_dispatcher() -> None:
    _wake.set()


def start_dispatcher() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    # Fail startup if the required migration is missing instead of silently
    # returning a healthy API while all new suite runs remain undeliverable.
    with _session() as db:
        from app.models.execution_run_lease import ExecutionRunLease

        db.execute(
            select(ExecutionDispatch.id, ExecutionDispatch.execution_token, ExecutionDispatch.accepted_at).limit(0)
        )
        db.execute(select(ExecutionRunLease.run_identity).limit(0))
        from app.models.group_run_child import GroupRunChild
        from app.models.plan import PlanRun

        db.execute(select(GroupRunChild.id).limit(0))
        db.execute(select(SuiteRun.cancel_requested_at).limit(0))
        db.execute(select(TestRun.identity_token).limit(0))
        db.execute(select(PlanRun.cancel_requested_at, PlanRun.identity_token).limit(0))
    _stop.clear()
    _wake.clear()
    _thread = Thread(target=_loop, name="atp-execution-dispatch", daemon=True)
    _thread.start()


def stop_dispatcher() -> None:
    _stop.set()
    _wake.set()
    if _thread:
        _thread.join(timeout=5)
