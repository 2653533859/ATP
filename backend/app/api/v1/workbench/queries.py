"""工作台包 - 任务与待办聚合查询端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.workbench`` 模块访问。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.workbench as _wb
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.case import TestCase, TestRun
from app.models.device import Device, DeviceStatus
from app.models.mobile_special import MobileSpecialRun, MobileSpecialTask
from app.models.performance import PerformanceRun, PerformanceTest
from app.models.plan import PlanRun, ScheduleType, TestPlan
from app.models.project import Module, Project
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject
from app.models.workbench import WorkbenchArchivedTask, WorkbenchTodoSnooze
from app.schemas.workbench import (
    WorkbenchOverviewOut,
    WorkbenchTaskItem,
    WorkbenchTaskPageOut,
    WorkbenchTodoItem,
)

from .common import (
    StatusFilter,
    _ACTIVE_STATUSES,
    _FAILED_STATUSES,
    _TASK_TYPES,
    _apply_archived_filter,
    _apply_case_status_filter,
    _apply_status_filter,
    _enum_value,
    _project_filter,
    _status_filter_for_type,
    _task_item,
)

router = APIRouter(tags=["工作台"])


async def _collect_case_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    limit: int,
    archived_filter: str | None = None,
    exclude_run_ids: set[int] | None = None,
    only_run_ids: set[int] | None = None,
) -> tuple[list[WorkbenchTaskItem], bool]:
    if only_run_ids is not None and not only_run_ids:
        return [], False
    stmt = (
        select(TestRun, TestCase.name, Module.project_id, Project.name, Project.status)
        .join(TestCase, TestRun.case_id == TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .join(Project, Module.project_id == Project.id)
    )
    stmt = _project_filter(stmt, Module.project_id, user, project_id)
    stmt = _apply_case_status_filter(stmt, status_filter)
    stmt = _apply_archived_filter(stmt, TestRun.id, "case", archived_filter)
    if exclude_run_ids:
        stmt = stmt.where(TestRun.id.not_in(exclude_run_ids))
    if only_run_ids is not None:
        stmt = stmt.where(TestRun.id.in_(only_run_ids))
    rows = (await db.execute(stmt.order_by(TestRun.created_at.desc(), TestRun.id.desc()).limit(limit + 1))).all()
    has_more = len(rows) > limit
    items = [
        _task_item(
            task_type="case",
            run_id=run.id,
            source_id=run.case_id,
            project_id=case_project_id,
            project_name=project_name,
            project_archived=project_status == "archived",
            name=case_name,
            status_value=run.status,
            created_at=run.created_at,
            duration_ms=run.duration_ms,
            error_message=run.error_message,
            detail_path=f"/runs/{run.id}?project_id={case_project_id}",
            metadata={
                "case_id": run.case_id,
                "suite_cancel_requested": bool(getattr(run, "suite_cancel_requested", False)),
            },
        )
        for run, case_name, case_project_id, project_name, project_status in rows[:limit]
    ]
    return items, has_more


async def _collect_suite_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    limit: int,
    archived_filter: str | None = None,
    exclude_run_ids: set[int] | None = None,
    only_run_ids: set[int] | None = None,
) -> tuple[list[WorkbenchTaskItem], bool]:
    if only_run_ids is not None and not only_run_ids:
        return [], False
    stmt = (
        select(SuiteRun, TestSuite.name, TestSuite.project_id, Project.name, Project.status)
        .join(TestSuite, SuiteRun.suite_id == TestSuite.id)
        .join(Project, TestSuite.project_id == Project.id)
    )
    stmt = _project_filter(stmt, TestSuite.project_id, user, project_id)
    stmt = _apply_status_filter(stmt, SuiteRun.status, status_filter)
    stmt = _apply_archived_filter(stmt, SuiteRun.id, "suite", archived_filter)
    if exclude_run_ids:
        stmt = stmt.where(SuiteRun.id.not_in(exclude_run_ids))
    if only_run_ids is not None:
        stmt = stmt.where(SuiteRun.id.in_(only_run_ids))
    rows = (await db.execute(stmt.order_by(SuiteRun.created_at.desc(), SuiteRun.id.desc()).limit(limit + 1))).all()
    has_more = len(rows) > limit
    items = [
        _task_item(
            task_type="suite",
            run_id=run.id,
            source_id=run.suite_id,
            project_id=suite_project_id,
            project_name=project_name,
            project_archived=project_status == "archived",
            name=suite_name,
            status_value=run.status,
            created_at=run.created_at,
            duration_ms=run.duration_ms,
            error_message=run.error_message,
            detail_path=f"/suites?project_id={suite_project_id}&run_id={run.id}",
            metadata={"suite_id": run.suite_id},
        )
        for run, suite_name, suite_project_id, project_name, project_status in rows[:limit]
    ]
    return items, has_more


async def _collect_plan_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    limit: int,
    archived_filter: str | None = None,
    exclude_run_ids: set[int] | None = None,
    only_run_ids: set[int] | None = None,
) -> tuple[list[WorkbenchTaskItem], bool]:
    if only_run_ids is not None and not only_run_ids:
        return [], False
    stmt = (
        select(PlanRun, TestPlan.name, TestPlan.project_id, Project.name, Project.status)
        .join(TestPlan, PlanRun.plan_id == TestPlan.id)
        .join(Project, TestPlan.project_id == Project.id)
    )
    stmt = _project_filter(stmt, TestPlan.project_id, user, project_id)
    stmt = _apply_status_filter(stmt, PlanRun.status, status_filter)
    stmt = _apply_archived_filter(stmt, PlanRun.id, "plan", archived_filter)
    if exclude_run_ids:
        stmt = stmt.where(PlanRun.id.not_in(exclude_run_ids))
    if only_run_ids is not None:
        stmt = stmt.where(PlanRun.id.in_(only_run_ids))
    rows = (await db.execute(stmt.order_by(PlanRun.created_at.desc(), PlanRun.id.desc()).limit(limit + 1))).all()
    has_more = len(rows) > limit
    items = [
        _task_item(
            task_type="plan",
            run_id=run.id,
            source_id=run.plan_id,
            project_id=plan_project_id,
            project_name=project_name,
            project_archived=project_status == "archived",
            name=plan_name,
            status_value=run.status,
            created_at=run.created_at,
            duration_ms=run.duration_ms,
            error_message=run.error_message,
            detail_path=f"/plans?project_id={plan_project_id}&run_id={run.id}",
            metadata={"plan_id": run.plan_id},
        )
        for run, plan_name, plan_project_id, project_name, project_status in rows[:limit]
    ]
    return items, has_more


async def _collect_android_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    limit: int,
    archived_filter: str | None = None,
    exclude_run_ids: set[int] | None = None,
    only_run_ids: set[int] | None = None,
) -> tuple[list[WorkbenchTaskItem], bool]:
    if only_run_ids is not None and not only_run_ids:
        return [], False
    stmt = (
        select(MobileSpecialRun, MobileSpecialTask.name, MobileSpecialTask.project_id, Project.name, Project.status)
        .join(MobileSpecialTask, MobileSpecialRun.task_id == MobileSpecialTask.id)
        .join(Project, MobileSpecialTask.project_id == Project.id)
    )
    stmt = _project_filter(stmt, MobileSpecialTask.project_id, user, project_id)
    stmt = _apply_status_filter(stmt, MobileSpecialRun.status, status_filter)
    stmt = _apply_archived_filter(stmt, MobileSpecialRun.id, "android", archived_filter)
    if exclude_run_ids:
        stmt = stmt.where(MobileSpecialRun.id.not_in(exclude_run_ids))
    if only_run_ids is not None:
        stmt = stmt.where(MobileSpecialRun.id.in_(only_run_ids))
    rows = (
        await db.execute(stmt.order_by(MobileSpecialRun.created_at.desc(), MobileSpecialRun.id.desc()).limit(limit + 1))
    ).all()
    has_more = len(rows) > limit
    items = [
        _task_item(
            task_type="android",
            run_id=run.id,
            source_id=run.task_id,
            project_id=task_project_id,
            project_name=project_name,
            project_archived=project_status == "archived",
            name=task_name,
            status_value=run.status,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            duration_ms=run.duration_ms,
            error_message=(run.summary_json or {}).get("error_message") if isinstance(run.summary_json, dict) else None,
            detail_path=f"/mobile-special/reports/{run.id}?project_id={task_project_id}",
            metadata={"task_id": run.task_id, "task_type": _enum_value(run.task_type)},
        )
        for run, task_name, task_project_id, project_name, project_status in rows[:limit]
    ]
    return items, has_more


async def _collect_performance_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    limit: int,
    archived_filter: str | None = None,
    exclude_run_ids: set[int] | None = None,
    only_run_ids: set[int] | None = None,
) -> tuple[list[WorkbenchTaskItem], bool]:
    if only_run_ids is not None and not only_run_ids:
        return [], False
    stmt = (
        select(
            PerformanceRun,
            PerformanceTest.name,
            PerformanceTest.executor,
            PerformanceRun.project_id,
            Project.name,
            Project.status,
        )
        .join(PerformanceTest, PerformanceRun.performance_test_id == PerformanceTest.id)
        .join(Project, PerformanceRun.project_id == Project.id)
    )
    stmt = _project_filter(stmt, PerformanceRun.project_id, user, project_id)
    stmt = _apply_status_filter(stmt, PerformanceRun.status, status_filter)
    stmt = _apply_archived_filter(stmt, PerformanceRun.id, "performance", archived_filter)
    if exclude_run_ids:
        stmt = stmt.where(PerformanceRun.id.not_in(exclude_run_ids))
    if only_run_ids is not None:
        stmt = stmt.where(PerformanceRun.id.in_(only_run_ids))
    rows = (
        await db.execute(stmt.order_by(PerformanceRun.created_at.desc(), PerformanceRun.id.desc()).limit(limit + 1))
    ).all()
    has_more = len(rows) > limit
    items = [
        _task_item(
            task_type="performance",
            run_id=run.id,
            source_id=run.performance_test_id,
            project_id=run_project_id,
            project_name=project_name,
            project_archived=project_status == "archived",
            name=test_name,
            status_value=run.status,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            duration_ms=run.duration_ms,
            error_message=run.error_message,
            detail_path=f"/system/performance?project_id={run_project_id}&run_id={run.id}",
            metadata={"performance_test_id": run.performance_test_id, "executor": test_executor},
        )
        for run, test_name, test_executor, run_project_id, project_name, project_status in rows[:limit]
    ]
    return items, has_more


async def _collect_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    task_type: str | None,
    limit: int,
    offset: int = 0,
    archived_filter: str | None = None,
    exclude_run_ids: dict[str, set[int]] | None = None,
    only_run_ids: dict[str, set[int]] | None = None,
) -> tuple[list[WorkbenchTaskItem], bool]:
    collectors = {
        "case": _wb._collect_case_tasks,
        "suite": _wb._collect_suite_tasks,
        "plan": _wb._collect_plan_tasks,
        "android": _wb._collect_android_tasks,
        "performance": _wb._collect_performance_tasks,
    }
    selected = [task_type] if task_type else list(collectors)
    collected: list[WorkbenchTaskItem] = []
    has_more = False
    per_type_limit = min(limit + offset, 1200)
    for selected_type in selected:
        if only_run_ids is not None and not only_run_ids.get(selected_type):
            continue
        kwargs: dict[str, Any] = {}
        if archived_filter is not None:
            kwargs["archived_filter"] = archived_filter
        if exclude_run_ids and exclude_run_ids.get(selected_type):
            kwargs["exclude_run_ids"] = exclude_run_ids[selected_type]
        if only_run_ids and only_run_ids.get(selected_type):
            kwargs["only_run_ids"] = only_run_ids[selected_type]

        collector_fn = collectors[selected_type]
        items, source_has_more = await collector_fn(
            db,
            user,
            project_id,
            _status_filter_for_type(status_filter, selected_type),
            per_type_limit,
            **kwargs,
        )
        collected.extend(items)
        has_more = has_more or source_has_more

    if archived_filter in {"only", "all"}:
        task_keys = [(item.task_type, item.run_id) for item in collected]
        if task_keys:
            archived_stmt = select(
                WorkbenchArchivedTask.task_type,
                WorkbenchArchivedTask.run_id,
                WorkbenchArchivedTask.archived_at,
            ).where(
                or_(
                    *(
                        and_(WorkbenchArchivedTask.task_type == t_type, WorkbenchArchivedTask.run_id == r_id)
                        for t_type, r_id in set(task_keys)
                    )
                )
            )
            archived_rows = (await db.execute(archived_stmt)).all()
            archived_map = {(row[0], row[1]): row[2] for row in archived_rows}

            for item in collected:
                key = (item.task_type, item.run_id)
                if key in archived_map:
                    item.is_archived = True
                    item.archived_at = archived_map[key]

    collected.sort(key=lambda item: item.created_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    page_end = offset + limit
    if len(collected) > page_end:
        has_more = True
    page = collected[offset:page_end]
    await _wb._apply_task_action_permissions(db, user, page)
    return page, has_more


async def _apply_task_action_permissions(
    db: AsyncSession,
    user: User,
    tasks: list[WorkbenchTaskItem],
) -> None:
    """Mask state-level actions that the current user cannot actually execute."""
    actionable_tasks = [task for task in tasks if task.can_retry or task.can_stop]
    project_ids = {task.project_id for task in actionable_tasks if task.project_id is not None}
    if not project_ids:
        return

    if user.role == UserRole.admin:
        stmt = select(Project.id).where(Project.id.in_(project_ids), Project.status != "archived")
    else:
        stmt = (
            select(UserProject.project_id)
            .join(Project, Project.id == UserProject.project_id)
            .where(
                UserProject.user_id == user.id,
                UserProject.project_id.in_(project_ids),
                UserProject.role.in_([ProjectRole.owner, ProjectRole.editor]),
                Project.status != "archived",
            )
        )
    writable_project_ids = set((await db.execute(stmt)).scalars().all())
    can_operate_special = user.role in {UserRole.admin, UserRole.engineer}
    for task in actionable_tasks:
        if task.project_id not in writable_project_ids:
            task.can_retry = False
            task.can_stop = False
        elif task.task_type in {"android", "performance"} and not can_operate_special:
            task.can_retry = False
            task.can_stop = False


async def _count_tasks(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    status_filter: StatusFilter,
    task_type: str | None,
    archived_filter: str | None = None,
    exclude_run_ids: dict[str, set[int]] | None = None,
    only_run_ids: dict[str, set[int]] | None = None,
) -> int:
    selected = [task_type] if task_type else ["case", "suite", "plan", "android", "performance"]
    total = 0
    if "case" in selected and (only_run_ids is None or only_run_ids.get("case")):
        stmt = (
            select(func.count(TestRun.id))
            .join(TestCase, TestRun.case_id == TestCase.id)
            .join(Module, TestCase.module_id == Module.id)
        )
        stmt = _project_filter(stmt, Module.project_id, user, project_id)
        stmt = _apply_case_status_filter(stmt, _status_filter_for_type(status_filter, "case"))
        stmt = _apply_archived_filter(stmt, TestRun.id, "case", archived_filter)
        if exclude_run_ids and exclude_run_ids.get("case"):
            stmt = stmt.where(TestRun.id.not_in(exclude_run_ids["case"]))
        if only_run_ids and only_run_ids.get("case"):
            stmt = stmt.where(TestRun.id.in_(only_run_ids["case"]))
        total += int((await db.execute(stmt)).scalar_one() or 0)
    if "suite" in selected and (only_run_ids is None or only_run_ids.get("suite")):
        stmt = select(func.count(SuiteRun.id)).join(TestSuite, SuiteRun.suite_id == TestSuite.id)
        stmt = _project_filter(stmt, TestSuite.project_id, user, project_id)
        stmt = _apply_status_filter(stmt, SuiteRun.status, _status_filter_for_type(status_filter, "suite"))
        stmt = _apply_archived_filter(stmt, SuiteRun.id, "suite", archived_filter)
        if exclude_run_ids and exclude_run_ids.get("suite"):
            stmt = stmt.where(SuiteRun.id.not_in(exclude_run_ids["suite"]))
        if only_run_ids and only_run_ids.get("suite"):
            stmt = stmt.where(SuiteRun.id.in_(only_run_ids["suite"]))
        total += int((await db.execute(stmt)).scalar_one() or 0)
    if "plan" in selected and (only_run_ids is None or only_run_ids.get("plan")):
        stmt = select(func.count(PlanRun.id)).join(TestPlan, PlanRun.plan_id == TestPlan.id)
        stmt = _project_filter(stmt, TestPlan.project_id, user, project_id)
        stmt = _apply_status_filter(stmt, PlanRun.status, _status_filter_for_type(status_filter, "plan"))
        stmt = _apply_archived_filter(stmt, PlanRun.id, "plan", archived_filter)
        if exclude_run_ids and exclude_run_ids.get("plan"):
            stmt = stmt.where(PlanRun.id.not_in(exclude_run_ids["plan"]))
        if only_run_ids and only_run_ids.get("plan"):
            stmt = stmt.where(PlanRun.id.in_(only_run_ids["plan"]))
        total += int((await db.execute(stmt)).scalar_one() or 0)
    if "android" in selected and (only_run_ids is None or only_run_ids.get("android")):
        stmt = select(func.count(MobileSpecialRun.id)).join(
            MobileSpecialTask, MobileSpecialRun.task_id == MobileSpecialTask.id
        )
        stmt = _project_filter(stmt, MobileSpecialTask.project_id, user, project_id)
        stmt = _apply_status_filter(
            stmt,
            MobileSpecialRun.status,
            _status_filter_for_type(status_filter, "android"),
        )
        stmt = _apply_archived_filter(stmt, MobileSpecialRun.id, "android", archived_filter)
        if exclude_run_ids and exclude_run_ids.get("android"):
            stmt = stmt.where(MobileSpecialRun.id.not_in(exclude_run_ids["android"]))
        if only_run_ids and only_run_ids.get("android"):
            stmt = stmt.where(MobileSpecialRun.id.in_(only_run_ids["android"]))
        total += int((await db.execute(stmt)).scalar_one() or 0)
    if "performance" in selected and (only_run_ids is None or only_run_ids.get("performance")):
        stmt = select(func.count(PerformanceRun.id)).join(
            PerformanceTest, PerformanceRun.performance_test_id == PerformanceTest.id
        )
        stmt = _project_filter(stmt, PerformanceRun.project_id, user, project_id)
        stmt = _apply_status_filter(
            stmt,
            PerformanceRun.status,
            _status_filter_for_type(status_filter, "performance"),
        )
        stmt = _apply_archived_filter(stmt, PerformanceRun.id, "performance", archived_filter)
        if exclude_run_ids and exclude_run_ids.get("performance"):
            stmt = stmt.where(PerformanceRun.id.not_in(exclude_run_ids["performance"]))
        if only_run_ids and only_run_ids.get("performance"):
            stmt = stmt.where(PerformanceRun.id.in_(only_run_ids["performance"]))
        total += int((await db.execute(stmt)).scalar_one() or 0)
    return total


async def _get_active_snooze_map(
    db: AsyncSession,
    user: User,
    project_id: int | None,
) -> dict[str, WorkbenchTodoSnooze]:
    now_utc = datetime.now(timezone.utc)
    snooze_stmt = select(WorkbenchTodoSnooze).where(
        WorkbenchTodoSnooze.user_id == user.id,
        or_(WorkbenchTodoSnooze.snoozed_until.is_(None), WorkbenchTodoSnooze.snoozed_until > now_utc),
    )
    if project_id is not None:
        snooze_stmt = snooze_stmt.where(
            or_(WorkbenchTodoSnooze.project_id.is_(None), WorkbenchTodoSnooze.project_id == project_id)
        )
    rows = (await db.execute(snooze_stmt)).scalars().all()
    return {row.todo_id: row for row in rows}


def _parse_snoozed_targets(active_ids: set[str]) -> dict[str, Any]:
    reviews = {int(x.split(":")[1]) for x in active_ids if x.startswith("review:") and x.split(":")[1].isdigit()}
    plans = {int(x.split(":")[1]) for x in active_ids if x.startswith("overdue-plan:") and x.split(":")[1].isdigit()}
    devices = {int(x.split(":")[1]) for x in active_ids if x.startswith("device:") and x.split(":")[1].isdigit()}
    failed_by_type: dict[str, set[int]] = {}
    for x in active_ids:
        if x.startswith("failed-run:"):
            parts = x.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                failed_by_type.setdefault(parts[1], set()).add(int(parts[2]))
    return {
        "reviews": reviews,
        "plans": plans,
        "devices": devices,
        "failed_by_type": failed_by_type,
    }


async def _count_todos(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    snooze_filter: str | None = None,
) -> dict[str, int]:
    active_snooze_map: dict[str, WorkbenchTodoSnooze] = {}
    targets: dict[str, Any] = {"reviews": set(), "plans": set(), "devices": set(), "failed_by_type": {}}
    if snooze_filter in {"only", "exclude", "all"}:
        active_snooze_map = await _get_active_snooze_map(db, user, project_id)
        targets = _parse_snoozed_targets(set(active_snooze_map.keys()))

    review_stmt = (
        select(func.count(TestCase.id))
        .join(Module, TestCase.module_id == Module.id)
        .where(TestCase.review_status == "pending")
    )
    review_stmt = _project_filter(review_stmt, Module.project_id, user, project_id)
    if snooze_filter == "exclude" and targets["reviews"]:
        review_stmt = review_stmt.where(TestCase.id.not_in(targets["reviews"]))
    elif snooze_filter == "only":
        if not targets["reviews"]:
            review_stmt = review_stmt.where(false())
        else:
            review_stmt = review_stmt.where(TestCase.id.in_(targets["reviews"]))
    pending_reviews = int((await db.execute(review_stmt)).scalar_one() or 0)

    failed_exclude = targets["failed_by_type"] if snooze_filter == "exclude" else None
    failed_only = targets["failed_by_type"] if snooze_filter == "only" else None
    failed_runs = await _wb._count_tasks(
        db,
        user,
        project_id,
        _FAILED_STATUSES,
        None,
        archived_filter="exclude",
        exclude_run_ids=failed_exclude,
        only_run_ids=failed_only,
    )

    overdue_stmt = select(func.count(TestPlan.id)).where(
        TestPlan.status == "active",
        TestPlan.is_enabled.is_(True),
        TestPlan.schedule_type == ScheduleType.cron,
        TestPlan.next_run_at.is_not(None),
        TestPlan.next_run_at < datetime.now(timezone.utc),
    )
    overdue_stmt = _project_filter(overdue_stmt, TestPlan.project_id, user, project_id)
    if snooze_filter == "exclude" and targets["plans"]:
        overdue_stmt = overdue_stmt.where(TestPlan.id.not_in(targets["plans"]))
    elif snooze_filter == "only":
        if not targets["plans"]:
            overdue_stmt = overdue_stmt.where(false())
        else:
            overdue_stmt = overdue_stmt.where(TestPlan.id.in_(targets["plans"]))
    overdue_plans = int((await db.execute(overdue_stmt)).scalar_one() or 0)

    device_anomalies = 0
    if user.role in {UserRole.admin, UserRole.engineer} and project_id is None:
        stale_before = datetime.now(timezone.utc) - timedelta(minutes=5)
        device_stmt = select(func.count(Device.id)).where(
            Device.status == DeviceStatus.offline,
            Device.last_seen_at.is_not(None),
            Device.last_seen_at < stale_before,
        )
        if snooze_filter == "exclude" and targets["devices"]:
            device_stmt = device_stmt.where(Device.id.not_in(targets["devices"]))
        elif snooze_filter == "only":
            if not targets["devices"]:
                device_stmt = device_stmt.where(false())
            else:
                device_stmt = device_stmt.where(Device.id.in_(targets["devices"]))
        device_anomalies = int((await db.execute(device_stmt)).scalar_one() or 0)

    active_tasks = await _wb._count_tasks(db, user, project_id, _ACTIVE_STATUSES, None, archived_filter="exclude")

    total_todos = pending_reviews + failed_runs + overdue_plans + device_anomalies
    res = {
        "pending_reviews": pending_reviews,
        "failed_runs": failed_runs,
        "overdue_plans": overdue_plans,
        "device_anomalies": device_anomalies,
        "active_tasks": active_tasks,
        "total_todos": total_todos,
    }
    if snooze_filter in {"only", "exclude", "all"}:
        res["snoozed_todos"] = len(active_snooze_map)
    return res


async def _collect_todos(
    db: AsyncSession,
    user: User,
    project_id: int | None,
    limit: int,
    offset: int = 0,
    snooze_filter: str | None = None,
) -> tuple[list[WorkbenchTodoItem], bool]:
    todos: list[WorkbenchTodoItem] = []
    has_more = False
    source_limit = min(limit + offset, 1200)

    active_snooze_map: dict[str, WorkbenchTodoSnooze] = {}
    targets: dict[str, Any] = {"reviews": set(), "plans": set(), "devices": set(), "failed_by_type": {}}
    if snooze_filter in {"only", "exclude", "all"}:
        active_snooze_map = await _get_active_snooze_map(db, user, project_id)
        targets = _parse_snoozed_targets(set(active_snooze_map.keys()))

    review_stmt = (
        select(TestCase, Project.name, Module.project_id)
        .join(Module, TestCase.module_id == Module.id)
        .join(Project, Module.project_id == Project.id)
        .where(TestCase.review_status == "pending")
    )
    review_stmt = _project_filter(review_stmt, Module.project_id, user, project_id)
    if snooze_filter == "exclude" and targets["reviews"]:
        review_stmt = review_stmt.where(TestCase.id.not_in(targets["reviews"]))
    elif snooze_filter == "only":
        if not targets["reviews"]:
            review_stmt = review_stmt.where(false())
        else:
            review_stmt = review_stmt.where(TestCase.id.in_(targets["reviews"]))
    review_rows = (
        await db.execute(review_stmt.order_by(TestCase.updated_at.asc(), TestCase.id.asc()).limit(source_limit + 1))
    ).all()
    has_more = has_more or len(review_rows) > source_limit
    todos.extend(
        WorkbenchTodoItem(
            id=f"review:{case.id}",
            kind="case_review",
            priority="medium",
            project_id=case_project_id,
            project_name=project_name,
            title=f"用例待评审：{case.name}",
            description="请完成用例评审，确认后才可进入执行流程。",
            status="pending",
            created_at=case.updated_at,
            path=f"/cases/{case.id}",
            metadata={"case_id": case.id, "review_status": case.review_status},
        )
        for case, project_name, case_project_id in review_rows[:source_limit]
    )

    failed_exclude = targets["failed_by_type"] if snooze_filter == "exclude" else None
    failed_only = targets["failed_by_type"] if snooze_filter == "only" else None
    failed_tasks, failed_has_more = await _wb._collect_tasks(
        db,
        user,
        project_id,
        _FAILED_STATUSES,
        None,
        source_limit,
        archived_filter="exclude",
        exclude_run_ids=failed_exclude,
        only_run_ids=failed_only,
    )
    has_more = has_more or failed_has_more
    todos.extend(
        WorkbenchTodoItem(
            id=f"failed-run:{task.task_type}:{task.run_id}",
            kind="failed_run",
            priority="high",
            project_id=task.project_id,
            project_name=task.project_name,
            title=f"失败运行待处理：{task.name}",
            description=task.error_message or "请查看执行详情并决定重试或创建缺陷。",
            status=task.status,
            created_at=task.created_at,
            path=task.detail_path,
            metadata={
                "run_id": task.run_id,
                "source_id": task.source_id,
                "task_type": task.task_type,
                "can_retry": task.can_retry,
            },
        )
        for task in failed_tasks
    )

    now = datetime.now(timezone.utc)
    overdue_stmt = (
        select(TestPlan, Project.name)
        .join(Project, TestPlan.project_id == Project.id)
        .where(
            TestPlan.status == "active",
            TestPlan.is_enabled.is_(True),
            TestPlan.schedule_type == ScheduleType.cron,
            TestPlan.next_run_at.is_not(None),
            TestPlan.next_run_at < now,
        )
    )
    overdue_stmt = _project_filter(overdue_stmt, TestPlan.project_id, user, project_id)
    if snooze_filter == "exclude" and targets["plans"]:
        overdue_stmt = overdue_stmt.where(TestPlan.id.not_in(targets["plans"]))
    elif snooze_filter == "only":
        if not targets["plans"]:
            overdue_stmt = overdue_stmt.where(false())
        else:
            overdue_stmt = overdue_stmt.where(TestPlan.id.in_(targets["plans"]))
    overdue_rows = (await db.execute(overdue_stmt.order_by(TestPlan.next_run_at.asc()).limit(source_limit + 1))).all()
    has_more = has_more or len(overdue_rows) > source_limit
    todos.extend(
        WorkbenchTodoItem(
            id=f"overdue-plan:{plan.id}",
            kind="overdue_plan",
            priority="high",
            project_id=plan.project_id,
            project_name=project_name,
            title=f"计划逾期：{plan.name}",
            description="计划已超过下次执行时间，请检查调度配置或立即执行。",
            status="overdue",
            created_at=plan.updated_at,
            due_at=plan.next_run_at,
            path="/plans",
            metadata={"plan_id": plan.id, "next_run_at": plan.next_run_at.isoformat()},
        )
        for plan, project_name in overdue_rows[:source_limit]
    )

    if user.role in {UserRole.admin, UserRole.engineer} and project_id is None:
        stale_before = now - timedelta(minutes=5)
        device_stmt = select(Device).where(
            Device.status == DeviceStatus.offline,
            Device.last_seen_at.is_not(None),
            Device.last_seen_at < stale_before,
        )
        if snooze_filter == "exclude" and targets["devices"]:
            device_stmt = device_stmt.where(Device.id.not_in(targets["devices"]))
        elif snooze_filter == "only":
            if not targets["devices"]:
                device_stmt = device_stmt.where(false())
            else:
                device_stmt = device_stmt.where(Device.id.in_(targets["devices"]))
        device_rows = (
            (await db.execute(device_stmt.order_by(Device.last_seen_at.desc()).limit(source_limit + 1))).scalars().all()
        )
        has_more = has_more or len(device_rows) > source_limit
        todos.extend(
            WorkbenchTodoItem(
                id=f"device:{device.id}",
                kind="device_anomaly",
                priority="medium",
                project_id=None,
                project_name=None,
                title=f"设备异常：{device.name or device.serial}",
                description="设备最近曾在线但当前离线，请检查 ADB、Android Worker 或设备连接。",
                status=_enum_value(device.status),
                created_at=device.last_seen_at,
                path="/devices",
                metadata={"device_id": device.id, "serial": device.serial},
            )
            for device in device_rows[:source_limit]
        )

    if snooze_filter in {"only", "all"}:
        for item in todos:
            if item.id in active_snooze_map:
                item.is_snoozed = True
                item.snooze_reason = active_snooze_map[item.id].reason
                item.snoozed_until = active_snooze_map[item.id].snoozed_until

    priority_order = {"high": 0, "medium": 1, "low": 2}
    todos.sort(key=lambda item: (priority_order[item.priority], item.due_at or item.created_at or now))
    page_end = offset + limit
    if len(todos) > page_end:
        has_more = True
    return todos[offset:page_end], has_more


@router.get("/workbench/overview", response_model=WorkbenchOverviewOut)
async def get_workbench_overview(
    project_id: int | None = Query(None, ge=1),
    todo_limit: int = Query(50, ge=1, le=100),
    todo_offset: int = Query(0, ge=0, le=1000),
    task_limit: int = Query(50, ge=1, le=100),
    snooze_filter: str = Query("exclude", pattern="^(exclude|only|all)$"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if project_id is not None:
        await _wb.assert_project_access(db, current_user, project_id, ProjectRole.viewer)
    generated_at = datetime.now(timezone.utc)
    todos, has_more_todos = await _wb._collect_todos(
        db, current_user, project_id, todo_limit, todo_offset, snooze_filter
    )
    tasks, has_more_tasks = await _wb._collect_tasks(
        db, current_user, project_id, None, None, task_limit, archived_filter="exclude"
    )
    counts = await _wb._count_todos(db, current_user, project_id, snooze_filter)
    if snooze_filter == "exclude":
        active_todos = counts["total_todos"]
        snoozed_counts = await _wb._count_todos(db, current_user, project_id, "only")
        snoozed_todos = snoozed_counts["total_todos"]
    elif snooze_filter == "only":
        snoozed_todos = counts["total_todos"]
        active_counts = await _wb._count_todos(db, current_user, project_id, "exclude")
        active_todos = active_counts["total_todos"]
    else:
        active_todos = (await _wb._count_todos(db, current_user, project_id, "exclude"))["total_todos"]
        snoozed_todos = (await _wb._count_todos(db, current_user, project_id, "only"))["total_todos"]
    counts["active_todos"] = active_todos
    counts["snoozed_todos"] = snoozed_todos
    counts["returned_tasks"] = len(tasks)
    return WorkbenchOverviewOut(
        generated_at=generated_at,
        project_id=project_id,
        counts=counts,
        todos=todos,
        tasks=tasks,
        has_more_todos=has_more_todos,
        has_more_tasks=has_more_tasks,
    )


@router.get("/workbench/tasks", response_model=WorkbenchTaskPageOut)
async def list_workbench_tasks(
    project_id: int | None = Query(None, ge=1),
    status_filter: str | None = Query(None, alias="status"),
    task_type: str | None = Query(None),
    archived_filter: str = Query("exclude", pattern="^(exclude|only|all)$"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if project_id is not None:
        await _wb.assert_project_access(db, current_user, project_id, ProjectRole.viewer)
    if task_type is not None and task_type not in _TASK_TYPES:
        raise HTTPException(status_code=400, detail="任务类型不支持")
    generated_at = datetime.now(timezone.utc)
    items, has_more = await _wb._collect_tasks(
        db, current_user, project_id, status_filter, task_type, limit, offset, archived_filter
    )
    total = await _wb._count_tasks(db, current_user, project_id, status_filter, task_type, archived_filter)
    return WorkbenchTaskPageOut(
        generated_at=generated_at,
        project_id=project_id,
        status_filter=status_filter,
        task_type=task_type,
        items=items,
        total=total,
        has_more=has_more,
    )
