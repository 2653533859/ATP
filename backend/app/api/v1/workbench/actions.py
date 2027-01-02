"""工作台包 - 失败诊断与重试/停止幂等操作端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.workbench`` 模块访问。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.workbench as _wb
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.case import TestCase, TestRun
from app.models.mobile_special import MobileSpecialRun, MobileSpecialTask
from app.models.performance import PerformanceRun, PerformanceTest
from app.models.plan import PlanRun, TestPlan
from app.models.project import Module
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole
from app.schemas.case import FailureDiagnosisOut, RunTriggerRequest
from app.schemas.mobile_special import RunTriggerRequest as MobileRunTriggerRequest
from app.schemas.performance import PerformanceRunTrigger
from app.schemas.plan import PlanRunTrigger
from app.schemas.suite import SuiteRunTrigger
from app.schemas.workbench import (
    WorkbenchAction,
    WorkbenchBatchActionIn,
    WorkbenchBatchActionOut,
    WorkbenchTaskActionOut,
    WorkbenchTaskRef,
    WorkbenchTaskType,
)
from app.services.execution_commands import normalize_execution_command_id
from app.services.execution_state import decide_execution_action, execution_action_rejection_detail

from .common import _enum_value

router = APIRouter(tags=["工作台"])


@router.post(
    "/workbench/tasks/{task_type}/{run_id}/failure-diagnosis",
    response_model=FailureDiagnosisOut,
)
async def diagnose_workbench_task_failure(
    task_type: WorkbenchTaskType,
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project_id = await _wb._workbench_task_project_id(db, task_type, run_id)
    if project_id is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    # 用例诊断会回写运行结果，与 /runs/{run_id}/failure-diagnosis 使用同一权限。
    # 其他任务只从已有证据生成规则诊断，仍允许只读查看。
    required_role = ProjectRole.editor if task_type == "case" else ProjectRole.viewer
    await _wb.assert_project_access(db, current_user, project_id, required_role)
    diagnosis = await _wb.generate_workbench_failure_diagnosis(db, task_type, run_id)
    if diagnosis is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return diagnosis


async def _retry_task(ref: WorkbenchTaskRef, db: AsyncSession, user: User) -> WorkbenchTaskActionOut:
    if ref.task_type == "case":
        from app.api.v1.cases.runs import trigger_run

        source = await db.get(TestRun, ref.run_id)
        if source is None:
            raise HTTPException(status_code=404, detail="用例运行不存在")
        case = await db.get(TestCase, source.case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="用例不存在")
        module = await db.get(Module, case.module_id)
        if module is None:
            raise HTTPException(status_code=404, detail="用例模块不存在")
        await _wb.assert_project_access(db, user, module.project_id, ProjectRole.editor)
        _ensure_retryable(ref, source.status)
        result = await trigger_run(source.case_id, RunTriggerRequest(), db, user)
    elif ref.task_type == "suite":
        from app.api.v1.suites import trigger_suite_run

        source = await db.get(SuiteRun, ref.run_id)
        if source is None:
            raise HTTPException(status_code=404, detail="套件运行不存在")
        suite = await db.get(TestSuite, source.suite_id)
        if suite is None:
            raise HTTPException(status_code=404, detail="套件不存在")
        await _wb.assert_project_access(db, user, suite.project_id, ProjectRole.editor)
        _ensure_retryable(ref, source.status)
        result = await trigger_suite_run(source.suite_id, SuiteRunTrigger(), db, user)
    elif ref.task_type == "plan":
        from app.api.v1.plans import trigger_plan_run

        source = await db.get(PlanRun, ref.run_id)
        if source is None:
            raise HTTPException(status_code=404, detail="计划运行不存在")
        plan = await db.get(TestPlan, source.plan_id)
        if plan is None:
            raise HTTPException(status_code=404, detail="计划不存在")
        await _wb.assert_project_access(db, user, plan.project_id, ProjectRole.editor)
        _ensure_retryable(ref, source.status)
        result = await trigger_plan_run(source.plan_id, PlanRunTrigger(), db, user)
    elif ref.task_type == "android":
        if user.role not in {UserRole.admin, UserRole.engineer}:
            raise HTTPException(status_code=403, detail="Android 任务需要工程师权限")
        from app.api.v1.mobile_special import trigger_task_run

        source = await db.get(MobileSpecialRun, ref.run_id)
        if source is None:
            raise HTTPException(status_code=404, detail="Android 运行不存在")
        task = await db.get(MobileSpecialTask, source.task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Android 任务不存在")
        await _wb.assert_project_access(db, user, task.project_id, ProjectRole.editor)
        _ensure_retryable(ref, source.status)
        result = await trigger_task_run(
            source.task_id,
            MobileRunTriggerRequest(device_id=source.device_id, app_package=source.app_package),
            db,
            user,
        )
    else:
        if user.role not in {UserRole.admin, UserRole.engineer}:
            raise HTTPException(status_code=403, detail="性能任务需要工程师权限")
        from app.api.v1.performance import trigger_performance_run

        source = await db.get(PerformanceRun, ref.run_id)
        if source is None:
            raise HTTPException(status_code=404, detail="性能运行不存在")
        performance_test = await db.get(PerformanceTest, source.performance_test_id)
        if performance_test is None:
            raise HTTPException(status_code=404, detail="压测定义不存在")
        await _wb.assert_project_access(db, user, performance_test.project_id, ProjectRole.editor)
        _ensure_retryable(ref, source.status)
        result = await trigger_performance_run(
            source.performance_test_id,
            PerformanceRunTrigger(
                environment_id=source.environment_id,
                performance_node_id=source.performance_node_id,
                options=dict(source.options_snapshot or {}),
            ),
            db,
            user,
        )
    return WorkbenchTaskActionOut(
        action="retry",
        task_type=ref.task_type,
        run_id=ref.run_id,
        new_run_id=getattr(result, "id", None),
        status=_enum_value(getattr(result, "status", "pending")),
        message="已创建新的执行任务",
    )


def _ensure_retryable(ref: WorkbenchTaskRef, status_value: Any) -> None:
    current_status = _enum_value(status_value)
    decision = decide_execution_action(ref.task_type, current_status, "retry")
    if not decision.allowed:
        raise HTTPException(
            status_code=409,
            detail=execution_action_rejection_detail(ref.task_type, current_status, "retry", decision),
        )


async def _stop_task(ref: WorkbenchTaskRef, db: AsyncSession, user: User) -> WorkbenchTaskActionOut:
    if ref.task_type == "android":
        if user.role not in {UserRole.admin, UserRole.engineer}:
            raise HTTPException(status_code=403, detail="Android 任务需要工程师权限")
        from app.api.v1.mobile_special import stop_run

        result = await stop_run(ref.run_id, db, user)
    elif ref.task_type == "performance":
        if user.role not in {UserRole.admin, UserRole.engineer}:
            raise HTTPException(status_code=403, detail="性能任务需要工程师权限")
        from app.api.v1.performance import stop_performance_run

        result = await stop_performance_run(ref.run_id, db, user)
    else:
        raise HTTPException(status_code=409, detail="当前任务类型暂不支持终止，请查看任务详情")
    return WorkbenchTaskActionOut(
        action="stop",
        task_type=ref.task_type,
        run_id=ref.run_id,
        status=_enum_value(getattr(result, "status", "cancelled")),
        message="已发送终止请求",
    )


async def _execute_action(
    action: WorkbenchAction,
    ref: WorkbenchTaskRef,
    db: AsyncSession,
    user: User,
) -> WorkbenchTaskActionOut:
    if action == "retry":
        return await _wb._retry_task(ref, db, user)
    return await _wb._stop_task(ref, db, user)


async def _execute_idempotent_action(
    action: WorkbenchAction,
    ref: WorkbenchTaskRef,
    db: AsyncSession,
    user: User,
) -> WorkbenchTaskActionOut:
    command_id = normalize_execution_command_id(
        ref.command_id,
        action=action,
        task_type=ref.task_type,
        run_id=ref.run_id,
    )
    project_id = await _wb._workbench_task_project_id(db, ref.task_type, ref.run_id)
    if project_id is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    await _wb.assert_project_access(db, user, project_id, ProjectRole.editor)
    if ref.task_type in {"android", "performance"} and user.role not in {UserRole.admin, UserRole.engineer}:
        raise HTTPException(status_code=403, detail="专项任务操作需要工程师权限")
    source_status = await _wb._workbench_task_status(db, ref.task_type, ref.run_id)
    if source_status is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    claim = await _wb.claim_execution_command(
        db,
        user_id=user.id,
        command_id=command_id,
        action=action,
        task_type=ref.task_type,
        run_id=ref.run_id,
        project_id=project_id,
        source_status=source_status,
    )
    if claim.replay_response is not None:
        return WorkbenchTaskActionOut.model_validate(
            {**claim.replay_response, "command_id": command_id, "replayed": True}
        )

    try:
        result = await _wb._execute_action(action, ref, db, user)
    except HTTPException as exc:
        await _wb.fail_execution_command(
            db,
            claim.command,
            status_code=exc.status_code,
            detail=str(exc.detail),
            username=user.username,
        )
        raise
    except Exception:
        await _wb.mark_execution_command_indeterminate(
            db,
            claim.command,
            username=user.username,
        )
        raise

    result.command_id = command_id
    await _wb.complete_execution_command(
        db,
        claim.command,
        response=result.model_dump(mode="json"),
        username=user.username,
    )
    return result


@router.post("/workbench/tasks/{task_type}/{run_id}/retry", response_model=WorkbenchTaskActionOut)
async def retry_workbench_task(
    task_type: WorkbenchTaskType,
    run_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _wb._execute_idempotent_action(
        "retry",
        WorkbenchTaskRef(task_type=task_type, run_id=run_id, command_id=idempotency_key),
        db,
        current_user,
    )


@router.post("/workbench/tasks/{task_type}/{run_id}/stop", response_model=WorkbenchTaskActionOut)
async def stop_workbench_task(
    task_type: WorkbenchTaskType,
    run_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _wb._execute_idempotent_action(
        "stop",
        WorkbenchTaskRef(task_type=task_type, run_id=run_id, command_id=idempotency_key),
        db,
        current_user,
    )


@router.post("/workbench/tasks/batch-action", response_model=WorkbenchBatchActionOut)
async def batch_workbench_action(
    body: WorkbenchBatchActionIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    results: list[WorkbenchTaskActionOut] = []
    failures: list[dict] = []
    for ref in body.tasks:
        try:
            results.append(await _wb._execute_idempotent_action(body.action, ref, db, current_user))
        except HTTPException as exc:
            failures.append(
                {
                    "task_type": ref.task_type,
                    "run_id": ref.run_id,
                    "command_id": ref.command_id,
                    "detail": str(exc.detail),
                }
            )
        except Exception:
            await db.rollback()
            failures.append({"task_type": ref.task_type, "run_id": ref.run_id, "detail": "执行统一任务操作失败"})
    return WorkbenchBatchActionOut(
        action=body.action,
        requested=len(body.tasks),
        processed=len(results),
        results=results,
        failures=failures,
    )
