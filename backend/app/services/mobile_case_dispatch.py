"""桌面移动设备的子运行派发与取消，供数据集和设备矩阵共用。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.case import RunStatus, TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob
from app.models.project import Module
from app.models.user import User
from app.services.desktop_dispatch import enqueue_client_case_dispatch, request_cancel_dispatch_job

_DEVICE_KEYS = frozenset(
    {
        "device_id",
        "device_serial",
        "ios_device_id",
        "device_udid",
        "udid",
        "wda_local_port",
        "_target_client_id",
        "connection_mode",
        "execution_target",
        "platform",
        "_device_matrix_variant",
        "_expected_worker_id",
        "_expected_generation",
        "start_step_index",
    }
)


def mobile_iteration_variables(context: dict, row: dict, target: dict) -> dict:
    """表中同名列可以留在迭代记录里，但不能更换设备、节点或续跑位置。"""
    return {**context, **{k: v for k, v in row.items() if k not in _DEVICE_KEYS}, **target}


async def dispatch_mobile_child(
    db: AsyncSession,
    child: TestRun,
    case: TestCase,
    target: dict[str, Any],
    variables: dict,
) -> ClientDispatchJob:
    """只允许派发到已解析的客户端。设备在排队期间转移时不切到本机执行。"""
    if not target.get("_target_client_id") or not target.get("device_serial"):
        raise ValueError("未解析到目标桌面设备")
    module = await db.get(Module, case.module_id)
    user = await db.get(User, child.triggered_by)
    if module is None or user is None or not user.is_active:
        raise ValueError("用例模块或触发用户已失效")
    return await enqueue_client_case_dispatch(
        db,
        user=user,
        case=case,
        run=child,
        project_id=module.project_id,
        device_id=target.get("device_id"),
        device_serial=target["device_serial"],
        platform=target.get("platform", "android"),
        extra_vars={**variables, **target},
    )


async def cancel_desktop_child(db: AsyncSession, child: TestRun) -> None:
    """先通知实际持有该子运行的桌面任务，再由调用方决定父运行的汇总状态。"""
    job_id = (child.result_summary or {}).get("dispatch_job_id")
    if not job_id:
        return
    bound = await db.scalar(
        select(ClientDispatchJob.id).where(
            ClientDispatchJob.id == job_id,
            ClientDispatchJob.target_run_id == child.id,
            ClientDispatchJob.job_type.in_(["case_run", "ios_case_run", "web_case_run"]),
        )
    )
    if bound:
        await request_cancel_dispatch_job(db, bound)
        await db.refresh(child)


async def execute_mobile_iteration(
    db: AsyncSession,
    child: TestRun,
    case: TestCase,
    target: dict[str, Any],
    variables: dict,
    cancelled: Callable[[int], bool],
) -> None:
    if child.status != RunStatus.pending or child.parent_run_id is None:
        return
    if await asyncio.to_thread(cancelled, child.parent_run_id):
        child.status = RunStatus.cancelled
        child.error_message = "父运行已取消"
        await db.commit()
        return
    job = await dispatch_mobile_child(db, child, case, target, variables)
    cancel_sent = False
    deadline = asyncio.get_running_loop().time() + max(1, settings.SUITE_CHILD_TASK_TIMEOUT_SECONDS)
    while asyncio.get_running_loop().time() < deadline:
        await db.refresh(child)
        if child.status not in {RunStatus.pending, RunStatus.running}:
            return
        if not cancel_sent and await asyncio.to_thread(cancelled, child.parent_run_id):
            await request_cancel_dispatch_job(db, job.id)
            cancel_sent = True
        await asyncio.sleep(0.2)
    await db.refresh(child)
    if child.status in {RunStatus.pending, RunStatus.running}:
        if not cancel_sent:
            cancel_sent = await asyncio.to_thread(cancelled, child.parent_run_id)
            await request_cancel_dispatch_job(db, job.id)
        await db.refresh(child, with_for_update=True)
        if child.status in {RunStatus.pending, RunStatus.running, RunStatus.cancelled}:
            child.status = RunStatus.cancelled if cancel_sent else RunStatus.error
            child.error_message = "父运行已取消" if cancel_sent else "桌面数据迭代超时，已请求停止设备任务"
            await db.commit()
