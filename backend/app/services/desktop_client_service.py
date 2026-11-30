"""Central service layer for the ATP-Desktop pure HTTPS client protocol."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult, Result
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus as CaseRunStatus
from app.models.case import StepResult, TestCase, TestRun
from app.models.desktop_client import (
    ClientDispatchJob,
    ClientDispatchJobStatus,
    ClientIdempotencyRecord,
    ClientNode,
    ClientNodeStatus,
)
from app.models.device import Device, DeviceLease, DeviceStatus
from app.models.project import Module
from app.models.mobile_special import (
    ArtifactType,
    IncidentType,
    MetricType,
    MobileIncident,
    MobileMetricSample,
    MobileRunArtifact,
    MobileSpecialRun,
    MobileSpecialTask,
    RunStatus as MobileRunStatus,
)
from app.models.user import User, UserRole
from app.schemas.desktop_client import (
    ClientDeviceHeartbeatIn,
    ClientDeviceRegisterIn,
    ClientDeviceSnapshotIn,
    ClientDispatchJobCreateIn,
    ClientDispatchProgressIn,
    ClientDispatchRecoverIn,
    ClientRegisterIn,
    ClientRunCreateIn,
    ClientRunFinishIn,
    ClientRunStepItemIn,
    ClientRunStepsIn,
    ClientSpecialCreateIn,
    ClientSpecialFinishIn,
)
from app.services.device_leases import (
    DeviceLeaseConflict,
    acquire_device_lease,
    heartbeat_device_lease,
    lease_is_active,
    release_device_lease,
)

CLIENT_HEARTBEAT_TIMEOUT_SECONDS = 45
DEFAULT_CLIENT_LEASE_TTL_SECONDS = 90
_FINAL_JOB_STATUSES = {
    ClientDispatchJobStatus.completed.value,
    ClientDispatchJobStatus.failed.value,
    ClientDispatchJobStatus.cancelled.value,
    ClientDispatchJobStatus.expired.value,
}


class ClientPermissionError(PermissionError):
    """Raised when a user tries to operate a desktop client they do not own."""


class ClientNotFoundError(LookupError):
    """Raised when a target client, device, run, or job does not exist."""


class ClientConflictError(RuntimeError):
    """Raised when a device or dispatch job state transition conflicts."""


class ClientDispatchNotifier:
    """In-process signal hub that wakes long-polling desktop clients immediately."""

    def __init__(self) -> None:
        self._waiters: dict[str, set[asyncio.Event]] = {}

    def notify(self, client_id: str | None) -> None:
        if not client_id:
            return
        for event in list(self._waiters.get(client_id, ())):
            event.set()

    async def wait_for_signal(self, client_id: str, timeout: float = 15.0) -> bool:
        clamped = max(0.1, min(float(timeout), 25.0))
        event = asyncio.Event()
        waiters = self._waiters.setdefault(client_id, set())
        waiters.add(event)
        try:
            await asyncio.wait_for(event.wait(), timeout=clamped)
            return True
        except TimeoutError:
            return False
        finally:
            waiters.discard(event)
            if not waiters:
                self._waiters.pop(client_id, None)


dispatch_notifier = ClientDispatchNotifier()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _rowcount(result: Result[Any]) -> int:
    return int(cast(CursorResult[Any], result).rowcount or 0)


def _client_worker_id(client_id: str) -> str:
    return f"client:{client_id}"


def _assert_client_access(node: ClientNode, user: User) -> None:
    if user.role == UserRole.admin:
        return
    if node.owner_id != user.id:
        raise ClientPermissionError("无权操作其他用户的桌面客户端节点")


async def _get_client_node_or_raise(db: AsyncSession, client_id: str, user: User) -> ClientNode:
    node = (await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))).scalar_one_or_none()
    if node is None:
        raise ClientNotFoundError(f"桌面客户端 '{client_id}' 尚未注册")
    _assert_client_access(node, user)
    return node


async def verify_client_ownership(db: AsyncSession, client_id: str, user: User) -> ClientNode:
    """Public ownership assertion used by upload and event endpoints."""
    return await _get_client_node_or_raise(db, client_id, user)


async def get_idempotent_artifact_result(db: AsyncSession, run_id: int, idempotency_key: str) -> dict[str, Any] | None:
    """Return previously stored artifact metadata if already uploaded."""
    cached = await _get_idempotent_response(db, f"client_special_artifact:{run_id}", idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
    return cached


async def _get_idempotent_response(db: AsyncSession, scope: str, idempotency_key: str) -> dict[str, Any] | None:
    rec = (
        await db.execute(
            select(ClientIdempotencyRecord).where(
                ClientIdempotencyRecord.scope == scope,
                ClientIdempotencyRecord.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()
    return dict(rec.response_json) if rec is not None else None


async def _save_idempotent_response(
    db: AsyncSession, scope: str, idempotency_key: str, response_data: dict[str, Any]
) -> None:
    rec = ClientIdempotencyRecord(
        scope=scope,
        idempotency_key=idempotency_key,
        response_json=response_data,
    )
    db.add(rec)
    await db.flush()


def _device_status_from_snapshot(snap_status: str, has_active_lease: bool) -> DeviceStatus:
    if snap_status == "online":
        return DeviceStatus.busy if has_active_lease else DeviceStatus.online
    return DeviceStatus.offline


async def _has_active_lease(db: AsyncSession, device_id: int, now: datetime) -> bool:
    lease = (await db.execute(select(DeviceLease).where(DeviceLease.device_id == device_id))).scalar_one_or_none()
    return lease is not None and lease_is_active(lease, now)


def _apply_snapshot_fields(
    device: Device,
    snap: ClientDeviceSnapshotIn,
    *,
    client_id: str,
    owner_id: int,
    machine_name: str | None,
    status_value: DeviceStatus,
    now: datetime,
) -> None:
    device.worker_id = _client_worker_id(client_id)
    device.client_id = client_id
    device.owner_id = owner_id
    device.connection_mode = "client_owned"
    if machine_name:
        device.worker_hostname = machine_name
    device.status = status_value
    device.last_seen_at = now
    if snap.name is not None:
        device.name = snap.name
    elif not device.name and snap.model:
        device.name = snap.model
    if snap.model is not None:
        device.model = snap.model
    if snap.brand is not None:
        device.brand = snap.brand
    if snap.os_version is not None:
        device.os_version = snap.os_version
    if snap.sdk_version is not None:
        device.sdk_version = snap.sdk_version
    if snap.resolution is not None:
        device.resolution = snap.resolution
    if snap.ip_address is not None:
        device.ip_address = snap.ip_address
    if snap.port is not None:
        device.port = snap.port


async def _upsert_client_node_record(
    db: AsyncSession,
    *,
    client_id: str,
    owner_id: int,
    machine_name: str,
    platform: str,
    app_version: str | None,
    engine_version: str | None,
    capabilities: list[str],
    metadata_json: dict[str, Any],
    now: datetime,
) -> ClientNode:
    node = (await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))).scalar_one_or_none()
    if node is None:
        node = ClientNode(
            client_id=client_id,
            owner_id=owner_id,
            machine_name=machine_name,
            platform=platform,
            app_version=app_version,
            engine_version=engine_version,
            capabilities=list(capabilities),
            status=ClientNodeStatus.online.value,
            last_heartbeat_at=now,
            metadata_json=dict(metadata_json),
        )
        db.add(node)
        await db.flush()
        return node

    node.owner_id = owner_id
    node.machine_name = machine_name
    node.platform = platform
    if app_version is not None:
        node.app_version = app_version
    if engine_version is not None:
        node.engine_version = engine_version
    node.capabilities = list(capabilities)
    node.status = ClientNodeStatus.online.value
    node.last_heartbeat_at = now
    if metadata_json:
        node.metadata_json = {**(node.metadata_json or {}), **metadata_json}
    await db.flush()
    return node


async def _sync_client_device_snapshots(
    db: AsyncSession,
    *,
    node: ClientNode,
    user: User,
    snapshots: list[ClientDeviceSnapshotIn],
    now: datetime,
    mark_missing_offline: bool,
) -> list[Device]:
    target_worker_id = _client_worker_id(node.client_id)
    synced: list[Device] = []
    seen_serials: set[str] = set()

    for snap in snapshots:
        seen_serials.add(snap.serial)
        existing = (
            await db.execute(select(Device).where(Device.worker_id == target_worker_id, Device.serial == snap.serial))
        ).scalar_one_or_none()

        if existing is None:
            moved = (
                (
                    await db.execute(
                        select(Device)
                        .where(Device.connection_mode == "client_owned", Device.serial == snap.serial)
                        .order_by(Device.id.asc())
                    )
                )
                .scalars()
                .first()
            )
            if moved is not None:
                if await _has_active_lease(db, moved.id, now):
                    raise ClientConflictError(f"设备 {snap.serial} 正在执行其他任务且租约未过期，暂不可接管")
                existing = moved

        if existing is None:
            existing = Device(serial=snap.serial)
            db.add(existing)
            await db.flush()

        leased = await _has_active_lease(db, existing.id, now)
        status_value = _device_status_from_snapshot(snap.status, leased)
        _apply_snapshot_fields(
            existing,
            snap,
            client_id=node.client_id,
            owner_id=user.id,
            machine_name=node.machine_name,
            status_value=status_value,
            now=now,
        )
        synced.append(existing)

    if mark_missing_offline:
        attached = (await db.execute(select(Device).where(Device.client_id == node.client_id))).scalars().all()
        for dev in attached:
            if dev.serial in seen_serials:
                continue
            if not await _has_active_lease(db, dev.id, now):
                dev.status = DeviceStatus.offline
                dev.last_seen_at = now

    await db.flush()
    return synced


async def register_client_node(db: AsyncSession, user: User, payload: ClientRegisterIn) -> ClientNode:
    existing = (
        await db.execute(select(ClientNode).where(ClientNode.client_id == payload.client_id))
    ).scalar_one_or_none()
    if existing is not None:
        _assert_client_access(existing, user)
    node = await _upsert_client_node_record(
        db,
        client_id=payload.client_id,
        owner_id=user.id,
        machine_name=payload.machine_name,
        platform=payload.platform,
        app_version=payload.app_version,
        engine_version=payload.engine_version,
        capabilities=payload.capabilities,
        metadata_json=payload.metadata,
        now=_now(),
    )
    await db.commit()
    await db.refresh(node)
    return node


async def list_client_nodes(db: AsyncSession, user: User) -> list[ClientNode]:
    stmt = select(ClientNode).order_by(ClientNode.last_heartbeat_at.desc(), ClientNode.id.desc())
    if user.role != UserRole.admin:
        stmt = stmt.where(ClientNode.owner_id == user.id)
    return list((await db.execute(stmt)).scalars().all())


async def register_client_devices(
    db: AsyncSession, user: User, payload: ClientDeviceRegisterIn
) -> tuple[ClientNode, list[Device]]:
    now = _now()
    existing = (
        await db.execute(select(ClientNode).where(ClientNode.client_id == payload.client_id))
    ).scalar_one_or_none()
    if existing is not None:
        _assert_client_access(existing, user)
    node = await _upsert_client_node_record(
        db,
        client_id=payload.client_id,
        owner_id=user.id,
        machine_name=payload.machine_name,
        platform=payload.platform,
        app_version=payload.app_version,
        engine_version=payload.engine_version,
        capabilities=payload.capabilities,
        metadata_json={},
        now=now,
    )
    devices = await _sync_client_device_snapshots(
        db, node=node, user=user, snapshots=payload.devices, now=now, mark_missing_offline=True
    )
    await db.commit()
    for dev in devices:
        await db.refresh(dev)
    await db.refresh(node)
    return node, devices


async def get_client_dispatch_pending_summary(db: AsyncSession, client_id: str) -> tuple[int, list[int]]:
    queued_count = int(
        (
            await db.execute(
                select(func.count(ClientDispatchJob.id)).where(
                    ClientDispatchJob.target_client_id == client_id,
                    ClientDispatchJob.status == ClientDispatchJobStatus.queued.value,
                )
            )
        ).scalar_one()
        or 0
    )
    cancel_ids = list(
        (
            await db.execute(
                select(ClientDispatchJob.id).where(
                    ClientDispatchJob.target_client_id == client_id,
                    ClientDispatchJob.status.in_(
                        [ClientDispatchJobStatus.claimed.value, ClientDispatchJobStatus.running.value]
                    ),
                    ClientDispatchJob.cancel_requested.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    return queued_count, [int(jid) for jid in cancel_ids]


async def heartbeat_client_devices(db: AsyncSession, user: User, payload: ClientDeviceHeartbeatIn) -> dict[str, Any]:
    now = _now()
    node = await _get_client_node_or_raise(db, payload.client_id, user)
    node.status = ClientNodeStatus.online.value
    node.last_heartbeat_at = now
    if payload.capabilities is not None:
        node.capabilities = list(payload.capabilities)

    if payload.devices:
        await _sync_client_device_snapshots(
            db, node=node, user=user, snapshots=payload.devices, now=now, mark_missing_offline=False
        )

    online_count = int(
        (
            await db.execute(
                select(func.count(Device.id)).where(
                    Device.client_id == payload.client_id,
                    Device.status != DeviceStatus.offline,
                )
            )
        ).scalar_one()
        or 0
    )
    queued_count, cancel_ids = await get_client_dispatch_pending_summary(db, payload.client_id)
    await db.commit()
    return {
        "status": node.status,
        "server_time": now,
        "online_device_count": online_count,
        "queued_job_count": queued_count,
        "cancel_job_ids": cancel_ids,
    }


async def logout_client_devices(db: AsyncSession, user: User, client_id: str) -> dict[str, Any]:
    now = _now()
    node = await _get_client_node_or_raise(db, client_id, user)
    node.status = ClientNodeStatus.offline.value
    node.last_heartbeat_at = now

    devices = list((await db.execute(select(Device).where(Device.client_id == client_id))).scalars().all())
    offlined = 0
    released = 0
    for dev in devices:
        lease = (await db.execute(select(DeviceLease).where(DeviceLease.device_id == dev.id))).scalar_one_or_none()
        if lease is not None and (user.role == UserRole.admin or lease.owner_id == user.id or dev.owner_id == user.id):
            if await release_device_lease(db, dev.id, lease.lease_token):
                released += 1
        if dev.status != DeviceStatus.offline:
            offlined += 1
        dev.status = DeviceStatus.offline
        dev.last_seen_at = now

    await db.commit()
    return {
        "client_id": client_id,
        "offlined_devices": offlined,
        "released_leases": released,
    }


async def enqueue_client_dispatch_job(
    db: AsyncSession, *, user: User, payload: ClientDispatchJobCreateIn
) -> ClientDispatchJob:
    if payload.idempotency_key:
        existing = (
            await db.execute(
                select(ClientDispatchJob).where(ClientDispatchJob.idempotency_key == payload.idempotency_key)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    device = await db.get(Device, payload.device_id)
    if device is None:
        raise ClientNotFoundError("目标设备不存在")
    if device.connection_mode != "client_owned" or not device.client_id:
        raise ClientConflictError("目标设备未接入桌面客户端，无法下发客户端任务")

    node = (await db.execute(select(ClientNode).where(ClientNode.client_id == device.client_id))).scalar_one_or_none()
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

    job = ClientDispatchJob(
        job_type=payload.job_type,
        project_id=payload.project_id,
        target_run_id=payload.target_run_id,
        target_client_id=device.client_id,
        device_id=device.id,
        device_serial=device.serial,
        triggered_by=user.id,
        status=ClientDispatchJobStatus.queued.value,
        cancel_requested=False,
        lease_token=lease.lease_token,
        lease_expires_at=lease.expires_at,
        payload_json=dict(payload.payload),
        progress_json={},
        result_json={},
        idempotency_key=payload.idempotency_key,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    dispatch_notifier.notify(device.client_id)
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

        job = await db.get(ClientDispatchJob, candidate.id)
        if job is not None and job.device_id and job.lease_token:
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
    job = await db.get(ClientDispatchJob, job_id)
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
    job.progress_json = {**(job.progress_json or {}), **payload.progress}

    if job.device_id and job.lease_token:
        try:
            lease = await heartbeat_device_lease(
                db, job.device_id, job.lease_token, ttl_seconds=payload.extend_lease_seconds
            )
            job.lease_expires_at = lease.expires_at
        except DeviceLeaseConflict as exc:
            raise ClientConflictError(str(exc)) from exc
    else:
        job.lease_expires_at = now + timedelta(seconds=payload.extend_lease_seconds)

    await db.commit()
    await db.refresh(job)
    return job


async def request_cancel_dispatch_job(db: AsyncSession, job_id: int) -> ClientDispatchJob:
    job = await db.get(ClientDispatchJob, job_id)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    if job.status in _FINAL_JOB_STATUSES:
        return job

    job.cancel_requested = True
    if job.status == ClientDispatchJobStatus.queued.value:
        job.status = ClientDispatchJobStatus.cancelled.value
        job.finished_at = _now()
        if job.device_id and job.lease_token:
            await release_device_lease(db, job.device_id, job.lease_token)
    await db.commit()
    await db.refresh(job)
    dispatch_notifier.notify(job.target_client_id)
    return job


async def _upsert_step_results(db: AsyncSession, run_id: int, steps: list[ClientRunStepItemIn]) -> int:
    if not steps:
        return 0
    existing_rows = (await db.execute(select(StepResult).where(StepResult.run_id == run_id))).scalars().all()
    by_index = {row.step_index: row for row in existing_rows}
    count = 0
    for step in steps:
        row = by_index.get(step.step_index)
        if row is None:
            row = StepResult(
                run_id=run_id,
                step_index=step.step_index,
                name=step.name,
                status=CaseRunStatus(step.status),
                duration_ms=step.duration_ms,
                request_data=step.request_data,
                response_data=step.response_data,
                screenshot_url=step.screenshot_url,
                error_message=step.error_message,
            )
            db.add(row)
            by_index[step.step_index] = row
        else:
            row.name = step.name
            row.status = CaseRunStatus(step.status)
            row.duration_ms = step.duration_ms
            row.request_data = step.request_data
            row.response_data = step.response_data
            row.screenshot_url = step.screenshot_url
            row.error_message = step.error_message
        count += 1
    await db.flush()
    return count


async def _finalize_linked_job(
    db: AsyncSession,
    *,
    dispatch_job_id: int | None,
    client_id: str,
    lease_token: str | None,
    final_job_status: str,
    result_summary: dict[str, Any],
    error_message: str | None = None,
) -> None:
    if not dispatch_job_id:
        return
    job = await db.get(ClientDispatchJob, dispatch_job_id)
    if job is None:
        return
    if job.target_client_id != client_id:
        raise ClientPermissionError("无权完成其他桌面客户端的任务")
    if lease_token and job.lease_token and lease_token != job.lease_token:
        raise ClientConflictError("任务租约令牌不匹配")
    job.status = final_job_status
    job.finished_at = _now()
    job.result_json = {**(job.result_json or {}), **result_summary}
    if error_message is not None:
        job.error_message = error_message
    if job.device_id and job.lease_token:
        await release_device_lease(db, job.device_id, job.lease_token)


async def recover_dispatch_job(
    db: AsyncSession, user: User, job_id: int, payload: ClientDispatchRecoverIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"recover:{job_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    job = await db.get(ClientDispatchJob, job_id)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    if job.target_client_id != payload.client_id:
        raise ClientPermissionError("该任务不属于当前桌面客户端")
    if job.status == ClientDispatchJobStatus.cancelled.value:
        raise ClientConflictError("已取消的任务不能通过 recover 回写结果")

    recovered_steps = 0
    if payload.steps and job.target_run_id and job.job_type == "case_run":
        recovered_steps = await _upsert_step_results(db, job.target_run_id, payload.steps)

    existing_result = dict(job.result_json or {})
    existing_rounds = list(existing_result.get("rounds") or [])
    seen_round_keys = {
        r.get("round_index") if isinstance(r, dict) and "round_index" in r else None for r in existing_rounds
    }
    added_rounds = 0
    for rnd in payload.rounds:
        idx = rnd.get("round_index") if isinstance(rnd, dict) else None
        if idx is None or idx not in seen_round_keys:
            existing_rounds.append(rnd)
            if idx is not None:
                seen_round_keys.add(idx)
            added_rounds += 1

    existing_result["rounds"] = existing_rounds
    if payload.summary:
        existing_result["summary"] = payload.summary
    job.result_json = existing_result

    if payload.final_status:
        job.status = payload.final_status
        job.finished_at = _now()
        if payload.error_message is not None:
            job.error_message = payload.error_message
        if job.target_run_id and job.job_type == "case_run":
            run = await db.get(TestRun, job.target_run_id)
            if run is not None:
                case_status = (
                    CaseRunStatus.passed
                    if payload.final_status == "completed"
                    else (CaseRunStatus.cancelled if payload.final_status == "cancelled" else CaseRunStatus.failed)
                )
                run.status = case_status
                run.error_message = payload.error_message
                if payload.summary:
                    run.result_summary = payload.summary
        elif job.target_run_id:
            special_run = await db.get(MobileSpecialRun, job.target_run_id)
            if special_run is not None:
                sp_status = (
                    MobileRunStatus.completed
                    if payload.final_status == "completed"
                    else (MobileRunStatus.stopped if payload.final_status == "cancelled" else MobileRunStatus.failed)
                )
                special_run.status = sp_status
                special_run.finished_at = _now()
                if payload.summary:
                    special_run.summary_json = payload.summary

        if job.device_id and job.lease_token:
            await release_device_lease(db, job.device_id, job.lease_token)

    response = {
        "job_id": job.id,
        "status": job.status,
        "recovered_steps": recovered_steps,
        "recovered_rounds": added_rounds,
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    return response


async def create_client_run(db: AsyncSession, user: User, payload: ClientRunCreateIn) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_run_create:{payload.project_id}:{payload.case_id}"
    if payload.idempotency_key:
        cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
        if cached is not None:
            cached["deduplicated"] = True
            return cached

    case = await db.get(TestCase, payload.case_id)
    module = await db.get(Module, case.module_id) if case is not None else None
    if case is None or module is None or module.project_id != payload.project_id:
        raise ClientNotFoundError("测试用例不存在或不属于当前项目")

    run = TestRun(
        case_id=case.id,
        triggered_by=user.id,
        status=CaseRunStatus.running,
        environment=payload.environment or f"client:{payload.client_id}",
        result_summary={
            "client_id": payload.client_id,
            "device_id": payload.device_id,
            "device_serial": payload.device_serial,
        },
    )
    db.add(run)
    await db.flush()

    if payload.dispatch_job_id:
        job = await db.get(ClientDispatchJob, payload.dispatch_job_id)
        if job is not None and job.target_client_id == payload.client_id:
            job.target_run_id = run.id
            if job.status == ClientDispatchJobStatus.claimed.value:
                job.status = ClientDispatchJobStatus.running.value
                job.started_at = _now()

    response = {
        "id": run.id,
        "case_id": run.case_id,
        "status": run.status.value,
        "duration_ms": run.duration_ms,
        "error_message": run.error_message,
        "result_summary": dict(run.result_summary or {}),
        "deduplicated": False,
    }
    if payload.idempotency_key:
        await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    return response


async def upsert_client_run_steps(
    db: AsyncSession, user: User, run_id: int, payload: ClientRunStepsIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_run_steps:{run_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    run = await db.get(TestRun, run_id)
    if run is None:
        raise ClientNotFoundError("测试执行记录不存在")
    upserted = await _upsert_step_results(db, run.id, payload.steps)
    response = {"run_id": run.id, "upserted": upserted, "deduplicated": False}
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    return response


async def finish_client_run(db: AsyncSession, user: User, run_id: int, payload: ClientRunFinishIn) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_run_finish:{run_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    run = await db.get(TestRun, run_id)
    if run is None:
        raise ClientNotFoundError("测试执行记录不存在")

    run.status = CaseRunStatus(payload.status)
    run.duration_ms = payload.duration_ms
    run.error_message = payload.error_message
    run.result_summary = {**(run.result_summary or {}), **payload.result_summary}

    final_job_status = (
        ClientDispatchJobStatus.completed.value
        if payload.status == "passed"
        else (
            ClientDispatchJobStatus.cancelled.value
            if payload.status == "cancelled"
            else ClientDispatchJobStatus.failed.value
        )
    )
    await _finalize_linked_job(
        db,
        dispatch_job_id=payload.dispatch_job_id,
        client_id=payload.client_id,
        lease_token=payload.lease_token,
        final_job_status=final_job_status,
        result_summary=dict(run.result_summary or {}),
        error_message=payload.error_message,
    )

    response = {
        "id": run.id,
        "case_id": run.case_id,
        "status": run.status.value,
        "duration_ms": run.duration_ms,
        "error_message": run.error_message,
        "result_summary": dict(run.result_summary or {}),
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    return response


async def create_client_special_run(db: AsyncSession, user: User, payload: ClientSpecialCreateIn) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_special_create:{payload.task_id}"
    if payload.idempotency_key:
        cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
        if cached is not None:
            cached["deduplicated"] = True
            return cached

    task = await db.get(MobileSpecialTask, payload.task_id)
    if task is None:
        raise ClientNotFoundError("移动专项任务不存在")

    now = _now()
    run = MobileSpecialRun(
        task_id=task.id,
        task_type=task.task_type,
        status=MobileRunStatus.running,
        device_id=payload.device_id or task.device_id,
        device_serial=payload.device_serial,
        apk_id=task.apk_id,
        app_package=task.app_package,
        started_at=now,
        config_snapshot=dict(task.config_json or {}),
        triggered_by=user.id,
    )
    db.add(run)
    await db.flush()

    if payload.dispatch_job_id:
        job = await db.get(ClientDispatchJob, payload.dispatch_job_id)
        if job is not None and job.target_client_id == payload.client_id:
            job.target_run_id = run.id
            if job.status == ClientDispatchJobStatus.claimed.value:
                job.status = ClientDispatchJobStatus.running.value
                job.started_at = now

    response = {
        "id": run.id,
        "task_id": run.task_id,
        "task_type": run.task_type.value,
        "status": run.status.value,
        "device_id": run.device_id,
        "device_serial": run.device_serial,
        "duration_ms": run.duration_ms,
        "summary": dict(run.summary_json or {}),
        "deduplicated": False,
    }
    if payload.idempotency_key:
        await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    return response


async def finish_client_special_run(
    db: AsyncSession, user: User, run_id: int, payload: ClientSpecialFinishIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_special_finish:{run_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    run = await db.get(MobileSpecialRun, run_id)
    if run is None:
        raise ClientNotFoundError("专项执行记录不存在")

    now = _now()
    run.status = MobileRunStatus(payload.status)
    run.finished_at = now
    run.duration_ms = payload.duration_ms
    run.summary_json = {**(run.summary_json or {}), **payload.summary}

    for metric in payload.metrics:
        db.add(
            MobileMetricSample(
                run_id=run.id,
                sample_time=_as_utc(metric.sample_time) or now,
                metric_type=MetricType(metric.metric_type),
                metric_value=metric.metric_value,
                source=metric.source,
                extra_json=dict(metric.extra),
            )
        )
    for incident in payload.incidents:
        db.add(
            MobileIncident(
                run_id=run.id,
                incident_type=IncidentType(incident.incident_type),
                event_time=_as_utc(incident.event_time) or now,
                title=incident.title,
                detail=incident.detail,
                process_name=incident.process_name,
                thread_name=incident.thread_name,
                artifact_path=incident.artifact_path,
            )
        )

    final_job_status = (
        ClientDispatchJobStatus.completed.value
        if payload.status == "completed"
        else (
            ClientDispatchJobStatus.cancelled.value
            if payload.status == "stopped"
            else ClientDispatchJobStatus.failed.value
        )
    )
    await _finalize_linked_job(
        db,
        dispatch_job_id=payload.dispatch_job_id,
        client_id=payload.client_id,
        lease_token=payload.lease_token,
        final_job_status=final_job_status,
        result_summary=dict(run.summary_json or {}),
    )

    response = {
        "id": run.id,
        "task_id": run.task_id,
        "task_type": run.task_type.value,
        "status": run.status.value,
        "device_id": run.device_id,
        "device_serial": run.device_serial,
        "duration_ms": run.duration_ms,
        "summary": dict(run.summary_json or {}),
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    return response


async def record_client_special_artifact(
    db: AsyncSession,
    *,
    user: User,
    run_id: int,
    client_id: str,
    idempotency_key: str,
    artifact_type: ArtifactType,
    object_name: str,
    file_name: str,
    file_size: int,
    url: str,
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, client_id, user)
    scope = f"client_special_artifact:{run_id}"
    cached = await _get_idempotent_response(db, scope, idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    artifact = MobileRunArtifact(
        run_id=run_id,
        artifact_type=artifact_type,
        file_path=object_name,
        file_name=file_name,
        file_size=file_size,
    )
    db.add(artifact)
    await db.flush()

    response = {
        "artifact_id": artifact.id,
        "object_name": object_name,
        "url": url,
        "file_name": file_name,
        "file_size": file_size,
        "artifact_type": artifact.artifact_type.value,
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, idempotency_key, response)
    await db.commit()
    return response


async def list_client_scheduled_tasks(db: AsyncSession, user: User, client_id: str) -> list[dict[str, Any]]:
    await _get_client_node_or_raise(db, client_id, user)
    devices = list((await db.execute(select(Device).where(Device.client_id == client_id))).scalars().all())
    if not devices:
        return []
    device_map = {dev.id: dev for dev in devices}
    tasks = list(
        (
            await db.execute(
                select(MobileSpecialTask).where(
                    MobileSpecialTask.device_id.in_(list(device_map.keys())),
                    MobileSpecialTask.schedule_enabled.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "task_id": task.id,
            "name": task.name,
            "project_id": task.project_id,
            "task_type": task.task_type.value,
            "device_id": task.device_id,
            "device_serial": device_map[task.device_id].serial if task.device_id in device_map else None,
            "cron_expression": task.cron_expression,
            "schedule_enabled": task.schedule_enabled,
            "config": dict(task.config_json or {}),
        }
        for task in tasks
    ]


async def reconcile_desktop_clients_and_jobs(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    heartbeat_timeout_seconds: int = CLIENT_HEARTBEAT_TIMEOUT_SECONDS,
) -> dict[str, int]:
    """Converge stale client nodes/devices to offline and expire overdue dispatch leases."""
    current = _as_utc(now) or _now()
    cutoff = current - timedelta(seconds=max(5, int(heartbeat_timeout_seconds)))

    online_nodes = (
        (await db.execute(select(ClientNode).where(ClientNode.status == ClientNodeStatus.online.value))).scalars().all()
    )
    offlined_clients = 0
    offlined_devices = 0
    for node in online_nodes:
        last_hb = _as_utc(node.last_heartbeat_at)
        if last_hb is None or last_hb < cutoff:
            node.status = ClientNodeStatus.offline.value
            offlined_clients += 1
            attached = (await db.execute(select(Device).where(Device.client_id == node.client_id))).scalars().all()
            for dev in attached:
                if dev.status != DeviceStatus.offline:
                    dev.status = DeviceStatus.offline
                    offlined_devices += 1

    active_jobs = (
        (
            await db.execute(
                select(ClientDispatchJob).where(
                    ClientDispatchJob.status.in_(
                        [
                            ClientDispatchJobStatus.queued.value,
                            ClientDispatchJobStatus.claimed.value,
                            ClientDispatchJobStatus.running.value,
                        ]
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    expired_jobs = 0
    for job in active_jobs:
        expires_at = _as_utc(job.lease_expires_at)
        if expires_at is None or expires_at > current:
            continue
        job.status = ClientDispatchJobStatus.expired.value
        job.finished_at = current
        if not job.error_message:
            job.error_message = "Client lease expired"
        if job.device_id and job.lease_token:
            await release_device_lease(db, job.device_id, job.lease_token)
        expired_jobs += 1

    await db.commit()
    return {
        "offlined_clients": offlined_clients,
        "offlined_devices": offlined_devices,
        "expired_jobs": expired_jobs,
    }
