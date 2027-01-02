"""工作台包 - 共享常量、筛选辅助与通用对象查询。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus, TestCase, TestRun
from app.models.mobile_special import MobileSpecialRun, MobileSpecialTask
from app.models.performance import PerformanceRun
from app.models.plan import PlanRun, TestPlan
from app.models.project import Module
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User
from app.models.workbench import WorkbenchArchivedTask
from app.schemas.workbench import WorkbenchTaskItem, WorkbenchTaskType
from app.services.execution_state import EXECUTION_STATE_POLICIES, can_execute_action
from app.services.project_scope import scope_to_visible_projects

_TASK_TYPES = {"case", "suite", "plan", "android", "performance"}
_ACTIVE_STATUSES = set().union(*(policy.active for policy in EXECUTION_STATE_POLICIES.values()))
# 同一个 cancelled 在不同执行类型中的待办语义不同，不能取并集后再按枚举筛选。
_FAILED_STATUSES: dict[str, frozenset[str]] = {
    domain: policy.failed for domain, policy in EXECUTION_STATE_POLICIES.items()
}
_STATUS_VALUES_BY_TYPE = {domain: policy.statuses for domain, policy in EXECUTION_STATE_POLICIES.items()}
StatusFilter = str | set[str] | dict[str, frozenset[str]] | None


def _enum_value(value: Any) -> str:
    return str(getattr(value, "value", value))


def _project_filter(stmt, project_column, user: User, project_id: int | None):
    return scope_to_visible_projects(stmt, project_column, user, project_id)


def _apply_status_filter(stmt, status_column, status_filter: StatusFilter):
    if status_filter is None:
        return stmt
    if isinstance(status_filter, (set, frozenset, list, tuple)):
        if not status_filter:
            return stmt.where(false())
        return stmt.where(status_column.in_(status_filter))
    return stmt.where(status_column == status_filter)


def _apply_case_status_filter(stmt, status_filter: StatusFilter):
    stmt = _apply_status_filter(stmt, TestRun.status, status_filter)
    if status_filter == _FAILED_STATUSES["case"]:
        # 仅排除套件主动停止连带取消的用例。按 cancelled 列表查询仍能找到它们。
        stmt = stmt.where(or_(TestRun.status != RunStatus.cancelled, TestRun.suite_cancel_requested.is_(False)))
    return stmt


def _status_filter_for_type(status_filter: StatusFilter, task_type: str) -> StatusFilter:
    """Keep status literals valid for the enum used by a task domain.

    The workbench aggregates several tables, but their PostgreSQL enums are
    intentionally different.  Passing the union of all terminal statuses to
    every table makes PostgreSQL reject a query before it can return an empty
    result (for example, ``TestRun.status IN ('stopped')``).
    """

    if status_filter is None:
        return None
    if isinstance(status_filter, dict):
        return set(status_filter[task_type])
    allowed = _STATUS_VALUES_BY_TYPE[task_type]
    if isinstance(status_filter, (set, frozenset, list, tuple)):
        return {str(value) for value in status_filter if str(value) in allowed}
    return status_filter if status_filter in allowed else set()


def _apply_archived_filter(stmt: Any, run_id_column: Any, task_type: str, archived_filter: str | None) -> Any:
    if archived_filter == "exclude":
        archived_subq = select(WorkbenchArchivedTask.run_id).where(WorkbenchArchivedTask.task_type == task_type)
        return stmt.where(run_id_column.not_in(archived_subq))
    if archived_filter == "only":
        archived_subq = select(WorkbenchArchivedTask.run_id).where(WorkbenchArchivedTask.task_type == task_type)
        return stmt.where(run_id_column.in_(archived_subq))
    return stmt


def _task_item(
    *,
    task_type: WorkbenchTaskType,
    run_id: int,
    source_id: int,
    project_id: int | None,
    project_name: str | None,
    project_archived: bool = False,
    name: str,
    status_value: Any,
    created_at: datetime | None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    duration_ms: int | None = None,
    error_message: str | None = None,
    detail_path: str,
    metadata: dict | None = None,
) -> WorkbenchTaskItem:
    status = _enum_value(status_value)
    can_retry = not project_archived and can_execute_action(task_type, status, "retry")
    can_stop = not project_archived and can_execute_action(task_type, status, "stop")

    return WorkbenchTaskItem(
        id=f"{task_type}:{run_id}",
        task_type=task_type,
        run_id=run_id,
        source_id=source_id,
        project_id=project_id,
        project_name=project_name,
        project_archived=project_archived,
        name=name,
        status=status,
        created_at=created_at,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=duration_ms,
        error_message=error_message,
        detail_path=detail_path,
        can_retry=can_retry,
        can_stop=can_stop,
        metadata=metadata or {},
    )


async def _workbench_task_project_id(db: AsyncSession, task_type: WorkbenchTaskType, run_id: int) -> int | None:
    """Resolve the project before dispatching a cross-domain diagnosis request."""

    if task_type == "case":
        run = await db.get(TestRun, run_id)
        case = await db.get(TestCase, run.case_id) if run else None
        module = await db.get(Module, case.module_id) if case else None
        return module.project_id if module else None
    if task_type == "suite":
        run = await db.get(SuiteRun, run_id)
        suite = await db.get(TestSuite, run.suite_id) if run else None
        return suite.project_id if suite else None
    if task_type == "plan":
        run = await db.get(PlanRun, run_id)
        plan = await db.get(TestPlan, run.plan_id) if run else None
        return plan.project_id if plan else None
    if task_type == "android":
        run = await db.get(MobileSpecialRun, run_id)
        task = await db.get(MobileSpecialTask, run.task_id) if run else None
        return task.project_id if task else None
    run = await db.get(PerformanceRun, run_id)
    return run.project_id if run else None


async def _workbench_task_status(db: AsyncSession, task_type: WorkbenchTaskType, run_id: int) -> str | None:
    model: Any = {
        "case": TestRun,
        "suite": SuiteRun,
        "plan": PlanRun,
        "android": MobileSpecialRun,
        "performance": PerformanceRun,
    }[task_type]
    run: Any = await db.get(model, run_id)
    return _enum_value(run.status) if run is not None else None


def _snapshot_user(user: User) -> User:
    """Detach user scalar fields from db session so per-item rollback cannot expire current_user."""
    if not isinstance(user, User):
        return user
    return User(**{column.key: getattr(user, column.key) for column in User.__table__.columns})


async def _safe_rollback(db: AsyncSession) -> None:
    if hasattr(db, "rollback"):
        try:
            await db.rollback()
        except Exception:
            pass
