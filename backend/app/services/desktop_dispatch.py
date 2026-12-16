"""桌面任务派发、领取、取消、进度与服务端回退。"""

from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus as CaseRunStatus
from app.models.case import StepResult, TestCase, TestRun
from app.models.desktop_client import (
    ClientDispatchJob,
    ClientDispatchJobStatus,
    ClientNode,
    ClientNodeStatus,
)
from app.models.device import Device
from app.models.ios import IosDevice
from app.models.mobile_special import (
    MobileSpecialRun,
    MobileSpecialTask,
)
from app.models.mobile_special import (
    RunStatus as MobileRunStatus,
)
from app.models.user import User
from app.schemas.desktop_client import (
    ClientDispatchFallbackIn,
    ClientDispatchJobCreateIn,
    ClientDispatchProgressIn,
)
from app.services.desktop_common import (
    _FINAL_JOB_STATUSES,
    CASE_JOB_TYPES,
    lock_bound_case_run,
    open_job_payload,
    seal_job_payload,
    DEFAULT_CLIENT_LEASE_TTL_SECONDS,
    ClientConflictError,
    ClientNotFoundError,
    ClientPermissionError,
    _get_client_node_or_raise,
    _now,
    _release_job_device_lease,
    _rowcount,
    _safe_publish_mobile_event,
    dispatch_notifier,
    scrub_job_payload_secrets,
)
from app.services.device_leases import (
    DeviceLeaseConflict,
    acquire_device_lease,
    heartbeat_device_lease,
)
from app.services.ios_device_leases import (
    IosDeviceLeaseConflict,
    acquire_ios_device_lease,
    heartbeat_ios_device_lease,
)

logger = logging.getLogger(__name__)


async def enqueue_client_dispatch_job(
    db: AsyncSession, *, user: User, payload: ClientDispatchJobCreateIn
) -> ClientDispatchJob:
    if payload.target_run_id is not None or (payload.idempotency_key or "").startswith(
        ("case-run:", "mobile-special-run:")
    ):
        raise ClientConflictError("通用任务不能绑定已有运行或使用内部派发键")
    job = await _stage_client_job(db, user=user, payload=payload)
    await _commit_client_job(db, job)
    return job


async def _commit_client_job(db: AsyncSession, job: ClientDispatchJob) -> None:
    # 运行摘要与任务必须同时可见，客户端收到通知后即可领取。
    await db.commit()
    await db.refresh(job)
    dispatch_notifier.notify(job.target_client_id)


async def _stage_client_job(db: AsyncSession, *, user: User, payload: ClientDispatchJobCreateIn) -> ClientDispatchJob:
    if payload.idempotency_key:
        existing = (
            await db.execute(
                select(ClientDispatchJob).where(ClientDispatchJob.idempotency_key == payload.idempotency_key)
            )
        ).scalar_one_or_none()
        if existing is not None:
            if (
                existing.project_id != payload.project_id
                or existing.triggered_by != user.id
                or existing.job_type != payload.job_type
                or existing.target_run_id != payload.target_run_id
            ):
                raise ClientConflictError("幂等键已被其他任务使用")
            return existing

    target_client_id: str
    device_id_val: int | None = None
    device_serial_val: str = ""
    lease_token_val: str | None = None
    lease_expires_val: datetime | None = None
    job_payload = dict(payload.payload)

    if payload.job_type == "ios_case_run":
        ios_dev_id = job_payload.get("ios_device_id")
        ios_udid = payload.device_serial or str(job_payload.get("device_serial") or "")
        ios_dev: IosDevice | None = None
        if ios_dev_id is not None:
            ios_dev = await db.get(IosDevice, int(ios_dev_id))
        elif ios_udid:
            ios_dev = (await db.execute(select(IosDevice).where(IosDevice.udid == ios_udid))).scalar_one_or_none()
        if ios_dev is None or not str(ios_dev.appium_server_url or "").startswith("client://"):
            raise ClientConflictError("目标 iOS 设备未接入桌面客户端，无法下发任务")
        target_client_id = str(ios_dev.appium_server_url)[len("client://") :].split("/", 1)[0].strip()
        node = (
            await db.execute(select(ClientNode).where(ClientNode.client_id == target_client_id))
        ).scalar_one_or_none()
        if node is None or node.status != ClientNodeStatus.online.value:
            raise ClientConflictError("目标桌面客户端当前离线，无法派发 iOS 任务")
        try:
            ios_lease = await acquire_ios_device_lease(
                db,
                ios_dev.id,
                owner_id=user.id,
                owner_label=f"client-job:{payload.job_type}",
                ttl_seconds=DEFAULT_CLIENT_LEASE_TTL_SECONDS,
            )
        except IosDeviceLeaseConflict as exc:
            raise ClientConflictError(str(exc)) from exc
        device_serial_val = ios_dev.udid
        lease_token_val = ios_lease.lease_token
        lease_expires_val = ios_lease.expires_at
        job_payload.setdefault("ios_device_id", ios_dev.id)
        job_payload.setdefault("wda_local_port", ios_dev.wda_local_port or 8100)
    elif payload.job_type == "web_case_run":
        requested_client_id = str(payload.client_id or job_payload.get("client_id") or "").strip()
        if not requested_client_id:
            raise ClientConflictError("Web 客户端任务缺少目标 client_id")
        node = (
            await db.execute(select(ClientNode).where(ClientNode.client_id == requested_client_id))
        ).scalar_one_or_none()
        if node is None or node.status != ClientNodeStatus.online.value:
            raise ClientConflictError("目标桌面客户端当前离线，无法派发 Web 任务")
        target_client_id = node.client_id
        device_serial_val = ""
        lease_token_val = secrets.token_urlsafe(24)
        lease_expires_val = _now() + timedelta(seconds=DEFAULT_CLIENT_LEASE_TTL_SECONDS)
    else:
        device = await db.get(Device, payload.device_id) if payload.device_id is not None else None
        if device is None:
            raise ClientNotFoundError("目标设备不存在")
        if device.connection_mode != "client_owned" or not device.client_id:
            raise ClientConflictError("目标设备未接入桌面客户端，无法下发客户端任务")

        node = (
            await db.execute(select(ClientNode).where(ClientNode.client_id == device.client_id))
        ).scalar_one_or_none()
        if node is None or node.status != ClientNodeStatus.online.value:
            raise ClientConflictError("目标桌面客户端当前离线，无法派发任务")

        try:
            lease = await acquire_device_lease(
                db,
                device.id,
                owner_id=user.id,
                owner_label=f"client-job:{payload.job_type}",
                ttl_seconds=DEFAULT_CLIENT_LEASE_TTL_SECONDS,
            )
        except DeviceLeaseConflict as exc:
            raise ClientConflictError(str(exc)) from exc
        target_client_id = device.client_id
        device_id_val = device.id
        device_serial_val = device.serial
        lease_token_val = lease.lease_token
        lease_expires_val = lease.expires_at

    job = ClientDispatchJob(
        job_type=payload.job_type,
        project_id=payload.project_id,
        target_run_id=payload.target_run_id,
        target_client_id=target_client_id,
        device_id=device_id_val,
        device_serial=device_serial_val,
        triggered_by=user.id,
        status=ClientDispatchJobStatus.queued.value,
        cancel_requested=False,
        lease_token=lease_token_val,
        lease_expires_at=lease_expires_val,
        payload_json=seal_job_payload(job_payload, payload.job_type),
        progress_json={},
        result_json={},
        idempotency_key=payload.idempotency_key,
    )
    db.add(job)
    await db.flush()
    return job


async def claim_next_dispatch_job(
    db: AsyncSession,
    user: User,
    client_id: str,
    *,
    supported_job_types: list[str] | None = None,
) -> ClientDispatchJob | None:
    await _get_client_node_or_raise(db, client_id, user)

    for _ in range(5):
        stmt = select(ClientDispatchJob).where(
            ClientDispatchJob.target_client_id == client_id,
            ClientDispatchJob.status == ClientDispatchJobStatus.queued.value,
        )
        if supported_job_types:
            stmt = stmt.where(ClientDispatchJob.job_type.in_(supported_job_types))
        candidate = (await db.execute(stmt.order_by(ClientDispatchJob.id.asc()).limit(1))).scalar_one_or_none()
        if candidate is None:
            return None

        now = _now()
        new_exp = now + timedelta(seconds=DEFAULT_CLIENT_LEASE_TTL_SECONDS)
        claimed = await db.execute(
            update(ClientDispatchJob)
            .where(
                ClientDispatchJob.id == candidate.id,
                ClientDispatchJob.target_client_id == client_id,
                ClientDispatchJob.status == ClientDispatchJobStatus.queued.value,
            )
            .values(
                status=ClientDispatchJobStatus.claimed.value,
                claimed_at=now,
                attempt_count=ClientDispatchJob.attempt_count + 1,
                lease_expires_at=new_exp,
            )
            .execution_options(synchronize_session=False)
        )
        if _rowcount(claimed) != 1:
            await db.rollback()
            continue

        job = await db.get(ClientDispatchJob, candidate.id, populate_existing=True)
        if job is not None:
            if job.job_type in CASE_JOB_TYPES and job.target_run_id:
                linked_run = await lock_bound_case_run(db, job)
                if linked_run is None or linked_run.status != CaseRunStatus.pending:
                    job.status = ClientDispatchJobStatus.failed.value
                    job.finished_at = now
                    job.error_message = "运行不属于此桌面任务或不再等待领取"
                    job.payload_json = scrub_job_payload_secrets(job.payload_json)
                    await _release_job_device_lease(db, job)
                    await db.commit()
                    continue
                linked_run.status = CaseRunStatus.running
            if job.device_id and job.lease_token:
                try:
                    lease = await heartbeat_device_lease(
                        db, job.device_id, job.lease_token, ttl_seconds=DEFAULT_CLIENT_LEASE_TTL_SECONDS
                    )
                    job.lease_expires_at = lease.expires_at
                except DeviceLeaseConflict:
                    pass
        await db.commit()
        if job is not None:
            await db.refresh(job)
        return job
    return None


async def report_dispatch_progress(
    db: AsyncSession, user: User, job_id: int, payload: ClientDispatchProgressIn
) -> ClientDispatchJob:
    await _get_client_node_or_raise(db, payload.client_id, user)
    job = await db.get(ClientDispatchJob, job_id, with_for_update=True, populate_existing=True)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    if job.target_client_id != payload.client_id:
        raise ClientPermissionError("该任务不属于当前桌面客户端")
    if job.status not in {ClientDispatchJobStatus.claimed.value, ClientDispatchJobStatus.running.value}:
        raise ClientConflictError(f"任务当前状态为 {job.status}，无法上报进度")
    if job.lease_token and payload.lease_token != job.lease_token:
        raise ClientConflictError("任务租约令牌无效或已被接管")

    now = _now()
    if job.status == ClientDispatchJobStatus.claimed.value:
        job.status = ClientDispatchJobStatus.running.value
        if job.started_at is None:
            job.started_at = now
    if job.job_type in CASE_JOB_TYPES and job.target_run_id:
        linked_run = await lock_bound_case_run(db, job)
        if linked_run is None or linked_run.status not in {CaseRunStatus.pending, CaseRunStatus.running}:
            raise ClientConflictError("运行与桌面任务不匹配或已结束")
        linked_run.status = CaseRunStatus.running
    job.progress_json = {**(job.progress_json or {}), **payload.progress}

    if job.device_id and job.lease_token:
        try:
            lease = await heartbeat_device_lease(
                db, job.device_id, job.lease_token, ttl_seconds=payload.extend_lease_seconds
            )
            job.lease_expires_at = lease.expires_at
        except DeviceLeaseConflict as exc:
            raise ClientConflictError(str(exc)) from exc
    elif job.job_type == "ios_case_run" and job.lease_token:
        ios_dev_id = (job.payload_json or {}).get("ios_device_id")
        if ios_dev_id:
            try:
                ios_lease = await heartbeat_ios_device_lease(
                    db, int(ios_dev_id), job.lease_token, ttl_seconds=payload.extend_lease_seconds
                )
                job.lease_expires_at = ios_lease.expires_at
            except IosDeviceLeaseConflict as exc:
                raise ClientConflictError(str(exc)) from exc
        else:
            job.lease_expires_at = now + timedelta(seconds=payload.extend_lease_seconds)
    else:
        job.lease_expires_at = now + timedelta(seconds=payload.extend_lease_seconds)

    await db.commit()
    await db.refresh(job)
    if job.target_run_id and job.job_type in {"mobile_special", "startup", "fluency", "stability"}:
        await _safe_publish_mobile_event(
            job.target_run_id,
            {
                "type": str(payload.progress.get("type") or "sampling"),
                "run_id": job.target_run_id,
                **payload.progress,
            },
        )
    return job


def resolve_special_job_type(task_type: str, config: dict[str, Any] | None = None) -> str:
    """Map MobileSpecialTask type and config to a desktop dispatch job_type."""
    cfg = config or {}
    if task_type == "fluency":
        return "fluency"
    if task_type == "stability":
        return "stability"
    if (
        str(cfg.get("test_mode") or "").lower() == "startup"
        or cfg.get("startup_mode")
        or int(cfg.get("startup_rounds") or 0) > 0
    ):
        return "startup"
    return "mobile_special"


async def request_cancel_dispatch_job(db: AsyncSession, job_id: int) -> ClientDispatchJob:
    job = await db.get(ClientDispatchJob, job_id, with_for_update=True, populate_existing=True)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    if job.status in _FINAL_JOB_STATUSES:
        return job

    job.cancel_requested = True
    if job.status == ClientDispatchJobStatus.queued.value:
        job.status = ClientDispatchJobStatus.cancelled.value
        job.finished_at = _now()
        job.payload_json = scrub_job_payload_secrets(job.payload_json)
        await _release_job_device_lease(db, job)
        if job.target_run_id and job.job_type in {"case_run", "ios_case_run", "web_case_run"}:
            linked_run = await lock_bound_case_run(db, job)
            if linked_run is not None and linked_run.status in {CaseRunStatus.pending, CaseRunStatus.running}:
                linked_run.status = CaseRunStatus.cancelled
                linked_run.error_message = "用户在执行开始前取消"
        elif job.target_run_id:
            special_run = await db.get(MobileSpecialRun, job.target_run_id)
            if special_run is not None and special_run.status in {
                MobileRunStatus.pending,
                MobileRunStatus.running,
            }:
                special_run.status = MobileRunStatus.stopped
                special_run.finished_at = job.finished_at
                special_run.summary_json = {**(special_run.summary_json or {}), "error_message": "用户在执行开始前取消"}
    await db.commit()
    await db.refresh(job)
    dispatch_notifier.notify(job.target_client_id)
    return job


def _json_safe_dict(raw: dict[str, Any] | None) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, val in (raw or {}).items():
        if isinstance(val, (str, int, float, bool)) or val is None:
            safe[str(key)] = val
        elif isinstance(val, (list, dict)):
            safe[str(key)] = val
        else:
            safe[str(key)] = str(val)
    return safe


async def _prepare_web_client_config(db: AsyncSession, project_id: int, cfg: dict[str, Any]) -> dict[str, Any]:
    """Expand page-object references and element-asset selectors for standalone desktop playback."""
    prepared = dict(cfg)
    prepared.pop("_resolved_storage_state", None)
    raw_steps = list(prepared.get("steps") or [])
    if any(isinstance(step, dict) and step.get("action") == "page_object" for step in raw_steps):
        from app.worker.executors.web_lowcode_executor import _expand_page_object_steps

        expanded, err = await _expand_page_object_steps(db, raw_steps, project_id)
        if not err:
            raw_steps = expanded

    asset_ids: set[int] = set()
    for step in raw_steps:
        if not isinstance(step, dict):
            continue
        raw_params = step.get("params")
        step_params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
        raw_aid = step_params.get("element_asset_id")
        if raw_aid is not None:
            try:
                asset_ids.add(int(raw_aid))
            except (TypeError, ValueError):
                pass

    assets_by_id: dict[int, list[str]] = {}
    if asset_ids:
        from app.models.web_assets import WebElementAsset
        from app.worker.executors.web_lowcode_executor import _asset_selectors

        rows = (
            (
                await db.execute(
                    select(WebElementAsset).where(
                        WebElementAsset.id.in_(asset_ids),
                        WebElementAsset.project_id == project_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            selectors = _asset_selectors(row)
            if selectors:
                assets_by_id[int(row.id)] = selectors

    resolved_steps: list[dict[str, Any]] = []
    for step in raw_steps:
        if not isinstance(step, dict):
            continue
        params = dict(step.get("params") or {})
        raw_aid = params.get("element_asset_id")
        if raw_aid is not None:
            try:
                sels = assets_by_id.get(int(raw_aid))
                if sels:
                    params.setdefault("selector", sels[0])
                    params["_asset_selectors"] = sels
            except (TypeError, ValueError):
                pass
        resolved_steps.append({**step, "params": params})
    prepared["steps"] = resolved_steps

    if prepared.get("use_storage_state") and project_id:
        try:
            from app.core.minio_client import read_bytes
            from app.worker.executors.web_lowcode_executor import _decode_storage_state, _sanitize_storage_state_name

            storage_name = _sanitize_storage_state_name(prepared["use_storage_state"])
            obj_name = f"storage-states/projects/{project_id}/{storage_name}.json"
            state_bytes = await asyncio.get_running_loop().run_in_executor(None, read_bytes, obj_name)
            if state_bytes:
                prepared["_resolved_storage_state"] = _decode_storage_state(state_bytes)
        except Exception as exc:
            logger.warning("Failed to preload storage state for desktop Web case: %s", exc)
    return prepared


async def enqueue_client_case_dispatch(
    db: AsyncSession,
    *,
    user: User,
    case: TestCase,
    run: TestRun,
    project_id: int,
    device_id: int | None = None,
    device_serial: str | None = None,
    platform: str = "android",
    extra_vars: dict[str, Any] | None = None,
    commit: bool = True,
) -> ClientDispatchJob:
    """Create a queued ``ClientDispatchJob`` for Android, client iOS, or client Web cases."""
    from app.worker.dispatch import is_web_lowcode_config

    cfg = dict(getattr(case, "config", None) or {})
    norm_platform = str(platform or "android").lower()
    is_ios = norm_platform == "ios"
    is_web = norm_platform == "web"
    if is_web:
        cfg = await _prepare_web_client_config(db, project_id, cfg)

    job_type: Any = "web_case_run" if is_web else ("ios_case_run" if is_ios else "case_run")
    target_client_id = str((extra_vars or {}).get("_target_client_id") or "").strip() or None
    job_payload: dict[str, Any] = {
        "run_id": run.id,
        "case_id": case.id,
        "case_name": getattr(case, "name", f"Case #{case.id}"),
        "project_id": project_id,
        "platform": norm_platform if is_web or is_ios else "android",
        "execution_mode": "lowcode" if (is_ios or is_web_lowcode_config(cfg)) else "script",
        "config": cfg,
        "extra_vars": _json_safe_dict(extra_vars),
    }
    if target_client_id:
        job_payload["client_id"] = target_client_id
    if is_ios:
        if extra_vars and extra_vars.get("ios_device_id") is not None:
            job_payload["ios_device_id"] = int(extra_vars["ios_device_id"])
        if device_serial:
            job_payload["device_serial"] = device_serial
    job = await _stage_client_job(
        db,
        user=user,
        payload=ClientDispatchJobCreateIn(
            job_type=job_type,
            project_id=project_id,
            client_id=target_client_id if is_web else None,
            target_run_id=run.id,
            device_id=None if (is_ios or is_web) else device_id,
            device_serial=None if is_web else device_serial,
            payload=job_payload,
            idempotency_key=f"case-run:{run.id}",
        ),
    )
    summary_patch: dict[str, Any] = {
        "client_id": job.target_client_id,
        "platform": norm_platform if is_web or is_ios else "android",
        "execution_target": "client",
        "dispatch_job_id": job.id,
    }
    if not is_web:
        summary_patch["device_id"] = job.device_id
        summary_patch["device_serial"] = job.device_serial
    run.result_summary = {**(run.result_summary or {}), **summary_patch}
    if commit:
        await _commit_client_job(db, job)
        await db.refresh(run)
    return job


async def fallback_dispatch_job_to_server(
    db: AsyncSession,
    user: User,
    job_id: int,
    payload: ClientDispatchFallbackIn,
) -> dict[str, Any]:
    """Re-route a claimed client ``web_case_run`` back to the server Celery queue."""
    await _get_client_node_or_raise(db, payload.client_id, user)
    job = await db.get(ClientDispatchJob, job_id, with_for_update=True, populate_existing=True)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    if job.target_client_id != payload.client_id:
        raise ClientPermissionError("该任务不属于当前桌面客户端")
    if job.job_type != "web_case_run":
        raise ClientConflictError("仅 Web 桌面任务支持自动回退服务端执行")
    if job.lease_token and payload.lease_token != job.lease_token:
        raise ClientConflictError("任务租约令牌不匹配")
    if not job.target_run_id:
        raise ClientConflictError("桌面任务未关联测试运行")
    run = await lock_bound_case_run(db, job)
    if run is None:
        raise ClientConflictError("运行与桌面任务不匹配")
    if (job.result_json or {}).get("fallback_to_server"):
        raise ClientConflictError("该任务已回退到服务端")
    if job.status not in {
        ClientDispatchJobStatus.queued.value,
        ClientDispatchJobStatus.claimed.value,
        ClientDispatchJobStatus.running.value,
    }:
        raise ClientConflictError(f"任务当前状态为 {job.status}，无法切换回服务端")
    if job.cancel_requested or run.status == CaseRunStatus.cancelled:
        job.status = ClientDispatchJobStatus.cancelled.value
        job.finished_at = job.finished_at or _now()
        job.error_message = "用户取消执行"
        job.payload_json = scrub_job_payload_secrets(job.payload_json)
        if run.status in {CaseRunStatus.pending, CaseRunStatus.running}:
            run.status = CaseRunStatus.cancelled
            run.error_message = job.error_message
        await db.commit()
        return {"job_id": job.id, "run_id": job.target_run_id, "fallback_status": "cancelled", "server_queue": ""}

    if run.status not in {CaseRunStatus.pending, CaseRunStatus.running}:
        raise ClientConflictError("已结束的运行不能回退")
    # 已经执行过的步骤可能产生外部副作用，不能在服务端再跑一遍。
    if await db.scalar(select(StepResult.id).where(StepResult.run_id == run.id).limit(1)) is not None:
        raise ClientConflictError("桌面端已执行步骤，无法自动回退")
    raw_extra_vars = dict(open_job_payload(job).get("extra_vars") or {})
    now = _now()
    job.status = ClientDispatchJobStatus.cancelled.value
    job.finished_at = now
    job.error_message = payload.reason
    job.payload_json = scrub_job_payload_secrets(job.payload_json)
    job.result_json = {
        **(job.result_json or {}),
        "fallback_to_server": True,
        "fallback_reason": payload.reason,
    }

    from uuid import uuid4
    from app.models.case import CaseType
    from app.services.execution_dispatch import stage_execution, wake_dispatcher
    from app.services.execution_routing import execution_queue_for_case_type

    run.status = CaseRunStatus.pending
    run.identity_token = run.identity_token or uuid4().hex
    run.error_message = None
    run.duration_ms = None
    run.result_summary = {
        **(run.result_summary or {}),
        "execution_target": "server",
        "fallback_from_client_id": payload.client_id,
        "fallback_reason": payload.reason,
    }
    extra_vars = raw_extra_vars
    extra_vars.pop("_target_client_id", None)
    extra_vars["execution_target"] = "server"
    server_queue = execution_queue_for_case_type(CaseType.web)
    await stage_execution(
        db, task_name="run_test_case", run=run, project_id=job.project_id, extra_vars=extra_vars, queue=server_queue
    )
    await db.commit()
    wake_dispatcher()
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(
            run.id,
            {
                "type": "run_status",
                "run_id": run.id,
                "status": "pending",
                "execution_target": "server",
                "fallback_reason": payload.reason,
            },
        )
    except Exception:
        logger.warning("Desktop fallback event unavailable for run %s", run.id)

    return {
        "job_id": job.id,
        "run_id": run.id,
        "fallback_status": "requeued_to_server",
        "server_queue": server_queue,
    }


async def enqueue_client_special_dispatch(
    db: AsyncSession,
    *,
    user: User,
    task: MobileSpecialTask,
    run: MobileSpecialRun,
    device_id: int,
    apk_object_name: str | None = None,
) -> ClientDispatchJob:
    """Create a queued ``ClientDispatchJob`` for a mobile special run on a desktop USB device."""
    cfg = dict(run.config_snapshot or task.config_json or {})
    task_type_val = getattr(task.task_type, "value", str(task.task_type))
    job_type = resolve_special_job_type(task_type_val, cfg)
    job_payload: dict[str, Any] = {
        "run_id": run.id,
        "task_id": task.id,
        "task_name": task.name,
        "task_type": task_type_val,
        "project_id": task.project_id,
        "app_package": run.app_package or task.app_package or cfg.get("app_package"),
        "apk_id": run.apk_id or task.apk_id,
        "apk_object_name": apk_object_name,
        "config": cfg,
    }
    job = await _stage_client_job(
        db,
        user=user,
        payload=ClientDispatchJobCreateIn(
            job_type=cast(Any, job_type),
            project_id=task.project_id,
            target_run_id=run.id,
            device_id=device_id,
            payload=job_payload,
            idempotency_key=f"mobile-special-run:{run.id}",
        ),
    )
    run.summary_json = {
        **(run.summary_json or {}),
        "client_id": job.target_client_id,
        "device_id": job.device_id,
        "device_serial": job.device_serial,
        "dispatch_job_id": job.id,
    }
    await _commit_client_job(db, job)
    await db.refresh(run)
    return job
