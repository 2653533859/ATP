"""工作台包 - 待办暂缓/恢复/删除与任务归档端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.workbench`` 模块访问。
路由声明顺序需保持 ``batch-*`` 静态路径优先于 ``{todo_id:path}`` 通配路径。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, delete as sql_delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.workbench as _wb
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.case import RunStatus, TestCase, TestRun
from app.models.device import Device
from app.models.mobile_special import MobileSpecialRun, MobileSpecialTask
from app.models.performance import PerformanceRun, PerformanceTest
from app.models.plan import PlanRun, TestPlan
from app.models.project import Module
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole
from app.models.workbench import WorkbenchArchivedTask, WorkbenchTodoSnooze
from app.schemas.workbench import (
    WorkbenchTaskArchiveIn,
    WorkbenchTaskArchiveOut,
    WorkbenchTaskRef,
    WorkbenchTaskType,
    WorkbenchTodoBatchDeleteOut,
    WorkbenchTodoBatchFailure,
    WorkbenchTodoBatchIn,
    WorkbenchTodoBatchOut,
    WorkbenchTodoBatchSnoozeIn,
    WorkbenchTodoSnoozeIn,
    WorkbenchTodoSnoozeOut,
)

from .common import _ACTIVE_STATUSES, _TASK_TYPES, _enum_value, _safe_rollback, _snapshot_user

router = APIRouter(tags=["工作台"])


async def _resolve_todo_project_and_authorize(db: AsyncSession, user: User, todo_id: str) -> int | None:
    parts = todo_id.split(":")
    prefix = parts[0]
    if prefix == "review" and len(parts) == 2 and parts[1].isdigit():
        case_id = int(parts[1])
        case = await db.get(TestCase, case_id)
        if not case:
            raise HTTPException(status_code=404, detail="待办用例不存在")
        module = await db.get(Module, case.module_id) if case.module_id else None
        if not module:
            raise HTTPException(status_code=404, detail="用例模块不存在")
        await _wb.assert_project_access(db, user, module.project_id, ProjectRole.viewer)
        return module.project_id
    elif prefix == "failed-run" and len(parts) == 3 and parts[2].isdigit():
        task_type_str, run_id = parts[1], int(parts[2])
        if task_type_str not in _TASK_TYPES:
            raise HTTPException(status_code=400, detail="任务类型不支持")
        task_type = cast(WorkbenchTaskType, task_type_str)
        project_id = await _wb._workbench_task_project_id(db, task_type, run_id)
        status_val = await _wb._workbench_task_status(db, task_type, run_id)
        if status_val is None:
            raise HTTPException(status_code=404, detail="执行记录不存在")
        if project_id is not None:
            await _wb.assert_project_access(db, user, project_id, ProjectRole.viewer)
        elif user.role not in {UserRole.admin, UserRole.engineer}:
            raise HTTPException(status_code=403, detail="无权操作此待办")
        return project_id
    elif prefix == "overdue-plan" and len(parts) == 2 and parts[1].isdigit():
        plan_id = int(parts[1])
        plan = await db.get(TestPlan, plan_id)
        if not plan:
            raise HTTPException(status_code=404, detail="测试计划不存在")
        await _wb.assert_project_access(db, user, plan.project_id, ProjectRole.viewer)
        return plan.project_id
    elif prefix == "device" and len(parts) == 2 and parts[1].isdigit():
        device_id = int(parts[1])
        device = await db.get(Device, device_id)
        if not device:
            raise HTTPException(status_code=404, detail="设备不存在")
        if user.role not in {UserRole.admin, UserRole.engineer}:
            raise HTTPException(status_code=403, detail="仅管理员或工程师可操作设备待办")
        return None
    else:
        raise HTTPException(status_code=400, detail="待办 ID 格式无效")


async def _batch_resolve_task_projects_and_authorize(
    db: AsyncSession,
    user: User,
    tasks: list[WorkbenchTaskRef],
    required_role: ProjectRole = ProjectRole.editor,
) -> dict[tuple[str, int], int | None]:
    """Batch verify existence of runs and authorize editor/admin access."""
    grouped: dict[str, set[int]] = {}
    for t in tasks:
        grouped.setdefault(t.task_type, set()).add(t.run_id)

    task_project_map: dict[tuple[str, int], int | None] = {}

    if "case" in grouped:
        run_ids = grouped["case"]
        stmt = (
            select(TestRun.id, Module.project_id)
            .outerjoin(TestCase, TestRun.case_id == TestCase.id)
            .outerjoin(Module, TestCase.module_id == Module.id)
            .where(TestRun.id.in_(run_ids))
        )
        for r_id, p_id in (await db.execute(stmt)).all():
            task_project_map[("case", r_id)] = p_id

    if "suite" in grouped:
        run_ids = grouped["suite"]
        stmt = (
            select(SuiteRun.id, TestSuite.project_id)
            .outerjoin(TestSuite, SuiteRun.suite_id == TestSuite.id)
            .where(SuiteRun.id.in_(run_ids))
        )
        for r_id, p_id in (await db.execute(stmt)).all():
            task_project_map[("suite", r_id)] = p_id

    if "plan" in grouped:
        run_ids = grouped["plan"]
        stmt = (
            select(PlanRun.id, TestPlan.project_id)
            .outerjoin(TestPlan, PlanRun.plan_id == TestPlan.id)
            .where(PlanRun.id.in_(run_ids))
        )
        for r_id, p_id in (await db.execute(stmt)).all():
            task_project_map[("plan", r_id)] = p_id

    if "android" in grouped:
        run_ids = grouped["android"]
        stmt = (
            select(MobileSpecialRun.id, MobileSpecialTask.project_id)
            .outerjoin(MobileSpecialTask, MobileSpecialRun.task_id == MobileSpecialTask.id)
            .where(MobileSpecialRun.id.in_(run_ids))
        )
        for r_id, p_id in (await db.execute(stmt)).all():
            task_project_map[("android", r_id)] = p_id

    if "performance" in grouped:
        run_ids = grouped["performance"]
        stmt = select(PerformanceRun.id, PerformanceRun.project_id).where(PerformanceRun.id.in_(run_ids))
        for r_id, p_id in (await db.execute(stmt)).all():
            task_project_map[("performance", r_id)] = p_id

    for t in tasks:
        key = (t.task_type, t.run_id)
        if key not in task_project_map:
            raise HTTPException(status_code=404, detail=f"任务记录不存在: {t.task_type} #{t.run_id}")

    distinct_projects = {p_id for p_id in task_project_map.values() if p_id is not None}
    for p_id in distinct_projects:
        await _wb.assert_project_access(db, user, p_id, required_role)

    if None in task_project_map.values() and user.role != UserRole.admin:
        raise HTTPException(status_code=403, detail="仅管理员可操作无项目归属的任务")

    return task_project_map


async def _snooze_todo_item(
    db: AsyncSession,
    current_user: User,
    todo_id: str,
    body: WorkbenchTodoSnoozeIn,
) -> WorkbenchTodoSnoozeOut:
    project_id = await _wb._resolve_todo_project_and_authorize(db, current_user, todo_id)
    now = datetime.now(timezone.utc)
    snoozed_until = now + timedelta(hours=body.duration_hours) if body.duration_hours > 0 else None

    stmt = select(WorkbenchTodoSnooze).where(
        WorkbenchTodoSnooze.user_id == current_user.id,
        WorkbenchTodoSnooze.todo_id == todo_id,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        existing.reason = body.reason.strip() if body.reason else None
        existing.snoozed_until = snoozed_until
        existing.project_id = project_id
        existing.created_at = now
        snooze_obj = existing
    else:
        snooze_obj = WorkbenchTodoSnooze(
            todo_id=todo_id,
            user_id=current_user.id,
            project_id=project_id,
            reason=body.reason.strip() if body.reason else None,
            snoozed_until=snoozed_until,
            created_at=now,
        )
        db.add(snooze_obj)
    await db.commit()
    await db.refresh(snooze_obj)
    return WorkbenchTodoSnoozeOut(
        todo_id=snooze_obj.todo_id,
        user_id=snooze_obj.user_id,
        reason=snooze_obj.reason,
        snoozed_until=snooze_obj.snoozed_until,
        created_at=snooze_obj.created_at,
    )


async def _unsnooze_todo_item(db: AsyncSession, current_user: User, todo_id: str) -> dict[str, Any]:
    stmt = select(WorkbenchTodoSnooze).where(
        WorkbenchTodoSnooze.user_id == current_user.id,
        WorkbenchTodoSnooze.todo_id == todo_id,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        if existing.project_id is not None:
            await _wb.assert_project_access(db, current_user, existing.project_id, ProjectRole.viewer)
        await db.delete(existing)
        await db.commit()
    return {"status": "ok", "todo_id": todo_id, "unsnoozed": True}


_logger = logging.getLogger("app.api.v1.workbench")


@router.post("/workbench/todos/batch-snooze", response_model=WorkbenchTodoBatchOut)
async def batch_snooze_workbench_todos(
    body: WorkbenchTodoBatchSnoozeIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    actor = _snapshot_user(current_user)
    processed_ids: list[str] = []
    failures: list[WorkbenchTodoBatchFailure] = []
    single_body = WorkbenchTodoSnoozeIn(duration_hours=body.duration_hours, reason=body.reason)
    for todo_id in body.todo_ids:
        try:
            await _wb._snooze_todo_item(db, actor, todo_id, single_body)
            processed_ids.append(todo_id)
        except HTTPException as exc:
            await _safe_rollback(db)
            failures.append(WorkbenchTodoBatchFailure(todo_id=todo_id, detail=str(exc.detail)))
        except Exception:
            await _safe_rollback(db)
            _logger.exception("Failed to batch snooze todo %s", todo_id)
            failures.append(WorkbenchTodoBatchFailure(todo_id=todo_id, detail="暂缓或忽略待办失败"))
    return WorkbenchTodoBatchOut(
        requested=len(body.todo_ids),
        processed=len(processed_ids),
        processed_ids=processed_ids,
        failures=failures,
    )


@router.post("/workbench/todos/batch-unsnooze", response_model=WorkbenchTodoBatchOut)
async def batch_unsnooze_workbench_todos(
    body: WorkbenchTodoBatchIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    actor = _snapshot_user(current_user)
    processed_ids: list[str] = []
    failures: list[WorkbenchTodoBatchFailure] = []
    for todo_id in body.todo_ids:
        try:
            await _wb._unsnooze_todo_item(db, actor, todo_id)
            processed_ids.append(todo_id)
        except HTTPException as exc:
            await _safe_rollback(db)
            failures.append(WorkbenchTodoBatchFailure(todo_id=todo_id, detail=str(exc.detail)))
        except Exception:
            await _safe_rollback(db)
            _logger.exception("Failed to batch unsnooze todo %s", todo_id)
            failures.append(WorkbenchTodoBatchFailure(todo_id=todo_id, detail="恢复待办失败"))
    return WorkbenchTodoBatchOut(
        requested=len(body.todo_ids),
        processed=len(processed_ids),
        processed_ids=processed_ids,
        failures=failures,
    )


@router.post("/workbench/todos/batch-delete", response_model=WorkbenchTodoBatchDeleteOut)
async def batch_delete_workbench_todos(
    body: WorkbenchTodoBatchIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    actor = _snapshot_user(current_user)
    deleted_ids: list[str] = []
    cascade_deleted_todos: set[str] = set()
    failures: list[WorkbenchTodoBatchFailure] = []
    for todo_id in body.todo_ids:
        if todo_id in cascade_deleted_todos:
            deleted_ids.append(todo_id)
            continue
        try:
            await _wb._delete_todo_item(
                db,
                actor,
                todo_id,
                invalidate_cache=False,
                cascade_deleted_todos=cascade_deleted_todos,
            )
            deleted_ids.append(todo_id)
        except HTTPException as exc:
            await _safe_rollback(db)
            failures.append(WorkbenchTodoBatchFailure(todo_id=todo_id, detail=str(exc.detail)))
        except Exception:
            await _safe_rollback(db)
            _logger.exception("Failed to batch delete todo %s", todo_id)
            failures.append(WorkbenchTodoBatchFailure(todo_id=todo_id, detail="删除待办失败"))
    if any(tid.startswith("review:") or tid.startswith("failed-run:case:") for tid in deleted_ids):
        from app.api.v1.statistics import invalidate_stats_cache

        await invalidate_stats_cache()
    return WorkbenchTodoBatchDeleteOut(
        requested=len(body.todo_ids),
        deleted=len(deleted_ids),
        deleted_ids=deleted_ids,
        failures=failures,
    )


@router.post("/workbench/todos/{todo_id:path}/snooze", response_model=WorkbenchTodoSnoozeOut)
async def snooze_workbench_todo(
    todo_id: str,
    body: WorkbenchTodoSnoozeIn = WorkbenchTodoSnoozeIn(),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _wb._snooze_todo_item(db, current_user, todo_id, body)


@router.delete("/workbench/todos/{todo_id:path}/snooze")
@router.post("/workbench/todos/{todo_id:path}/unsnooze")
async def unsnooze_workbench_todo(
    todo_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _wb._unsnooze_todo_item(db, current_user, todo_id)


async def _cleanup_orphaned_snooze(db: AsyncSession, user: User, todo_id: str) -> dict[str, Any]:
    stmt = select(WorkbenchTodoSnooze).where(
        WorkbenchTodoSnooze.user_id == user.id,
        WorkbenchTodoSnooze.todo_id == todo_id,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is None:
        raise HTTPException(status_code=404, detail="待办关联记录不存在")
    await db.delete(existing)
    await db.commit()
    return {"status": "ok", "todo_id": todo_id, "deleted": True}


async def _delete_failed_run_todo(
    db: AsyncSession,
    user: User,
    todo_id: str,
    task_type_str: str,
    run_id: int,
    *,
    invalidate_cache: bool = True,
    cascade_deleted_todos: set[str] | None = None,
) -> dict[str, Any]:
    if task_type_str not in _TASK_TYPES:
        raise HTTPException(status_code=400, detail="任务类型不支持")
    task_type = cast(WorkbenchTaskType, task_type_str)
    run_model: Any = {
        "case": TestRun,
        "suite": SuiteRun,
        "plan": PlanRun,
        "android": MobileSpecialRun,
        "performance": PerformanceRun,
    }[task_type]
    run: Any = await db.get(run_model, run_id)
    if run is None:
        return await _wb._cleanup_orphaned_snooze(db, user, todo_id)

    project_id = await _wb._workbench_task_project_id(db, task_type, run_id)
    if project_id is not None:
        await _wb.assert_project_access(db, user, project_id, ProjectRole.editor)
    elif user.role != UserRole.admin:
        raise HTTPException(status_code=403, detail="无权删除该待办任务")
    if task_type in {"android", "performance"} and user.role not in {UserRole.admin, UserRole.engineer}:
        raise HTTPException(status_code=403, detail="专项任务操作需要工程师权限")

    if _enum_value(run.status) in _ACTIVE_STATUSES:
        raise HTTPException(status_code=409, detail="运行中或排队中的任务不能直接删除，请先停止执行")

    cascaded_todo_ids: list[str] = []
    archived_run_ids: list[int] = [run_id]
    if task_type == "case":
        child_rows = (await db.execute(select(TestRun.id, TestRun.status).where(TestRun.parent_run_id == run_id))).all()
        if any(_enum_value(row[1]) in _ACTIVE_STATUSES for row in child_rows):
            raise HTTPException(status_code=409, detail="子执行任务仍在运行或排队中，请先停止执行")
        child_ids = [int(row[0]) for row in child_rows]
        archived_run_ids.extend(child_ids)
        cascaded_todo_ids.extend(f"failed-run:case:{cid}" for cid in child_ids)
    elif task_type == "performance":
        shard_rows = (
            await db.execute(
                select(PerformanceRun.id, PerformanceRun.status).where(PerformanceRun.parent_run_id == run_id)
            )
        ).all()
        if any(_enum_value(row[1]) in _ACTIVE_STATUSES for row in shard_rows):
            raise HTTPException(status_code=409, detail="压测任务下仍有分片在执行中，请先停止执行")
        shard_ids = [int(row[0]) for row in shard_rows]
        archived_run_ids.extend(shard_ids)
        cascaded_todo_ids.extend(f"failed-run:performance:{sid}" for sid in shard_ids)
        test = await db.get(PerformanceTest, run.performance_test_id)
        if test is not None and test.baseline_run_id == run.id:
            test.baseline_run_id = None
            await db.flush()

    await db.delete(run)
    await db.execute(
        sql_delete(WorkbenchTodoSnooze).where(WorkbenchTodoSnooze.todo_id.in_([todo_id, *cascaded_todo_ids]))
    )
    await db.execute(
        sql_delete(WorkbenchArchivedTask).where(
            WorkbenchArchivedTask.task_type == task_type,
            WorkbenchArchivedTask.run_id.in_(archived_run_ids),
        )
    )
    await _wb.write_audit_log(
        db,
        action="workbench_todo_delete",
        resource_type=f"{task_type}_run",
        resource_id=run_id,
        user_id=user.id,
        username=user.username,
        project_id=project_id,
        detail=f"通过工作台待办删除失败运行记录 {todo_id}",
    )
    await db.commit()
    if cascade_deleted_todos is not None and cascaded_todo_ids:
        cascade_deleted_todos.update(cascaded_todo_ids)
    if invalidate_cache and task_type == "case":
        from app.api.v1.statistics import invalidate_stats_cache

        await invalidate_stats_cache()
    return {"status": "ok", "todo_id": todo_id, "deleted": True}


async def _delete_review_todo(
    db: AsyncSession,
    user: User,
    todo_id: str,
    case_id: int,
    *,
    invalidate_cache: bool = True,
    cascade_deleted_todos: set[str] | None = None,
) -> dict[str, Any]:
    case = await db.get(TestCase, case_id)
    if case is None:
        return await _wb._cleanup_orphaned_snooze(db, user, todo_id)
    module = await db.get(Module, case.module_id) if case.module_id else None
    if module is None:
        raise HTTPException(status_code=404, detail="用例模块不存在")
    await _wb.assert_project_access(db, user, module.project_id, ProjectRole.editor)
    if case.review_status != "pending":
        raise HTTPException(status_code=409, detail="该用例已不在待评审状态，无法通过待办直接删除")
    active_run = (
        await db.execute(
            select(TestRun.id)
            .where(TestRun.case_id == case_id, TestRun.status.in_([RunStatus.pending, RunStatus.running]))
            .limit(1)
        )
    ).scalar_one_or_none()
    if active_run is not None:
        raise HTTPException(status_code=409, detail="该用例存在运行中或排队中的任务，无法删除")

    case_name = case.name
    run_ids = [int(r) for r in (await db.execute(select(TestRun.id).where(TestRun.case_id == case_id))).scalars().all()]
    cascaded_todo_ids = [f"failed-run:case:{rid}" for rid in run_ids]
    await db.delete(case)
    await db.execute(
        sql_delete(WorkbenchTodoSnooze).where(WorkbenchTodoSnooze.todo_id.in_([todo_id, *cascaded_todo_ids]))
    )
    if run_ids:
        await db.execute(
            sql_delete(WorkbenchArchivedTask).where(
                WorkbenchArchivedTask.task_type == "case",
                WorkbenchArchivedTask.run_id.in_(run_ids),
            )
        )
    await _wb.write_audit_log(
        db,
        action="workbench_todo_delete",
        resource_type="test_case",
        resource_id=case_id,
        user_id=user.id,
        username=user.username,
        project_id=module.project_id,
        detail=f"通过工作台待办删除待评审用例 #{case_id}：{case_name}",
    )
    await db.commit()
    if cascade_deleted_todos is not None and cascaded_todo_ids:
        cascade_deleted_todos.update(cascaded_todo_ids)
    if invalidate_cache:
        from app.api.v1.statistics import invalidate_stats_cache

        await invalidate_stats_cache()
    return {"status": "ok", "todo_id": todo_id, "deleted": True}


async def _delete_todo_item(
    db: AsyncSession,
    current_user: User,
    todo_id: str,
    *,
    invalidate_cache: bool = True,
    cascade_deleted_todos: set[str] | None = None,
) -> dict[str, Any]:
    parts = todo_id.split(":")
    prefix = parts[0]
    if prefix == "failed-run" and len(parts) == 3 and parts[2].isdigit():
        return await _wb._delete_failed_run_todo(
            db,
            current_user,
            todo_id,
            parts[1],
            int(parts[2]),
            invalidate_cache=invalidate_cache,
            cascade_deleted_todos=cascade_deleted_todos,
        )
    if prefix == "review" and len(parts) == 2 and parts[1].isdigit():
        return await _wb._delete_review_todo(
            db,
            current_user,
            todo_id,
            int(parts[1]),
            invalidate_cache=invalidate_cache,
            cascade_deleted_todos=cascade_deleted_todos,
        )
    if prefix == "overdue-plan" and len(parts) == 2 and parts[1].isdigit():
        plan = await db.get(TestPlan, int(parts[1]))
        if plan is None:
            return await _wb._cleanup_orphaned_snooze(db, current_user, todo_id)
        raise HTTPException(
            status_code=409,
            detail="定时计划不支持从待办列表直接删除，请使用忽略或前往测试计划页管理",
        )
    if prefix == "device" and len(parts) == 2 and parts[1].isdigit():
        device = await db.get(Device, int(parts[1]))
        if device is None:
            return await _wb._cleanup_orphaned_snooze(db, current_user, todo_id)
        raise HTTPException(
            status_code=409,
            detail="物理设备不支持从待办列表直接删除，请使用忽略或前往设备管理页处理",
        )
    raise HTTPException(status_code=400, detail="待办 ID 格式无效")


@router.delete("/workbench/todos/{todo_id:path}")
async def delete_workbench_todo(
    todo_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """删除可清理的待办实体（失败运行记录 / 待评审用例）或孤立的已失效暂缓记录。"""
    return await _wb._delete_todo_item(db, current_user, todo_id, invalidate_cache=True)


@router.post("/workbench/tasks/archive", response_model=WorkbenchTaskArchiveOut)
async def archive_workbench_tasks(
    body: WorkbenchTaskArchiveIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    task_project_map = await _wb._batch_resolve_task_projects_and_authorize(
        db, current_user, body.tasks, ProjectRole.editor
    )
    now = datetime.now(timezone.utc)
    task_keys = {(t.task_type, t.run_id) for t in body.tasks}
    existing_stmt = select(WorkbenchArchivedTask.task_type, WorkbenchArchivedTask.run_id).where(
        or_(
            *(
                and_(WorkbenchArchivedTask.task_type == t_type, WorkbenchArchivedTask.run_id == r_id)
                for t_type, r_id in task_keys
            )
        )
    )
    existing_keys = set((await db.execute(existing_stmt)).all())

    processed = 0
    for task_ref in body.tasks:
        key = (task_ref.task_type, task_ref.run_id)
        if key not in existing_keys:
            db.add(
                WorkbenchArchivedTask(
                    task_type=task_ref.task_type,
                    run_id=task_ref.run_id,
                    project_id=task_project_map[key],
                    archived_by=current_user.id,
                    archived_at=now,
                )
            )
            existing_keys.add(key)
            processed += 1
    await db.commit()
    return WorkbenchTaskArchiveOut(processed=processed, archived=True)


@router.post("/workbench/tasks/unarchive", response_model=WorkbenchTaskArchiveOut)
async def unarchive_workbench_tasks(
    body: WorkbenchTaskArchiveIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _wb._batch_resolve_task_projects_and_authorize(db, current_user, body.tasks, ProjectRole.editor)
    task_keys = {(t.task_type, t.run_id) for t in body.tasks}
    delete_stmt = select(WorkbenchArchivedTask).where(
        or_(
            *(
                and_(WorkbenchArchivedTask.task_type == t_type, WorkbenchArchivedTask.run_id == r_id)
                for t_type, r_id in task_keys
            )
        )
    )
    existing_rows = (await db.execute(delete_stmt)).scalars().all()
    processed = len(existing_rows)
    for row in existing_rows:
        await db.delete(row)
    await db.commit()
    return WorkbenchTaskArchiveOut(processed=processed, archived=False)
