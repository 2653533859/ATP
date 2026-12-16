"""Celery tasks for mobile special testing domain."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.worker.celery_app import celery_app
from app.worker.async_runner import run_async
from app.models.bootstrap import load_all_models
from app.core.redis_client import publish_run_event
from app.services.device_leases import (
    DeviceLeaseConflict,
    acquire_device_lease,
    release_device_lease,
)
from app.services.mobile_special_control import clear_cancel_request, is_cancel_requested
from app.services.mobile_special_control import create_control_client
from app.services.mobile_special_events import MobileRunEventRecorder
from app.services.execution_run_leases import ExecutionLeaseConflict, execution_run_lease
import logging

logger = logging.getLogger(__name__)

load_all_models()


async def _safe_publish_run_event(run_id: int, payload: dict) -> None:
    try:
        await publish_run_event(run_id, payload, run_type="mobile")
    except Exception:
        logger.exception(f"Failed to publish event for run {run_id}")


@celery_app.task(bind=True, name="run_mobile_special_task")
def run_mobile_special_task(self, run_id: int):
    """统一执行入口，根据 task_type 路由到对应 executor"""
    from sqlalchemy import update

    from app.core.database import AsyncSessionLocal
    from app.models.mobile_special import MobileSpecialRun, MobileSpecialTask, RunStatus, TaskType

    control_client = create_control_client()
    claimed = False
    headers = getattr(getattr(self, "request", None), "headers", None) or {}
    identity = headers.get("atp_run_identity")

    async def _execute():
        nonlocal claimed
        async with AsyncSessionLocal() as db:
            # 已持有执行租约。与停止接口、超时清理竞争时，仅允许领取仍在排队的运行。
            claim = (
                update(MobileSpecialRun)
                .where(MobileSpecialRun.id == run_id, MobileSpecialRun.status == RunStatus.pending)
                .values(status=RunStatus.running)
            )
            if identity:
                claim = claim.where(MobileSpecialRun.config_snapshot["_schedule_identity"].as_string() == identity)
            run = await db.scalar(claim.returning(MobileSpecialRun))
            if run is None:
                logger.info("Skipped missing or non-pending mobile special run %s", run_id)
                return
            await db.commit()
            claimed = True
            events = MobileRunEventRecorder(db, run_id)
            await events.initialize()
            await events.record(
                event_type="run_received",
                phase="dispatch",
                action="load_run",
                parameters={"run_id": run_id},
                result={"status": run.status.value if hasattr(run.status, "value") else str(run.status)},
            )

            async def stopped_before_execution() -> bool:
                await db.refresh(run, attribute_names=["status", "finished_at"])
                if run.status != RunStatus.running:
                    return True
                if not is_cancel_requested(run_id, client=control_client):
                    return False
                run.status = RunStatus.stopped
                run.finished_at = run.finished_at or datetime.now(timezone.utc)
                await db.commit()
                await events.record(
                    event_type="run_stopped",
                    phase="dispatch",
                    action="cancel_before_start",
                    result={"status": RunStatus.stopped.value},
                )
                return True

            if await stopped_before_execution():
                return

            task = await db.get(MobileSpecialTask, run.task_id)
            if not task:
                run.status = RunStatus.failed
                run.finished_at = datetime.now(timezone.utc)
                run.summary_json = {"error_message": "Task not found"}
                await db.commit()
                await events.record(
                    event_type="dispatch_error",
                    phase="dispatch",
                    level="error",
                    message="Task not found",
                    result={"ok": False},
                )
                return

            run.config_snapshot = _merge_run_config(task.config_json, run.config_snapshot)
            run.task_type = task.task_type
            run.device_id = _resolve_run_device_id(run, task)
            run.apk_id = run.apk_id or task.apk_id
            run.app_package = _resolve_run_app_package(run, task)

            from app.core.config import settings
            from app.services.android_worker_registry import verify_worker_execution_target
            from app.services.device_resolution import DeviceResolutionError, resolve_device_async

            expected_worker = (run.config_snapshot or {}).get("_expected_worker_id")
            expected_gen = (run.config_snapshot or {}).get("_expected_generation")
            if expected_worker is not None or expected_gen is not None:
                ok_target, reject_reason = verify_worker_execution_target(
                    expected_worker_id=str(expected_worker) if expected_worker else None,
                    expected_generation=int(expected_gen) if expected_gen is not None else None,
                )
                if not ok_target:
                    err_msg = f"{reject_reason}: 执行节点身份或代次不匹配，拒绝执行旧任务"
                    run.status = RunStatus.failed
                    run.finished_at = datetime.now(timezone.utc)
                    run.summary_json = {"error_message": err_msg}
                    await db.commit()
                    await _safe_publish_run_event(
                        run_id,
                        {
                            "type": "completed",
                            "run_id": run_id,
                            "status": "failed",
                            "progress": 100,
                            "current_step": "执行节点校验失败",
                            "error": err_msg,
                            "summary": run.summary_json,
                        },
                    )
                    return

            candidate_serial = run.device_serial or (run.config_snapshot or {}).get("device_serial")
            require_claimed = bool(settings.ANDROID_MULTI_NODE_ENABLED)
            if require_claimed or (run.device_id is None and candidate_serial):
                try:
                    resolved_device = await resolve_device_async(
                        db,
                        device_id=run.device_id,
                        serial=str(candidate_serial) if candidate_serial else None,
                        require_claimed=require_claimed,
                    )
                    run.device_id = int(resolved_device.id)
                    run.device_serial = getattr(resolved_device, "serial", None) or candidate_serial
                    active_worker = settings.ANDROID_WORKER_ID.strip()
                    dev_worker = (getattr(resolved_device, "worker_id", None) or "").strip()
                    if require_claimed and active_worker and dev_worker != active_worker:
                        err_msg = (
                            f"worker_id_mismatch: 设备归属节点为 {dev_worker or '未认领'}，当前节点为 {active_worker}"
                        )
                        run.status = RunStatus.failed
                        run.finished_at = datetime.now(timezone.utc)
                        run.summary_json = {"error_message": err_msg}
                        await db.commit()
                        await _safe_publish_run_event(
                            run_id,
                            {
                                "type": "completed",
                                "run_id": run_id,
                                "status": "failed",
                                "progress": 100,
                                "current_step": "执行节点校验失败",
                                "error": err_msg,
                                "summary": run.summary_json,
                            },
                        )
                        return
                except DeviceResolutionError as exc:
                    if require_claimed or exc.code in {"device_serial_ambiguous", "device_identity_mismatch"}:
                        run.status = RunStatus.failed
                        run.finished_at = datetime.now(timezone.utc)
                        run.summary_json = {"error_message": f"{exc.code}: {exc.message}"}
                        await db.commit()
                        await _safe_publish_run_event(
                            run_id,
                            {
                                "type": "completed",
                                "run_id": run_id,
                                "status": "failed",
                                "progress": 100,
                                "current_step": "设备解析失败",
                                "error": f"{exc.code}: {exc.message}",
                                "summary": run.summary_json,
                            },
                        )
                        return

            run.device_serial = (
                run.device_serial
                or run.config_snapshot.get("device_serial")
                or await _get_device_serial(db, run.device_id)
            )
            if run.device_serial:
                run.config_snapshot["device_serial"] = run.device_serial
            await db.commit()
            await events.record(
                event_type="configuration",
                phase="device_setup",
                action="resolve_run_config",
                parameters={
                    "task_type": task.task_type.value,
                    "device_id": run.device_id,
                    "device_serial": run.device_serial,
                    "app_package": run.app_package,
                },
                result={"ok": True},
            )
            lease_token: str | None = None
            if run.device_id is not None:
                try:
                    lease = await acquire_device_lease(
                        db,
                        run.device_id,
                        owner_id=run.triggered_by,
                        owner_label=f"mobile-run:{run_id}",
                        ttl_seconds=_mobile_special_lease_ttl(run.config_snapshot or {}),
                    )
                    lease_token = lease.lease_token
                    await db.commit()
                    await events.record(
                        event_type="device_lease",
                        phase="device_setup",
                        action="acquire_device_lease",
                        level="info",
                        message="设备租约获取成功",
                        result={"ok": True, "lease_acquired": True},
                    )
                except (DeviceLeaseConflict, LookupError) as exc:
                    run.status = RunStatus.failed
                    run.finished_at = datetime.now(timezone.utc)
                    run.summary_json = {"error_message": f"设备租约冲突: {exc}"}
                    await db.commit()
                    await events.record(
                        event_type="device_lease",
                        phase="device_setup",
                        action="acquire_device_lease",
                        level="error",
                        message="设备租约获取失败",
                        result={"ok": False, "lease_acquired": False, "error": str(exc)[:500]},
                    )
                    await _safe_publish_run_event(
                        run_id,
                        {
                            "type": "log",
                            "run_id": run_id,
                            "level": "error",
                            "message": f"设备租约获取失败：{exc}",
                        },
                    )
                    await _safe_publish_run_event(
                        run_id,
                        {
                            "type": "completed",
                            "run_id": run_id,
                            "status": "failed",
                            "progress": 100,
                            "current_step": "设备租约获取失败",
                            "device_status": "offline",
                            "error": str(exc)[:500],
                        },
                    )
                    return

            preflight_started = False
            try:
                await _safe_publish_run_event(
                    run_id,
                    {
                        "type": "run_status",
                        "run_id": run_id,
                        "status": "running",
                        "phase": "device_setup",
                        "progress": 15,
                        "current_step": "连接 Android 设备",
                        "device_serial": run.device_serial,
                        "device_status": "online" if run.device_serial else "unknown",
                    },
                )
                await _safe_publish_run_event(
                    run_id,
                    {
                        "type": "log",
                        "run_id": run_id,
                        "level": "info",
                        "message": f"已选择设备 {run.device_serial or '自动发现'}，开始执行前置操作",
                    },
                )
                await events.record(
                    event_type="dispatch",
                    phase="executor",
                    action="start_executor",
                    parameters={"task_type": task.task_type.value},
                    result={"ok": True},
                )

                from app.models.apk import Apk
                from app.services.mobile_special.preflight import run_android_preflight

                apk = await db.get(Apk, run.apk_id) if run.apk_id is not None else None
                if apk is not None and apk.project_id != task.project_id:
                    raise RuntimeError("APK 资产不属于当前项目")
                if apk is not None and not run.app_package and apk.package_name:
                    run.app_package = apk.package_name
                    run.config_snapshot["app_package"] = apk.package_name
                if await stopped_before_execution():
                    return
                preflight_started = True
                preflight_result = await run_android_preflight(
                    serial=run.device_serial or "",
                    package=run.app_package,
                    config=run.config_snapshot,
                    apk_object_name=apk.object_name if apk is not None else None,
                )
                await _safe_publish_run_event(
                    run_id,
                    {
                        "type": "phase",
                        "run_id": run_id,
                        "phase": "preflight",
                        "progress": 25,
                        "current_step": "执行 Android 前置操作",
                        "device_serial": run.device_serial,
                        "device_status": "online",
                    },
                )
                await _safe_publish_run_event(
                    run_id,
                    {
                        "type": "log",
                        "run_id": run_id,
                        "level": "info",
                        "message": "前置操作完成，准备启动专项执行器",
                    },
                )
                await events.record(
                    event_type="phase",
                    phase="device_setup",
                    action="preflight",
                    parameters={"device_serial": run.device_serial, "app_package": run.app_package},
                    result={"ok": True, "actions": preflight_result.get("actions", [])},
                )
                if "launch_before" in (preflight_result.get("actions") or []):
                    # Executors also support auto_start; avoid launching the same app twice.
                    run.config_snapshot["auto_start"] = False
                    await db.commit()

                if await stopped_before_execution():
                    return

                # 路由到对应 executor
                if task.task_type == TaskType.performance:
                    from app.worker.executors import run_mobile_special_perf

                    await run_mobile_special_perf(
                        db,
                        run,
                        recorder=events,
                        cancel_check=lambda: is_cancel_requested(run_id, client=control_client),
                    )
                elif task.task_type == TaskType.stability:
                    from app.worker.executors import run_mobile_special_stability

                    await run_mobile_special_stability(
                        db,
                        run,
                        recorder=events,
                        cancel_check=lambda: is_cancel_requested(run_id, client=control_client),
                    )
                elif task.task_type == TaskType.fluency:
                    from app.worker.executors import run_mobile_special_fluency

                    await run_mobile_special_fluency(
                        db,
                        run,
                        recorder=events,
                        cancel_check=lambda: is_cancel_requested(run_id, client=control_client),
                    )
                else:
                    err_msg = f"Unknown task_type: {task.task_type}"
                    run.status = RunStatus.failed
                    run.finished_at = datetime.now(timezone.utc)
                    run.summary_json = {"error_message": err_msg}
                    await db.commit()
                    await _safe_publish_run_event(
                        run_id,
                        {
                            "type": "completed",
                            "run_id": run_id,
                            "status": "failed",
                            "progress": 100,
                            "current_step": "未知专项类型",
                            "error": err_msg,
                            "summary": run.summary_json,
                        },
                    )

            except Exception as e:
                if await stopped_before_execution():
                    return
                logger.exception(f"Mobile special run {run_id} failed: {e}")
                run.status = RunStatus.failed
                run.finished_at = datetime.now(timezone.utc)
                run.summary_json = {"error_message": str(e)[:500]}
                await db.commit()
                await events.record(
                    event_type="run_error",
                    phase="dispatch",
                    action="exception",
                    level="error",
                    message=str(e)[:4000],
                    result={"ok": False, "error": str(e)[:500]},
                )
                await _safe_publish_run_event(
                    run_id,
                    {
                        "type": "log",
                        "run_id": run_id,
                        "level": "error",
                        "message": str(e)[:500],
                    },
                )
                await _safe_publish_run_event(
                    run_id,
                    {
                        "type": "completed",
                        "run_id": run_id,
                        "status": "failed",
                        "progress": 100,
                        "current_step": "执行失败",
                        "device_status": "online" if run.device_serial else "unknown",
                        "error": str(e)[:500],
                        "summary": run.summary_json,
                    },
                )
            finally:
                try:
                    from app.services.mobile_special_artifacts import capture_mobile_run_artifacts

                    if preflight_started:
                        await capture_mobile_run_artifacts(db, run, events)
                except Exception:
                    # 设备日志/截图属于辅助证据，不能覆盖专项执行本身的成功或失败状态。
                    logger.exception("Failed to capture final Android artifacts for mobile run %s", run_id)
                try:
                    from app.services.mobile_special.preflight import run_android_postflight

                    if preflight_started and run.device_serial:
                        await run_android_postflight(
                            serial=run.device_serial,
                            package=run.app_package,
                            config=run.config_snapshot or {},
                        )
                        await events.record(
                            event_type="phase",
                            phase="cleanup",
                            action="postflight",
                            result={"ok": True},
                        )
                except Exception:
                    logger.exception("Failed to apply Android postflight for mobile run %s", run_id)
                if lease_token:
                    try:
                        await release_device_lease(db, run.device_id, lease_token)
                        await db.commit()
                    except Exception:
                        logger.exception("Failed to release device lease for mobile run %s", run_id)

    try:
        try:
            with execution_run_lease("android", run_id, self, run_identity=identity):
                run_async(_execute())
        except ExecutionLeaseConflict as exc:
            logger.warning("Skipped duplicate Android run delivery %s: %s", run_id, exc)
    finally:
        if claimed:
            clear_cancel_request(run_id, client=control_client)
        control_client.close()


def _merge_run_config(task_config: dict[str, Any] | None, run_config: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(task_config or {})
    merged.update(run_config or {})
    return merged


# 计划时长之外留给安装、启动、收尾的余量。
MOBILE_SPECIAL_LEASE_MARGIN_SECONDS = 600


def _mobile_special_lease_ttl(config: dict[str, Any]) -> int:
    """专项运行期间不续租，租约须覆盖计划时长。

    否则租约中途过期，被定时回收后，运行中的设备会显示为空闲、可以再次触发。
    进程异常退出时，执行租约回收和本地重启恢复会释放这把设备租约，不必等它到期。
    """

    def seconds(key: str) -> int:
        try:
            return max(0, int(config.get(key) or 0))
        except (TypeError, ValueError):
            return 0

    # 性能与稳定性任务按 duration_seconds 持续运行；流畅度任务按阶段执行，没有总时长配置。
    planned = seconds("duration_seconds")
    configured = seconds("device_lease_ttl_seconds") or 900
    return max(900, configured, (planned + MOBILE_SPECIAL_LEASE_MARGIN_SECONDS) if planned else 0)


def _resolve_run_device_id(run, task) -> int | None:
    config = run.config_snapshot or {}
    device_id = config.get("device_id")
    if isinstance(device_id, int):
        return device_id
    if run.device_id is not None:
        return run.device_id
    return task.device_id


def _resolve_run_app_package(run, task) -> str | None:
    config = run.config_snapshot or {}
    return config.get("app_package") or run.app_package or task.app_package


async def _get_device_serial(db, device_id: int | None) -> str | None:
    """根据设备 ID 获取 serial。"""
    if device_id is None:
        return None

    from app.models.device import Device

    device = await db.get(Device, device_id)
    if device:
        return device.serial
    return None


@celery_app.task(name="check_mobile_special_schedules")
def check_mobile_special_schedules():
    """每分钟检查启用的专项任务调度，到期则触发执行"""
    from app.core.database import AsyncSessionLocal
    from app.models.device import Device
    from app.models.mobile_special import MobileSpecialTask, MobileSpecialRun, RunStatus, TriggerType
    from app.services.desktop_runs import claim_server_schedule, uses_desktop_schedule
    from app.services.execution_dispatch import record_dispatch
    from croniter import croniter
    from sqlalchemy import select, update

    async def _check():
        async with AsyncSessionLocal() as db:
            now = datetime.now(timezone.utc)
            q = select(MobileSpecialTask).where(
                MobileSpecialTask.schedule_enabled == True,  # noqa: E712
                MobileSpecialTask.cron_expression.isnot(None),
                MobileSpecialTask.next_run_at.isnot(None),
                MobileSpecialTask.next_run_at <= now,
            )
            result = await db.execute(q)
            tasks = result.scalars().all()

            from app.core.config import settings
            from app.models.user import User
            from app.services.android_worker_registry import (
                AndroidWorkerRegistryError,
                get_android_worker,
                worker_execution_queue,
            )
            from app.services.desktop_client_service import ClientConflictError, enqueue_client_special_dispatch
            from app.services.device_resolution import DeviceResolutionError, resolve_device_async
            from app.services.execution_routing import resolve_client_device_target

            for task in tasks:
                # 领取与创建 Run 在同一事务内，避免重复扫描或旧配置覆盖用户刚修改的计划。
                claim = (
                    update(MobileSpecialTask)
                    .where(
                        MobileSpecialTask.id == task.id,
                        MobileSpecialTask.next_run_at == task.next_run_at,
                        MobileSpecialTask.updated_at == task.updated_at,
                        MobileSpecialTask.schedule_enabled.is_(True),
                    )
                    .execution_options(synchronize_session=False)
                )
                try:
                    next_at = croniter(task.cron_expression, now).get_next(datetime)
                except (ValueError, KeyError, OverflowError):
                    await db.execute(claim.values(schedule_enabled=False, next_run_at=None))
                    await db.commit()
                    logger.warning("Disabled invalid mobile special schedule %s", task.id)
                    continue
                claimed = await db.execute(claim.values(next_run_at=next_at))
                if claimed.rowcount != 1:
                    await db.commit()
                    continue
                # 离线桌面也会按缓存触发，不能因节点不在线再创建失败记录或回退到 Worker。
                device = await db.get(Device, task.device_id) if task.device_id is not None else None
                if uses_desktop_schedule(task, device) or not await claim_server_schedule(db, task):
                    await db.commit()
                    continue

                cfg_snapshot = dict(task.config_json or {})
                target_queue: str | None = None
                target_client_id: str | None = None
                client_owner_id: int | None = None
                dispatch_error: str | None = None
                resolved_dev_id = task.device_id
                resolved_serial = cfg_snapshot.get("device_serial")

                client_target: tuple[str, dict[str, Any]] | None = None
                try:
                    client_target = await resolve_client_device_target(
                        db,
                        device_id=resolved_dev_id,
                        device_serial=str(resolved_serial) if resolved_serial else None,
                    )
                except DeviceResolutionError as exc:
                    dispatch_error = f"{exc.code}: {exc.message}"

                if client_target is not None:
                    _q, cmeta = client_target
                    resolved_dev_id = int(cmeta["device_id"])
                    resolved_serial = str(cmeta["device_serial"])
                    target_client_id = str(cmeta["_target_client_id"])
                    client_owner_id = task.updated_by or task.created_by or cmeta.get("owner_id")
                elif dispatch_error is None and settings.ANDROID_MULTI_NODE_ENABLED:
                    try:
                        dev = await resolve_device_async(
                            db,
                            device_id=resolved_dev_id,
                            serial=str(resolved_serial) if resolved_serial else None,
                            require_claimed=True,
                        )
                        resolved_dev_id = int(dev.id)
                        resolved_serial = dev.serial
                        wid = (dev.worker_id or "").strip()
                        winfo = await get_android_worker(wid)
                        if not winfo:
                            dispatch_error = f"worker_offline: 设备所属节点 '{wid}' 当前离线"
                        else:
                            target_queue = worker_execution_queue(wid)
                            cfg_snapshot["_expected_worker_id"] = wid
                            if winfo.get("instance_generation") is not None:
                                cfg_snapshot["_expected_generation"] = int(winfo["instance_generation"])
                    except DeviceResolutionError as exc:
                        dispatch_error = f"{exc.code}: {exc.message}"
                    except AndroidWorkerRegistryError as exc:
                        dispatch_error = f"worker_registry_unavailable: {exc}"

                if resolved_serial:
                    cfg_snapshot["device_serial"] = resolved_serial

                # 创建 Run 记录
                run = MobileSpecialRun(
                    task_id=task.id,
                    task_type=task.task_type,
                    status=RunStatus.failed if dispatch_error else RunStatus.pending,
                    finished_at=now if dispatch_error else None,
                    summary_json={"error_message": dispatch_error} if dispatch_error else {},
                    device_id=resolved_dev_id,
                    device_serial=resolved_serial,
                    app_package=task.app_package,
                    trigger_type=TriggerType.schedule,
                    triggered_by=None,
                    config_snapshot=cfg_snapshot,
                )
                db.add(run)
                task.last_run_at = now
                if dispatch_error:
                    await db.commit()
                    logger.warning("Scheduled mobile special task %s rejected: %s", task.id, dispatch_error)
                    continue
                if target_client_id and resolved_dev_id is not None:
                    # 仅获取运行 ID，派单函数会一起提交调度游标、运行和桌面任务。
                    await db.flush()
                    dispatch_user = await db.get(User, client_owner_id) if client_owner_id else None
                    try:
                        if dispatch_user is None:
                            raise ClientConflictError("无法确定桌面派单用户")
                        await enqueue_client_special_dispatch(
                            db,
                            user=dispatch_user,
                            task=task,
                            run=run,
                            device_id=int(resolved_dev_id),
                        )
                        logger.info(
                            "Schedule triggered task %s -> run %s for desktop client %s",
                            task.id,
                            run.id,
                            target_client_id,
                        )
                    except ClientConflictError as exc:
                        run.status = RunStatus.failed
                        run.finished_at = datetime.now(timezone.utc)
                        run.summary_json = {"error_message": str(exc)}
                        await db.commit()
                    continue

                # Beat 在独立进程中运行。API 投递器会轮询发现已提交的意图。
                run.config_snapshot = {**cfg_snapshot, "_schedule_identity": uuid4().hex}
                await db.flush()
                record_dispatch(
                    db,
                    run=run,
                    task_name="run_mobile_special_task",
                    project_id=task.project_id,
                    extra_vars={},
                    queue=target_queue or "mobile_special",
                )
                await db.commit()
                logger.info("Staged scheduled mobile special task %s -> run %s", task.id, run.id)

    run_async(_check())


@celery_app.task(name="cleanup_stale_mobile_special_runs")
def cleanup_stale_mobile_special_runs():
    """清理从未被 Worker 领取的过期 pending run；running 由执行租约回收。"""
    from app.core.database import AsyncSessionLocal
    from app.models.mobile_special import MobileSpecialRun, RunStatus
    from sqlalchemy import update
    from datetime import datetime, timezone, timedelta

    async def _cleanup():
        async with AsyncSessionLocal() as db:
            threshold = datetime.now(timezone.utc) - timedelta(hours=2)
            stmt = (
                update(MobileSpecialRun)
                .where(
                    MobileSpecialRun.status == RunStatus.pending,
                    MobileSpecialRun.created_at < threshold,
                )
                .values(
                    status=RunStatus.stopped,
                    finished_at=datetime.now(timezone.utc),
                    summary_json={"error_message": "Run timeout, auto stopped"},
                )
            )
            await db.execute(stmt)
            await db.commit()

    run_async(_cleanup())


@celery_app.task(name="reclaim_expired_device_leases")
def reclaim_expired_device_leases_task():
    """回收执行器崩溃后遗留的设备租约。"""
    from app.core.database import AsyncSessionLocal
    from app.services.device_leases import reclaim_expired_device_leases

    async def _reclaim():
        async with AsyncSessionLocal() as db:
            count = await reclaim_expired_device_leases(db)
            await db.commit()
            logger.info("Reclaimed %d expired device lease(s)", count)

    run_async(_reclaim())
