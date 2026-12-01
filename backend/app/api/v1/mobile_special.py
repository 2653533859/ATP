"""Mobile Special Testing API endpoints."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, case as sql_case
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache_decorator import cached_json
from app.core.database import get_db
from app.core.minio_client import presigned_url
from app.core.redis_client import get_json_cache, set_json_cache
from app.models.apk import Apk
from app.models.device import Device, DeviceStatus
from app.models.mobile_special import (
    MobileSpecialTask,
    MobileSpecialRun,
    MobileMetricSample,
    MobileIncident,
    MobileRunArtifact,
    MobileRunEvent,
    RunStatus,
    TaskType,
    TriggerType,
)
from app.schemas.mobile_special import (
    MobileSpecialTaskCreate,
    MobileSpecialTaskUpdate,
    MobileSpecialTaskOut,
    MobileSpecialRunOut,
    MobileSpecialRunListItem,
    MobileMetricSampleOut,
    MobileIncidentOut,
    MobileRunArtifactOut,
    MobileRunEventOut,
    RunTriggerRequest,
)
from app.api.deps import (
    assert_project_access,
    get_current_user,
)
from app.models.user_project import ProjectRole
from app.services.mobile_special_control import request_cancel
from app.services.execution_state import decide_execution_action, execution_action_rejection_detail
from app.services.execution_routing import ANDROID_EXECUTION_QUEUE, enqueue_task
from app.core.config import settings
from app.services.mobile_special_events import sanitize_mobile_payload
from app.services.project_scope import scope_to_visible_projects

router = APIRouter(prefix="/mobile-special", tags=["Android专项测试"])
logger = logging.getLogger(__name__)


def _calc_next_run(cron_expression: str | None) -> datetime | None:
    if not cron_expression:
        return None
    try:
        from croniter import croniter

        now = datetime.now(timezone.utc)
        cron = croniter(cron_expression, now)
        return cron.get_next(datetime)
    except Exception:
        return None


def _refresh_schedule_state(task: MobileSpecialTask) -> None:
    if settings.ATP_LOCAL_MODE:
        task.schedule_enabled = False
        task.next_run_at = None
        return
    if task.schedule_enabled and task.cron_expression:
        task.next_run_at = _calc_next_run(task.cron_expression)
    else:
        task.next_run_at = None


def _enqueue_mobile_run(run_id: int, *, worker_id: str | None = None) -> None:
    from app.services.android_worker_registry import worker_execution_queue
    from app.worker.tasks_mobile_special import run_mobile_special_task

    if settings.ATP_LOCAL_MODE:
        enqueue_task(run_mobile_special_task, (run_id,), ANDROID_EXECUTION_QUEUE)
    elif settings.ANDROID_MULTI_NODE_ENABLED and worker_id:
        enqueue_task(run_mobile_special_task, (run_id,), worker_execution_queue(worker_id))
    else:
        run_mobile_special_task.delay(run_id)


async def _resolve_mobile_run_target(
    db: AsyncSession,
    *,
    device_id: int | None,
    device_serial: str | None,
) -> tuple[int | None, str | None, str | None, int | None]:
    """Validate target device and live worker BEFORE persisting a pending MobileSpecialRun."""
    from app.services.device_resolution import DeviceResolutionError, resolve_device_async
    from app.services.execution_routing import http_status_for_device_resolution, resolve_client_device_target

    try:
        client_target = await resolve_client_device_target(db, device_id=device_id, device_serial=device_serial)
    except DeviceResolutionError as exc:
        raise HTTPException(
            status_code=http_status_for_device_resolution(exc.code),
            detail=f"{exc.code}: {exc.message}",
        ) from exc
    if client_target is not None:
        queue_name, meta = client_target
        return int(meta["device_id"]), str(meta["device_serial"]), queue_name, None

    if not settings.ANDROID_MULTI_NODE_ENABLED or settings.ATP_LOCAL_MODE:
        return device_id, device_serial, None, None

    from app.services.android_worker_registry import AndroidWorkerRegistryError, get_android_worker

    try:
        device = await resolve_device_async(
            db,
            device_id=device_id,
            serial=device_serial,
            require_claimed=True,
        )
    except DeviceResolutionError as exc:
        raise HTTPException(
            status_code=http_status_for_device_resolution(exc.code),
            detail=f"{exc.code}: {exc.message}",
        ) from exc

    resolved_worker_id = (device.worker_id or "").strip()
    try:
        worker_info = await get_android_worker(resolved_worker_id)
    except AndroidWorkerRegistryError as exc:
        raise HTTPException(status_code=503, detail=f"worker_registry_unavailable: {exc}") from exc
    if not worker_info:
        raise HTTPException(
            status_code=503,
            detail=f"worker_offline: 设备所属节点 '{resolved_worker_id}' 当前离线",
        )
    gen = int(worker_info["instance_generation"]) if worker_info.get("instance_generation") is not None else None
    return int(device.id), device.serial, resolved_worker_id, gen


async def _enqueue_mobile_run_or_fail(
    run: MobileSpecialRun,
    db: AsyncSession,
    *,
    worker_id: str | None = None,
    user=None,
    task: MobileSpecialTask | None = None,
) -> None:
    resolved_worker_id = worker_id
    if not resolved_worker_id:
        resolved_dev_id, resolved_serial, resolved_worker_id, _gen = await _resolve_mobile_run_target(
            db,
            device_id=run.device_id,
            device_serial=run.device_serial or (run.config_snapshot or {}).get("device_serial"),
        )
        if resolved_dev_id is not None and run.device_id is None:
            run.device_id = resolved_dev_id
        if resolved_serial and not run.device_serial:
            run.device_serial = resolved_serial

    if resolved_worker_id and resolved_worker_id.startswith("client:") and run.device_id is not None:
        from app.services.desktop_client_service import ClientConflictError, enqueue_client_special_dispatch

        special_task = task or await db.get(MobileSpecialTask, run.task_id)
        if special_task is None or user is None:
            raise HTTPException(status_code=404, detail="Task not found")
        apk_obj = None
        if run.apk_id:
            apk = await db.get(Apk, run.apk_id)
            apk_obj = apk.object_name if apk is not None else None
        try:
            await enqueue_client_special_dispatch(
                db,
                user=user,
                task=special_task,
                run=run,
                device_id=int(run.device_id),
                apk_object_name=apk_obj,
            )
            return
        except ClientConflictError as exc:
            run.status = RunStatus.failed
            run.finished_at = datetime.now(timezone.utc)
            run.summary_json = {"error_message": str(exc)}
            await db.commit()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            err_msg = f"桌面客户端任务派发失败: {str(exc)[:300]}"
            run.status = RunStatus.failed
            run.finished_at = datetime.now(timezone.utc)
            run.summary_json = {"error_message": err_msg}
            await db.commit()
            raise HTTPException(status_code=503, detail=err_msg) from exc

    try:
        _enqueue_mobile_run(run.id, worker_id=resolved_worker_id)
    except Exception as exc:
        err_msg = "本地执行任务投递失败" if settings.ATP_LOCAL_MODE else f"执行任务投递失败: {str(exc)[:300]}"
        run.status = RunStatus.failed
        run.finished_at = datetime.now(timezone.utc)
        run.summary_json = {"error_message": err_msg}
        await db.commit()
        detail = (
            "本地执行任务投递失败，请检查 SQLite 状态"
            if settings.ATP_LOCAL_MODE
            else f"执行任务投递失败: {str(exc)[:300]}"
        )
        raise HTTPException(status_code=503, detail=detail) from exc


async def _resolve_apk_package(
    db: AsyncSession,
    project_id: int,
    apk_id: int | None,
) -> str | None:
    """Validate a selected APK belongs to the task project and return its package."""
    if apk_id is None:
        return None
    apk = await db.get(Apk, apk_id)
    if apk is None or apk.project_id != project_id:
        raise HTTPException(status_code=400, detail="APK does not belong to the selected project")
    if not apk.package_name:
        raise HTTPException(status_code=400, detail="APK package name is not available")
    return apk.package_name


async def _validate_device(
    db: AsyncSession,
    device_id: int | None,
) -> None:
    """Reject a task target that no longer exists before it reaches a Worker."""
    if device_id is None:
        return
    if await db.get(Device, device_id) is None:
        raise HTTPException(status_code=400, detail="设备不存在或已下线")


_MOBILE_STATS_CACHE_TTL = 60


def _mobile_stats_cache_key(name: str, **kwargs) -> str:
    items = ":".join(f"{key}={kwargs[key]}" for key in sorted(kwargs))
    return f"atp:mobile-stats:{name}:{items}"


async def _safe_get_mobile_stats_cache(key: str):
    try:
        return await get_json_cache(key)
    except Exception:
        logger.warning("failed to get mobile stats cache: %s", key, exc_info=True)
        return None


async def _safe_set_mobile_stats_cache(key: str, value) -> None:
    try:
        await set_json_cache(key, value, _MOBILE_STATS_CACHE_TTL)
    except Exception:
        logger.warning("failed to set mobile stats cache: %s", key, exc_info=True)


def _build_mobile_stats_cache_key(name: str, *fields: str):
    def builder(**kwargs) -> str:
        values = {field: kwargs.get(field) for field in fields}
        user = kwargs.get("user") or kwargs.get("_")
        values["user_id"] = getattr(user, "id", None)
        return _mobile_stats_cache_key(name, **values)

    return builder


def _identity(value):
    return value


def _build_run_list_item(run: MobileSpecialRun, task_name: str | None) -> MobileSpecialRunListItem:
    data = MobileSpecialRunOut.model_validate(run, from_attributes=True).model_dump()
    data["task_name"] = task_name
    return MobileSpecialRunListItem(**data)


def _scope_mobile_runs(stmt, user, project_id: int | None = None):
    stmt = stmt.join(MobileSpecialTask, MobileSpecialRun.task_id == MobileSpecialTask.id)
    return scope_to_visible_projects(stmt, MobileSpecialTask.project_id, user, project_id)


async def _get_run_with_access(
    db: AsyncSession,
    user,
    run_id: int,
    min_role: ProjectRole = ProjectRole.viewer,
    *,
    for_update: bool = False,
) -> MobileSpecialRun:
    run = (
        await db.get(MobileSpecialRun, run_id, with_for_update=True)
        if for_update
        else await db.get(MobileSpecialRun, run_id)
    )
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    task = await db.get(MobileSpecialTask, run.task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await assert_project_access(db, user, task.project_id, min_role)
    return run


# ---- Task CRUD ----


@router.get("/tasks", response_model=list[MobileSpecialTaskOut])
async def list_tasks(
    project_id: Optional[int] = None,
    task_type: Optional[TaskType] = None,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """List all mobile special tasks, optionally filtered by project and task type."""
    if project_id is not None:
        await assert_project_access(db, user, project_id, ProjectRole.viewer)
    q = scope_to_visible_projects(select(MobileSpecialTask), MobileSpecialTask.project_id, user, project_id).order_by(
        MobileSpecialTask.updated_at.desc()
    )
    if task_type is not None:
        q = q.where(MobileSpecialTask.task_type == task_type)
    result = await db.execute(q)
    return result.scalars().all()


@router.post("/tasks", response_model=MobileSpecialTaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: MobileSpecialTaskCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Create a new mobile special task."""
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    if settings.ATP_LOCAL_MODE and body.schedule_enabled:
        raise HTTPException(status_code=409, detail="本地 Android 模式仅支持手动执行")
    data = body.model_dump(exclude={"created_by"})
    await _validate_device(db, body.device_id)
    apk_package = await _resolve_apk_package(db, body.project_id, body.apk_id)
    if apk_package and data.get("app_package") and data["app_package"] != apk_package:
        raise HTTPException(status_code=400, detail="app_package must match the selected APK package")
    if apk_package:
        data["app_package"] = apk_package
    # created_by 以当前登录用户为准；schema 中的同名字段仅为兼容内部导入，须排除避免键冲突
    task = MobileSpecialTask(
        **data,
        created_by=current_user.id,
    )
    _refresh_schedule_state(task)
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


@router.get("/tasks/{task_id}", response_model=MobileSpecialTaskOut)
async def get_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get a specific mobile special task."""
    task = await db.get(MobileSpecialTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await assert_project_access(db, user, task.project_id, ProjectRole.viewer)
    return task


@router.patch("/tasks/{task_id}", response_model=MobileSpecialTaskOut)
async def update_task(
    task_id: int,
    body: MobileSpecialTaskUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Update a mobile special task."""
    task = await db.get(MobileSpecialTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await assert_project_access(db, current_user, task.project_id, ProjectRole.editor)

    update_data = body.model_dump(exclude_unset=True)
    if settings.ATP_LOCAL_MODE and update_data.get("schedule_enabled"):
        raise HTTPException(status_code=409, detail="本地 Android 模式仅支持手动执行")
    if "device_id" in update_data:
        await _validate_device(db, update_data["device_id"])
    selected_apk_id = update_data.get("apk_id", task.apk_id)
    if "apk_id" in update_data or "app_package" in update_data:
        apk_package = await _resolve_apk_package(db, task.project_id, selected_apk_id)
        if apk_package and update_data.get("app_package") and update_data["app_package"] != apk_package:
            raise HTTPException(status_code=400, detail="app_package must match the selected APK package")
        if apk_package:
            update_data["app_package"] = apk_package
    for k, v in update_data.items():
        setattr(task, k, v)
    task.updated_by = current_user.id
    _refresh_schedule_state(task)

    await db.commit()
    await db.refresh(task)
    return task


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Delete a mobile special task."""
    task = await db.get(MobileSpecialTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await assert_project_access(db, user, task.project_id, ProjectRole.editor)
    await db.delete(task)
    await db.commit()


# ---- Run trigger / stop ----


@router.post("/tasks/{task_id}/run", response_model=MobileSpecialRunOut, status_code=status.HTTP_201_CREATED)
async def trigger_task_run(
    task_id: int,
    body: RunTriggerRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Manually trigger a mobile special task run."""
    task = await db.get(MobileSpecialTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await assert_project_access(db, current_user, task.project_id, ProjectRole.editor)

    config = dict(task.config_json or {})
    selected_device_id = body.device_id if body.device_id is not None else task.device_id
    selected_apk_id = body.apk_id if body.apk_id is not None else task.apk_id
    await _validate_device(db, selected_device_id)
    if settings.ATP_LOCAL_MODE:
        if selected_device_id is None and not config.get("device_serial"):
            raise HTTPException(status_code=409, detail="请先连接 Android 设备并在 APP 工作台扫描后选择设备")
        if selected_device_id is not None:
            selected_device = await db.get(Device, selected_device_id)
            if selected_device is None or selected_device.status != DeviceStatus.online:
                raise HTTPException(status_code=409, detail="所选 Android 设备不在线，请重新扫描")
    selected_apk_package = await _resolve_apk_package(db, task.project_id, selected_apk_id)
    if body.device_id is not None:
        config["device_id"] = body.device_id
    if selected_apk_id is not None:
        config["apk_id"] = selected_apk_id
        if body.app_package and body.app_package != selected_apk_package:
            raise HTTPException(status_code=400, detail="app_package must match the selected APK package")
        config["app_package"] = selected_apk_package
    elif body.app_package:
        config["app_package"] = body.app_package

    resolved_dev_id, resolved_serial, resolved_worker_id, expected_gen = await _resolve_mobile_run_target(
        db,
        device_id=selected_device_id,
        device_serial=config.get("device_serial"),
    )
    if resolved_worker_id and not resolved_worker_id.startswith("client:"):
        config["_expected_worker_id"] = resolved_worker_id
        if expected_gen is not None:
            config["_expected_generation"] = expected_gen
    if resolved_serial:
        config["device_serial"] = resolved_serial

    run = MobileSpecialRun(
        task_id=task.id,
        task_type=task.task_type,
        status=RunStatus.pending,
        trigger_type=TriggerType.manual,
        triggered_by=current_user.id,
        config_snapshot=config,
        device_id=resolved_dev_id,
        device_serial=resolved_serial,
        apk_id=selected_apk_id,
        app_package=selected_apk_package or body.app_package or task.app_package,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    await _enqueue_mobile_run_or_fail(run, db, worker_id=resolved_worker_id, user=current_user, task=task)
    task.last_run_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(run)

    return run


@router.post("/runs/{run_id}/stop", response_model=MobileSpecialRunOut)
async def stop_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Stop a running mobile special task."""
    run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor, for_update=True)

    current_status = str(getattr(run.status, "value", run.status))
    decision = decide_execution_action("android", current_status, "stop")
    if not decision.allowed:
        raise HTTPException(
            status_code=409,
            detail=execution_action_rejection_detail("android", current_status, "stop", decision),
        )

    from app.models.desktop_client import ClientDispatchJob, ClientDispatchJobStatus
    from app.services import desktop_client_service as desktop_svc

    client_jobs = (
        (
            await db.execute(
                select(ClientDispatchJob).where(
                    ClientDispatchJob.target_run_id == run.id,
                    ClientDispatchJob.job_type != "case_run",
                    ClientDispatchJob.status.in_(
                        [
                            ClientDispatchJobStatus.queued.value,
                            ClientDispatchJobStatus.claimed.value,
                            ClientDispatchJobStatus.running.value,
                        ]
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    for job in client_jobs:
        await desktop_svc.request_cancel_dispatch_job(db, job.id)

    try:
        await asyncio.to_thread(request_cancel, run.id)
    except Exception as exc:
        if not client_jobs:
            raise HTTPException(status_code=503, detail="无法发送停止信号，请稍后重试") from exc

    run.status = RunStatus.stopped
    run.finished_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(run)
    return run


@router.post("/runs/{run_id}/replay", response_model=MobileSpecialRunOut, status_code=status.HTTP_201_CREATED)
async def replay_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Create a new run with the original configuration, including Monkey seed."""
    source_run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)
    task = await db.get(MobileSpecialTask, source_run.task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.task_type != TaskType.stability:
        raise HTTPException(status_code=400, detail="Only Monkey stability runs support replay")

    config = dict(source_run.config_snapshot or {})
    config.pop("_expected_worker_id", None)
    config.pop("_expected_generation", None)
    config["replay_of_run_id"] = source_run.id
    if settings.ATP_LOCAL_MODE:
        if source_run.device_id is None and not (source_run.device_serial or config.get("device_serial")):
            raise HTTPException(status_code=409, detail="请先连接 Android 设备并在 APP 工作台扫描后选择设备")
        if source_run.device_id is not None:
            selected_device = await db.get(Device, source_run.device_id)
            if selected_device is None or selected_device.status != DeviceStatus.online:
                raise HTTPException(status_code=409, detail="所选 Android 设备不在线，请重新扫描")
    resolved_dev_id, resolved_serial, resolved_worker_id, expected_gen = await _resolve_mobile_run_target(
        db,
        device_id=source_run.device_id,
        device_serial=source_run.device_serial or config.get("device_serial"),
    )
    if resolved_worker_id and not resolved_worker_id.startswith("client:"):
        config["_expected_worker_id"] = resolved_worker_id
        if expected_gen is not None:
            config["_expected_generation"] = expected_gen
    if resolved_serial:
        config["device_serial"] = resolved_serial

    replay = MobileSpecialRun(
        task_id=task.id,
        task_type=task.task_type,
        status=RunStatus.pending,
        trigger_type=TriggerType.manual,
        triggered_by=current_user.id,
        config_snapshot=config,
        device_id=resolved_dev_id,
        device_serial=resolved_serial or source_run.device_serial,
        apk_id=source_run.apk_id,
        app_package=source_run.app_package,
    )
    db.add(replay)
    await db.commit()
    await db.refresh(replay)

    await _enqueue_mobile_run_or_fail(replay, db, worker_id=resolved_worker_id, user=current_user, task=task)
    return replay


# ---- Runs / Reports ----


@router.get("/runs", response_model=list[MobileSpecialRunListItem])
async def list_runs(
    task_id: Optional[int] = None,
    task_type: Optional[TaskType] = None,
    status_filter: Optional[RunStatus] = None,
    project_id: Optional[int] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """List mobile special runs with filters."""
    q = (
        select(MobileSpecialRun, MobileSpecialTask.name.label("task_name"))
        .outerjoin(MobileSpecialTask, MobileSpecialRun.task_id == MobileSpecialTask.id)
        .order_by(MobileSpecialRun.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    if task_id is not None:
        q = q.where(MobileSpecialRun.task_id == task_id)
    if task_type is not None:
        q = q.where(MobileSpecialRun.task_type == task_type)
    if status_filter is not None:
        q = q.where(MobileSpecialRun.status == status_filter)
    if project_id is not None:
        await assert_project_access(db, user, project_id, ProjectRole.viewer)
        q = q.where(MobileSpecialTask.project_id == project_id)
    else:
        q = scope_to_visible_projects(q, MobileSpecialTask.project_id, user)

    result = await db.execute(q)
    rows = result.all()
    return [_build_run_list_item(row[0], row.task_name) for row in rows]


@router.get("/runs/{run_id}", response_model=MobileSpecialRunOut)
async def get_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get a specific run."""
    return await _get_run_with_access(db, user, run_id)


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Delete one finished mobile special run record."""
    run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)
    if run.status in {RunStatus.pending, RunStatus.running}:
        raise HTTPException(status_code=409, detail="运行中或排队中的专项记录不能直接删除，请先停止任务")
    await db.delete(run)
    await db.commit()


@router.get("/runs/{run_id}/summary", response_model=dict)
async def get_run_summary(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get the summary JSON for a run."""
    run = await _get_run_with_access(db, user, run_id)
    return run.summary_json or {}


@router.get("/runs/{run_id}/events", response_model=list[MobileRunEventOut])
async def list_run_events(
    run_id: int,
    limit: int = Query(default=1000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Return the ordered execution journal for a run."""
    await _get_run_with_access(db, user, run_id)
    result = await db.execute(
        select(MobileRunEvent)
        .where(MobileRunEvent.run_id == run_id)
        .order_by(MobileRunEvent.sequence.asc())
        .limit(limit)
    )
    return result.scalars().all()


@router.get("/runs/{run_id}/samples", response_model=list[MobileMetricSampleOut])
async def list_run_samples(
    run_id: int,
    metric_type: Optional[str] = None,
    limit: int = Query(default=1000, ge=1, le=10000),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get metric samples for a run."""
    await _get_run_with_access(db, user, run_id)

    q = (
        select(MobileMetricSample)
        .where(MobileMetricSample.run_id == run_id)
        .order_by(MobileMetricSample.sample_time.asc())
        .limit(limit)
    )
    if metric_type is not None:
        q = q.where(MobileMetricSample.metric_type == metric_type)

    result = await db.execute(q)
    return result.scalars().all()


@router.get("/runs/{run_id}/incidents", response_model=list[MobileIncidentOut])
async def list_run_incidents(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get incidents for a run."""
    await _get_run_with_access(db, user, run_id)

    q = select(MobileIncident).where(MobileIncident.run_id == run_id).order_by(MobileIncident.event_time.asc())
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/runs/{run_id}/artifacts", response_model=list[MobileRunArtifactOut])
async def list_run_artifacts(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get artifacts for a run."""
    await _get_run_with_access(db, user, run_id)

    q = select(MobileRunArtifact).where(MobileRunArtifact.run_id == run_id).order_by(MobileRunArtifact.created_at.asc())
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/runs/{run_id}/artifacts/{artifact_id}/url", response_model=dict)
async def get_run_artifact_url(
    run_id: int,
    artifact_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Return a short-lived MinIO URL for a mobile run artifact."""
    await _get_run_with_access(db, user, run_id)
    artifact = await db.get(MobileRunArtifact, artifact_id)
    if not artifact or artifact.run_id != run_id:
        raise HTTPException(status_code=404, detail="Artifact not found")
    try:
        url = await asyncio.to_thread(presigned_url, artifact.file_path)
    except Exception as exc:
        logger.warning("failed to create mobile artifact URL for %s: %s", artifact_id, exc)
        raise HTTPException(status_code=503, detail="Artifact storage is unavailable") from exc
    return {"url": url, "file_name": artifact.file_name}


# ---- Export ----


@router.get("/runs/{run_id}/export/csv")
async def export_run_csv(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Export metric samples of a run as CSV."""
    await _get_run_with_access(db, user, run_id)

    q = (
        select(MobileMetricSample)
        .where(MobileMetricSample.run_id == run_id)
        .order_by(MobileMetricSample.sample_time.asc())
    )
    result = await db.execute(q)
    samples = result.scalars().all()

    if not samples:
        raise HTTPException(status_code=404, detail="No samples found for this run")

    lines = ["id,run_id,sample_time,metric_type,metric_value,source"]
    for s in samples:
        lines.append(
            f"{s.id},{s.run_id},{s.sample_time.isoformat()},{s.metric_type.value},{s.metric_value},{s.source or ''}"
        )

    csv_content = "\n".join(lines)
    filename = f"mobile_run_{run_id}_metrics.csv"

    from fastapi.responses import Response

    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/runs/{run_id}/export/json")
async def export_run_json(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Export full run report as JSON (samples + incidents + summary)."""
    run = await _get_run_with_access(db, user, run_id)

    # Fetch task name
    task = await db.get(MobileSpecialTask, run.task_id)
    task_name = task.name if task else None

    # Fetch samples
    samples_q = (
        select(MobileMetricSample)
        .where(MobileMetricSample.run_id == run_id)
        .order_by(MobileMetricSample.sample_time.asc())
    )
    samples_result = await db.execute(samples_q)
    samples = samples_result.scalars().all()

    # Fetch incidents
    incidents_q = select(MobileIncident).where(MobileIncident.run_id == run_id)
    incidents_result = await db.execute(incidents_q)
    incidents = incidents_result.scalars().all()

    # Fetch execution timeline
    events_q = select(MobileRunEvent).where(MobileRunEvent.run_id == run_id).order_by(MobileRunEvent.sequence.asc())
    events_result = await db.execute(events_q)
    events = events_result.scalars().all()

    # Fetch artifacts
    artifacts_q = select(MobileRunArtifact).where(MobileRunArtifact.run_id == run_id)
    artifacts_result = await db.execute(artifacts_q)
    artifacts = artifacts_result.scalars().all()

    report = {
        "run": {
            "id": run.id,
            "task_id": run.task_id,
            "task_name": task_name,
            "task_type": run.task_type.value,
            "status": run.status.value,
            "device_serial": run.device_serial,
            "app_package": run.app_package,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "duration_ms": run.duration_ms,
            "trigger_type": run.trigger_type.value,
            "summary": sanitize_mobile_payload(run.summary_json),
            "config_snapshot": sanitize_mobile_payload(run.config_snapshot),
        },
        "samples": [
            {
                "id": s.id,
                "sample_time": s.sample_time.isoformat(),
                "metric_type": s.metric_type.value,
                "metric_value": s.metric_value,
                "source": s.source,
                "extra": s.extra_json,
            }
            for s in samples
        ],
        "incidents": [
            {
                "id": i.id,
                "incident_type": i.incident_type.value,
                "event_time": i.event_time.isoformat(),
                "title": i.title,
                "detail": i.detail,
                "process_name": i.process_name,
                "thread_name": i.thread_name,
            }
            for i in incidents
        ],
        "events": [
            {
                "id": event.id,
                "sequence": event.sequence,
                "event_time": event.event_time.isoformat(),
                "event_type": event.event_type,
                "phase": event.phase,
                "action": event.action,
                "level": event.level,
                "message": event.message,
                "parameters": event.parameters_json,
                "result": event.result_json,
                "duration_ms": event.duration_ms,
            }
            for event in events
        ],
        "artifacts": [
            {
                "id": a.id,
                "artifact_type": a.artifact_type.value,
                "file_name": a.file_name,
                "file_path": a.file_path,
                "file_size": a.file_size,
                "created_at": a.created_at.isoformat(),
            }
            for a in artifacts
        ],
    }

    from fastapi.responses import Response
    import json

    return Response(
        content=json.dumps(report, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename=mobile_run_{run_id}_report.json"},
    )


# ---- Statistics ----


@router.get("/statistics/overview", response_model=dict)
@cached_json(
    key_builder=_build_mobile_stats_cache_key("overview", "project_id", "days"),
    serializer=_identity,
    deserializer=_identity,
    read_cache=_safe_get_mobile_stats_cache,
    write_cache=_safe_set_mobile_stats_cache,
)
async def get_mobile_special_overview(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get overview statistics for mobile special testing."""
    from datetime import timedelta

    since = datetime.now(timezone.utc) - timedelta(days=days)
    since_7d = datetime.now(timezone.utc) - timedelta(days=7)

    # Total runs
    total_q = select(func.count(MobileSpecialRun.id)).where(MobileSpecialRun.created_at >= since)
    total_q = _scope_mobile_runs(total_q, user, project_id)
    total_runs = (await db.execute(total_q)).scalar() or 0

    # Completed runs
    completed_q = select(func.count(MobileSpecialRun.id)).where(
        MobileSpecialRun.created_at >= since,
        MobileSpecialRun.status == RunStatus.completed,
    )
    completed_q = _scope_mobile_runs(completed_q, user, project_id)
    completed_runs = (await db.execute(completed_q)).scalar() or 0

    # Failed runs
    failed_q = select(func.count(MobileSpecialRun.id)).where(
        MobileSpecialRun.created_at >= since,
        MobileSpecialRun.status == RunStatus.failed,
    )
    failed_q = _scope_mobile_runs(failed_q, user, project_id)
    failed_runs = (await db.execute(failed_q)).scalar() or 0

    # Running runs
    running_q = select(func.count(MobileSpecialRun.id)).where(
        MobileSpecialRun.created_at >= since,
        MobileSpecialRun.status == RunStatus.running,
    )
    running_q = _scope_mobile_runs(running_q, user, project_id)
    running_runs = (await db.execute(running_q)).scalar() or 0

    # Average duration for completed runs
    avg_dur_q = select(func.avg(MobileSpecialRun.duration_ms)).where(
        MobileSpecialRun.created_at >= since,
        MobileSpecialRun.status == RunStatus.completed,
        MobileSpecialRun.duration_ms.isnot(None),
    )
    avg_dur_q = _scope_mobile_runs(avg_dur_q, user, project_id)
    avg_duration_ms = (await db.execute(avg_dur_q)).scalar()

    # Total incidents
    incident_count_q = select(func.count(MobileIncident.id)).where(MobileIncident.event_time >= since)
    incident_count_q = incident_count_q.join(MobileSpecialRun, MobileIncident.run_id == MobileSpecialRun.id)
    incident_count_q = _scope_mobile_runs(incident_count_q, user, project_id)
    total_incidents = (await db.execute(incident_count_q)).scalar() or 0

    # Recent runs 7d
    recent_q = select(func.count(MobileSpecialRun.id)).where(
        MobileSpecialRun.created_at >= since_7d,
        MobileSpecialRun.status.in_([RunStatus.completed, RunStatus.failed]),
    )
    recent_q = _scope_mobile_runs(recent_q, user, project_id)
    recent_runs_7d = (await db.execute(recent_q)).scalar() or 0

    pass_rate = round(completed_runs / total_runs * 100, 1) if total_runs > 0 else 0.0

    result = {
        "total_runs": total_runs,
        "completed_runs": completed_runs,
        "failed_runs": failed_runs,
        "running_runs": running_runs,
        "pass_rate": pass_rate,
        "avg_duration_ms": round(float(avg_duration_ms), 0) if avg_duration_ms else None,
        "total_incidents": total_incidents,
        "recent_runs_7d": recent_runs_7d,
    }
    return result


@router.get("/statistics/trend", response_model=list[dict])
@cached_json(
    key_builder=_build_mobile_stats_cache_key("trend", "project_id", "days"),
    serializer=_identity,
    deserializer=_identity,
    read_cache=_safe_get_mobile_stats_cache,
    write_cache=_safe_set_mobile_stats_cache,
)
async def get_mobile_special_trend(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get daily trend statistics for mobile special testing."""
    from datetime import timedelta
    from app.services.date_bucket import date_bucket

    since = datetime.now(timezone.utc) - timedelta(days=days)
    date_col = date_bucket(MobileSpecialRun.created_at, "daily").label("date")

    completed_filter = MobileSpecialRun.status == RunStatus.completed
    failed_filter = MobileSpecialRun.status == RunStatus.failed

    base_select = [
        date_col,
        func.count(MobileSpecialRun.id).label("total"),
        func.sum(sql_case((completed_filter, 1), else_=0)).label("completed"),
        func.sum(sql_case((failed_filter, 1), else_=0)).label("failed"),
    ]

    stmt = select(*base_select).where(MobileSpecialRun.created_at >= since).group_by(date_col).order_by(date_col)

    stmt = _scope_mobile_runs(stmt, user, project_id)

    rows = (await db.execute(stmt)).all()
    result = [
        {
            "date": str(r.date),
            "total": r.total,
            "completed": r.completed or 0,
            "failed": r.failed or 0,
            "pass_rate": round((r.completed or 0) / r.total * 100, 1) if r.total else 0.0,
        }
        for r in rows
    ]
    return result


@router.get("/statistics/task-stats", response_model=list[dict])
@cached_json(
    key_builder=_build_mobile_stats_cache_key("task-stats", "project_id", "days", "limit"),
    serializer=_identity,
    deserializer=_identity,
    read_cache=_safe_get_mobile_stats_cache,
    write_cache=_safe_set_mobile_stats_cache,
)
async def get_task_statistics(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get per-task statistics summary."""
    from datetime import timedelta

    since = datetime.now(timezone.utc) - timedelta(days=days)

    completed_filter = MobileSpecialRun.status == RunStatus.completed
    failed_filter = MobileSpecialRun.status == RunStatus.failed

    stmt = (
        select(
            MobileSpecialTask.id.label("task_id"),
            MobileSpecialTask.name.label("task_name"),
            MobileSpecialTask.task_type,
            func.count(MobileSpecialRun.id).label("total_runs"),
            func.sum(sql_case((completed_filter, 1), else_=0)).label("completed_runs"),
            func.sum(sql_case((failed_filter, 1), else_=0)).label("failed_runs"),
            func.max(MobileSpecialRun.created_at).label("last_run_at"),
        )
        .join(MobileSpecialRun, MobileSpecialTask.id == MobileSpecialRun.task_id)
        .where(MobileSpecialRun.created_at >= since)
        .group_by(MobileSpecialTask.id, MobileSpecialTask.name, MobileSpecialTask.task_type)
        .order_by(func.count(MobileSpecialRun.id).desc())
        .limit(limit)
    )

    stmt = scope_to_visible_projects(stmt, MobileSpecialTask.project_id, user, project_id)

    rows = (await db.execute(stmt)).all()
    result = [
        {
            "task_id": r.task_id,
            "task_name": r.task_name,
            "task_type": r.task_type.value if hasattr(r.task_type, "value") else str(r.task_type),
            "total_runs": r.total_runs,
            "completed_runs": r.completed_runs or 0,
            "failed_runs": r.failed_runs or 0,
            "pass_rate": round((r.completed_runs or 0) / r.total_runs * 100, 1) if r.total_runs else 0.0,
            "last_run_at": r.last_run_at.isoformat() if r.last_run_at else None,
        }
        for r in rows
    ]
    return result


@router.post("/runs/{run_id}/perfetto-analyze", response_model=dict)
async def analyze_run_perfetto(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Analyze the run's Perfetto trace artifact (or synthesize a gfxinfo fallback analysis)."""
    import tempfile
    from pathlib import Path
    from sqlalchemy.orm.attributes import flag_modified
    from app.core.minio_client import download_file
    from app.models.mobile_special import ArtifactType
    from app.services.mobile_special.jank_analyzer import (
        analyze_perfetto_trace,
        build_gfxinfo_fallback_analysis,
    )

    run = await _get_run_with_access(db, user, run_id, min_role=ProjectRole.editor, for_update=True)
    package_name = run.app_package or (run.config_snapshot or {}).get("app_package") or ""

    artifacts_res = await db.execute(
        select(MobileRunArtifact)
        .where(
            MobileRunArtifact.run_id == run_id,
            MobileRunArtifact.artifact_type == ArtifactType.trace,
        )
        .order_by(MobileRunArtifact.created_at.desc())
        .limit(1)
    )
    trace_artifact = artifacts_res.scalar_one_or_none()
    analysis_payload: dict | None = None
    if trace_artifact is not None:
        with tempfile.NamedTemporaryFile(prefix=f"atp_tp_{run_id}_", suffix=".perfetto-trace", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            await asyncio.to_thread(download_file, trace_artifact.file_path, str(tmp_path))
            analysis_payload = await asyncio.to_thread(analyze_perfetto_trace, str(tmp_path), str(package_name))
        except Exception as exc:
            analysis_payload = {"status": "FAILED", "analysis": None, "error": str(exc)}
        finally:
            tmp_path.unlink(missing_ok=True)

    samples_q = await db.execute(
        select(MobileMetricSample)
        .where(MobileMetricSample.run_id == run_id)
        .order_by(MobileMetricSample.sample_time.asc())
    )
    samples = [{"metric_type": s.metric_type.value, "metric_value": s.metric_value} for s in samples_q.scalars().all()]
    summary = dict(run.summary_json or {})
    if analysis_payload is None:
        analysis_payload = build_gfxinfo_fallback_analysis(summary, samples)
    elif analysis_payload.get("status") != "ANALYZED" and not analysis_payload.get("analysis"):
        fallback = build_gfxinfo_fallback_analysis(summary, samples)
        analysis_payload["fallback_analysis"] = fallback.get("analysis")

    summary["perfetto_analysis"] = analysis_payload
    run.summary_json = summary
    flag_modified(run, "summary_json")
    await db.commit()
    return analysis_payload


@router.post("/runs/{run_id}/jank-ai-summary", response_model=dict)
async def generate_run_jank_ai_summary(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Generate an evidence-bounded AI/heuristic jank diagnosis summary for a fluency run."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.api.v1.ai_case_generation import _resolve_llm_config
    from app.services.mobile_special.jank_ai_service import generate_jank_ai_summary
    from app.services.mobile_special.jank_analyzer import build_gfxinfo_fallback_analysis

    run = await _get_run_with_access(db, user, run_id, min_role=ProjectRole.editor, for_update=True)
    task = await db.get(MobileSpecialTask, run.task_id)
    project_id = task.project_id if task else None
    summary = dict(run.summary_json or {})
    perfetto_payload = summary.get("perfetto_analysis")
    if not isinstance(perfetto_payload, dict) or (
        not perfetto_payload.get("analysis") and not perfetto_payload.get("fallback_analysis")
    ):
        samples_q = await db.execute(
            select(MobileMetricSample)
            .where(MobileMetricSample.run_id == run_id)
            .order_by(MobileMetricSample.sample_time.asc())
        )
        samples = [
            {"metric_type": s.metric_type.value, "metric_value": s.metric_value} for s in samples_q.scalars().all()
        ]
        perfetto_payload = build_gfxinfo_fallback_analysis(summary, samples)

    normalized_for_ai = {
        "analysis": perfetto_payload.get("analysis") or perfetto_payload.get("fallback_analysis") or {}
    }
    config, api_key = await _resolve_llm_config(db, project_id)
    try:
        result = await generate_jank_ai_summary(
            package_name=run.app_package or (run.config_snapshot or {}).get("app_package") or "unknown",
            device_info=run.device_serial or "",
            analysis_payload=normalized_for_ai,
            config=config,
            api_key=api_key,
        )
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=429 if "上限" in msg else 400, detail=msg) from exc
    summary["jank_ai_summary"] = result
    run.summary_json = summary
    flag_modified(run, "summary_json")
    await db.commit()
    return result
