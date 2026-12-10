"""Central service layer for the ATP-Desktop pure HTTPS client protocol."""

from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, cast

logger = logging.getLogger(__name__)

from sqlalchemy import delete, func, select, update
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
from app.models.ios import IosDevice, IosDeviceLease, IosDeviceStatus
from app.models.project import Module
from app.models.mobile_special import (
    ArtifactType,
    IncidentType,
    MetricType,
    MobileIncident,
    MobileMetricSample,
    MobileRunArtifact,
    MobileRunEvent,
    MobileSpecialRun,
    MobileSpecialTask,
    RunStatus as MobileRunStatus,
)
from app.models.user import User, UserRole
from app.schemas.desktop_client import (
    ClientDeviceHeartbeatIn,
    ClientDeviceRegisterIn,
    ClientDeviceSnapshotIn,
    ClientDispatchFallbackIn,
    ClientDispatchJobCreateIn,
    ClientDispatchProgressIn,
    ClientDispatchRecoverIn,
    ClientIosDeviceSnapshotIn,
    ClientRegisterIn,
    ClientRunCreateIn,
    ClientRunFinishIn,
    ClientRunStepItemIn,
    ClientRunStepsIn,
    ClientSpecialCreateIn,
    ClientSpecialEventIn,
    ClientSpecialFinishIn,
    ClientSpecialIncidentIn,
    ClientSpecialMetricIn,
)
from app.services.device_leases import (
    DeviceLeaseConflict,
    acquire_device_lease,
    heartbeat_device_lease,
    lease_is_active,
    release_device_lease,
)
from app.services.ios_device_leases import (
    IosDeviceLeaseConflict,
    acquire_ios_device_lease,
    heartbeat_ios_device_lease,
    release_ios_device_lease,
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
            if _device_status_from_snapshot(snap.status, False) == DeviceStatus.offline:
                continue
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


async def _has_active_ios_lease(db: AsyncSession, ios_device_id: int, now: datetime) -> bool:
    lease = (
        await db.execute(select(IosDeviceLease).where(IosDeviceLease.device_id == ios_device_id))
    ).scalar_one_or_none()
    if lease is None:
        return False
    exp = _as_utc(lease.expires_at)
    return exp is not None and exp > now


async def _sync_client_ios_device_snapshots(
    db: AsyncSession,
    *,
    node: ClientNode,
    snapshots: list[ClientIosDeviceSnapshotIn],
    now: datetime,
    mark_missing_offline: bool,
) -> list[IosDevice]:
    seen_udids: set[str] = set()
    synced: list[IosDevice] = []
    client_prefix = f"client://{node.client_id}/wda/"
    for snap in snapshots:
        seen_udids.add(snap.udid)
        row = (await db.execute(select(IosDevice).where(IosDevice.udid == snap.udid))).scalar_one_or_none()
        leased = False
        if row is not None and row.id is not None:
            leased = await _has_active_ios_lease(db, row.id, now)
            current_url = str(row.appium_server_url or "")
            if leased and not current_url.startswith(f"client://{node.client_id}/"):
                raise ClientConflictError(f"iOS 设备 {snap.udid} 正在执行其他任务且租约未过期，暂不可接管")
        if row is None:
            if str(snap.status or "").strip().lower() == "offline":
                continue
            row = IosDevice(udid=snap.udid, appium_server_url=f"{client_prefix}{snap.udid}")
            db.add(row)
        row.name = snap.name or row.name or snap.udid
        row.model = snap.model or row.model
        row.platform_version = snap.os_version or row.platform_version
        row.wda_local_port = snap.wda_local_port or row.wda_local_port or 8100
        row.appium_server_url = f"{client_prefix}{snap.udid}"
        row.status = IosDeviceStatus.busy if (leased and snap.status != "offline") else IosDeviceStatus(snap.status)
        row.last_seen_at = now
        synced.append(row)

    if mark_missing_offline:
        attached = (
            (
                await db.execute(
                    select(IosDevice).where(IosDevice.appium_server_url.like(f"client://{node.client_id}/%"))
                )
            )
            .scalars()
            .all()
        )
        for ios_dev in attached:
            if ios_dev.udid not in seen_udids and not await _has_active_ios_lease(db, ios_dev.id, now):
                ios_dev.status = IosDeviceStatus.offline
                ios_dev.last_seen_at = now

    await db.flush()
    return synced


async def _release_job_device_lease(db: AsyncSession, job: ClientDispatchJob) -> None:
    if job.device_id and job.lease_token:
        await release_device_lease(db, job.device_id, job.lease_token)
    elif job.job_type == "ios_case_run" and job.lease_token:
        ios_dev_id = (job.payload_json or {}).get("ios_device_id")
        if ios_dev_id:
            await release_ios_device_lease(db, int(ios_dev_id), job.lease_token)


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
    if payload.ios_devices:
        await _sync_client_ios_device_snapshots(
            db, node=node, snapshots=payload.ios_devices, now=now, mark_missing_offline=True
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
    if payload.ios_devices:
        await _sync_client_ios_device_snapshots(
            db, node=node, snapshots=payload.ios_devices, now=now, mark_missing_offline=False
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

    ios_devices = list(
        (await db.execute(select(IosDevice).where(IosDevice.appium_server_url.like(f"client://{client_id}/%"))))
        .scalars()
        .all()
    )
    for ios_dev in ios_devices:
        ios_lease = (
            await db.execute(select(IosDeviceLease).where(IosDeviceLease.device_id == ios_dev.id))
        ).scalar_one_or_none()
        if ios_lease is not None and (user.role == UserRole.admin or ios_lease.owner_id == user.id):
            if await release_ios_device_lease(db, ios_dev.id, ios_lease.lease_token):
                released += 1
        if ios_dev.status != IosDeviceStatus.offline:
            offlined += 1
        ios_dev.status = IosDeviceStatus.offline
        ios_dev.last_seen_at = now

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
        payload_json=job_payload,
        progress_json={},
        result_json={},
        idempotency_key=payload.idempotency_key,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    dispatch_notifier.notify(target_client_id)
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


async def _safe_publish_mobile_event(run_id: int, payload: dict[str, Any]) -> None:
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(run_id, payload, run_type="mobile")
    except Exception:
        pass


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
        await _release_job_device_lease(db, job)
        if job.target_run_id and job.job_type in {"case_run", "ios_case_run", "web_case_run"}:
            linked_run = await db.get(TestRun, job.target_run_id)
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
    job = await enqueue_client_dispatch_job(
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
    await db.commit()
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
    run = await db.get(TestRun, job.target_run_id) if job.target_run_id else None
    if job.cancel_requested or (run is not None and run.status == CaseRunStatus.cancelled):
        job.status = ClientDispatchJobStatus.cancelled.value
        job.finished_at = job.finished_at or _now()
        job.error_message = "用户取消执行"
        if run is not None and run.status in {CaseRunStatus.pending, CaseRunStatus.running}:
            run.status = CaseRunStatus.cancelled
            run.error_message = job.error_message
        await db.commit()
        return {"job_id": job.id, "run_id": job.target_run_id, "fallback_status": "cancelled", "server_queue": ""}
    if job.status not in {
        ClientDispatchJobStatus.queued.value,
        ClientDispatchJobStatus.claimed.value,
        ClientDispatchJobStatus.running.value,
    }:
        raise ClientConflictError(f"任务当前状态为 {job.status}，无法切换回服务端")

    now = _now()
    job.status = ClientDispatchJobStatus.cancelled.value
    job.finished_at = now
    job.error_message = payload.reason
    job.result_json = {
        **(job.result_json or {}),
        "fallback_to_server": True,
        "fallback_reason": payload.reason,
    }

    if run is not None:
        await db.execute(delete(StepResult).where(StepResult.run_id == run.id))
        run.status = CaseRunStatus.pending
        run.error_message = None
        run.duration_ms = None
        run.result_summary = {
            **(run.result_summary or {}),
            "execution_target": "server",
            "fallback_from_client_id": payload.client_id,
            "fallback_reason": payload.reason,
        }
    await db.commit()

    server_queue = "default"
    if run is not None:
        import app.api.v1.cases as _cases
        from app.models.case import CaseType
        from app.services.execution_routing import enqueue_case_run

        extra_vars = dict((job.payload_json or {}).get("extra_vars") or {})
        extra_vars.pop("_target_client_id", None)
        extra_vars["execution_target"] = "server"
        server_queue = enqueue_case_run(
            _cases.run_test_case,
            run.id,
            extra_vars,
            run.trace_id,
            CaseType.web,
        )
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
            pass

    return {
        "job_id": job.id,
        "run_id": run.id if run is not None else job.target_run_id,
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
    job = await enqueue_client_dispatch_job(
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
    await db.commit()
    await db.refresh(run)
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
    await _release_job_device_lease(db, job)


async def _persist_special_telemetry(
    db: AsyncSession,
    *,
    run_id: int,
    metrics: list[ClientSpecialMetricIn],
    incidents: list[ClientSpecialIncidentIn],
    events: list[ClientSpecialEventIn],
    now: datetime,
) -> None:
    """Persist buffered metrics, incidents, and timeline events for a MobileSpecialRun."""
    for metric in metrics:
        db.add(
            MobileMetricSample(
                run_id=run_id,
                sample_time=_as_utc(metric.sample_time) or now,
                metric_type=MetricType(metric.metric_type),
                metric_value=metric.metric_value,
                source=metric.source,
                extra_json=dict(metric.extra),
            )
        )
    for incident in incidents:
        db.add(
            MobileIncident(
                run_id=run_id,
                incident_type=IncidentType(incident.incident_type),
                event_time=_as_utc(incident.event_time) or now,
                title=incident.title,
                detail=incident.detail,
                process_name=incident.process_name,
                thread_name=incident.thread_name,
                artifact_path=incident.artifact_path,
            )
        )
    if events:
        max_seq_row = (
            await db.execute(
                select(func.coalesce(func.max(MobileRunEvent.sequence), 0)).where(MobileRunEvent.run_id == run_id)
            )
        ).scalar_one()
        seq = int(max_seq_row or 0)
        for ev in events:
            seq += 1
            db.add(
                MobileRunEvent(
                    run_id=run_id,
                    sequence=seq,
                    event_time=_as_utc(ev.event_time) or now,
                    event_type=ev.event_type,
                    phase=ev.phase,
                    action=ev.action,
                    level=ev.level,
                    message=ev.message,
                    parameters_json=dict(ev.parameters),
                    result_json=dict(ev.result),
                    duration_ms=ev.duration_ms,
                )
            )


async def recover_dispatch_job(
    db: AsyncSession, user: User, job_id: int, payload: ClientDispatchRecoverIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"recover:{job_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    job = await db.get(ClientDispatchJob, job_id, with_for_update=True, populate_existing=True)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    if job.target_client_id != payload.client_id:
        raise ClientPermissionError("该任务不属于当前桌面客户端")
    if job.status == ClientDispatchJobStatus.cancelled.value:
        raise ClientConflictError("已取消的任务不能通过 recover 回写结果")

    recovered_steps = 0
    is_case_job = job.job_type in {"case_run", "ios_case_run", "web_case_run"}
    if payload.steps and job.target_run_id and is_case_job:
        recovered_steps = await _upsert_step_results(db, job.target_run_id, payload.steps)

    now = _now()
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

    special_run: MobileSpecialRun | None = None
    if job.target_run_id and not is_case_job:
        special_run = await db.get(MobileSpecialRun, job.target_run_id)
        if special_run is not None:
            if payload.metrics or payload.incidents:
                await _persist_special_telemetry(
                    db,
                    run_id=special_run.id,
                    metrics=payload.metrics,
                    incidents=payload.incidents,
                    events=[],
                    now=now,
                )
            merged_summary = dict(special_run.summary_json or {})
            if existing_rounds:
                merged_summary["rounds"] = existing_rounds
            if payload.summary:
                merged_summary.update(payload.summary)
            special_run.summary_json = merged_summary
            if payload.duration_ms is not None:
                special_run.duration_ms = payload.duration_ms

    if payload.final_status:
        final_status: str = payload.final_status
        error_message = payload.error_message
        if job.job_type == "web_case_run" and job.cancel_requested:
            final_status = ClientDispatchJobStatus.cancelled.value
            error_message = "用户取消执行"
        job.status = final_status
        job.finished_at = now
        if error_message is not None:
            job.error_message = error_message
        if job.target_run_id and is_case_job:
            run = await db.get(TestRun, job.target_run_id)
            if run is not None:
                case_status = (
                    CaseRunStatus.passed
                    if final_status == "completed"
                    else (CaseRunStatus.cancelled if final_status == "cancelled" else CaseRunStatus.failed)
                )
                run.status = case_status
                run.error_message = error_message
                if payload.duration_ms is not None:
                    run.duration_ms = payload.duration_ms
                if payload.summary:
                    run.result_summary = payload.summary
        elif special_run is not None:
            sp_status = (
                MobileRunStatus.completed
                if payload.final_status == "completed"
                else (MobileRunStatus.stopped if payload.final_status == "cancelled" else MobileRunStatus.failed)
            )
            special_run.status = sp_status
            special_run.finished_at = now

        await _release_job_device_lease(db, job)

    response = {
        "job_id": job.id,
        "status": job.status,
        "recovered_steps": recovered_steps,
        "recovered_rounds": added_rounds,
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    if payload.final_status and special_run is not None:
        await _safe_publish_mobile_event(
            special_run.id,
            {
                "type": "completed",
                "run_id": special_run.id,
                "status": special_run.status.value,
                "duration_ms": special_run.duration_ms,
                "summary": dict(special_run.summary_json or {}),
                "progress": 100,
            },
        )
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
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(run.id, {"type": "run_status", "run_id": run.id, "status": "running"})
    except Exception:
        pass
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
    try:
        from app.core.redis_client import publish_run_event

        for step in payload.steps:
            await publish_run_event(
                run.id,
                {
                    "type": "step_result",
                    "run_id": run.id,
                    "step": {
                        "step_index": step.step_index,
                        "name": step.name,
                        "status": step.status,
                        "duration_ms": step.duration_ms,
                        "request_data": step.request_data,
                        "response_data": step.response_data,
                        "screenshot_url": step.screenshot_url,
                        "error_message": step.error_message,
                    },
                },
            )
    except Exception:
        pass
    return response


async def _finalize_client_run_notifications(db: AsyncSession, run: TestRun) -> None:
    """Build case HTML report when enabled and dispatch project notifications on run finish."""
    from app.models.group_run_child import GroupRunChild

    suite_child = (
        await db.execute(
            select(GroupRunChild.id)
            .where(GroupRunChild.child_kind == "case", GroupRunChild.child_id == run.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if suite_child is not None:
        return

    case = await db.get(TestCase, run.case_id)
    module = await db.get(Module, case.module_id) if case is not None else None
    if case is None or module is None:
        return

    try:
        from app.services.notifier import email_html_report_enabled, send_notifications

        report_html: str | None = None
        if await email_html_report_enabled(db, module.project_id):
            try:
                from app.api.v1.exports import _build_report_html

                steps = list(
                    (
                        await db.execute(
                            select(StepResult).where(StepResult.run_id == run.id).order_by(StepResult.step_index.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                case_type_val = getattr(case.case_type, "value", str(case.case_type))
                report_html = await _build_report_html(run, steps, case.name, case_type_val)
            except Exception as exc:
                logger.warning("Desktop client run HTML report build failed for run %s: %s", run.id, exc)

        status_val = run.status.value
        await send_notifications(
            db,
            module.project_id,
            {
                "title": f"桌面端用例「{case.name}」执行完成",
                "status": status_val,
                "total": 1,
                "passed": 1 if status_val == "passed" else 0,
                "failed": 1 if status_val == "failed" else 0,
                "error": 1 if status_val == "error" else 0,
                "duration_ms": run.duration_ms or 0,
                "trigger_type": "desktop_client",
                "entity_type": "case",
                "case_id": case.id,
                "run_id": run.id,
            },
            report_html=report_html,
        )
    except Exception as exc:
        logger.warning("Desktop client run notification failed for run %s: %s", run.id, exc)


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

    run_status = CaseRunStatus(payload.status)
    error_message = payload.error_message
    if payload.dispatch_job_id:
        job = await db.get(ClientDispatchJob, payload.dispatch_job_id, with_for_update=True)
        if (
            job is not None
            and job.job_type == "web_case_run"
            and job.target_run_id == run.id
            and (job.cancel_requested or run.status == CaseRunStatus.cancelled)
        ):
            run_status = CaseRunStatus.cancelled
            error_message = run.error_message or "用户取消执行"
    run.status = run_status
    run.duration_ms = payload.duration_ms
    run.error_message = error_message
    run.result_summary = {**(run.result_summary or {}), **payload.result_summary}

    final_job_status = {
        CaseRunStatus.passed: ClientDispatchJobStatus.completed.value,
        CaseRunStatus.cancelled: ClientDispatchJobStatus.cancelled.value,
    }.get(run_status, ClientDispatchJobStatus.failed.value)
    await _finalize_linked_job(
        db,
        dispatch_job_id=payload.dispatch_job_id,
        client_id=payload.client_id,
        lease_token=payload.lease_token,
        final_job_status=final_job_status,
        result_summary=dict(run.result_summary or {}),
        error_message=error_message,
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
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(
            run.id,
            {
                "type": "completed",
                "run_id": run.id,
                "status": run.status.value,
                "duration_ms": run.duration_ms,
            },
        )
    except Exception:
        pass
    await _finalize_client_run_notifications(db, run)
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

    await _persist_special_telemetry(
        db,
        run_id=run.id,
        metrics=payload.metrics,
        incidents=payload.incidents,
        events=payload.events,
        now=now,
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
    await _safe_publish_mobile_event(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": run.duration_ms,
            "summary": dict(run.summary_json or {}),
            "progress": 100,
        },
    )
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
            "app_package": task.app_package,
            "apk_id": task.apk_id,
            "cron_expression": task.cron_expression,
            "schedule_enabled": task.schedule_enabled,
            "last_run_at": task.last_run_at,
            "next_run_at": task.next_run_at,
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
            attached_ios = (
                (
                    await db.execute(
                        select(IosDevice).where(IosDevice.appium_server_url.like(f"client://{node.client_id}/%"))
                    )
                )
                .scalars()
                .all()
            )
            for ios_dev in attached_ios:
                if ios_dev.status != IosDeviceStatus.offline:
                    ios_dev.status = IosDeviceStatus.offline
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
        await _release_job_device_lease(db, job)
        expired_jobs += 1

    await db.commit()
    return {
        "offlined_clients": offlined_clients,
        "offlined_devices": offlined_devices,
        "expired_jobs": expired_jobs,
    }
