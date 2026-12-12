"""桌面节点注册、设备同步、心跳和过期租约清理。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus as CaseRunStatus
from app.models.desktop_client import (
    ClientDispatchJob,
    ClientDispatchJobStatus,
    ClientNode,
    ClientNodeStatus,
)
from app.models.device import Device, DeviceLease, DeviceStatus
from app.models.ios import IosDevice, IosDeviceLease, IosDeviceStatus
from app.models.user import User, UserRole
from app.schemas.desktop_client import (
    ClientDeviceHeartbeatIn,
    ClientDeviceRegisterIn,
    ClientDeviceSnapshotIn,
    ClientIosDeviceSnapshotIn,
    ClientRegisterIn,
)
from app.services.desktop_common import (
    CLIENT_HEARTBEAT_TIMEOUT_SECONDS,
    ClientConflictError,
    _as_utc,
    _assert_client_access,
    _client_worker_id,
    _get_client_node_or_raise,
    _now,
    _release_job_device_lease,
    lock_bound_case_run,
    scrub_job_payload_secrets,
)
from app.services.device_leases import (
    lease_is_active,
    release_device_lease,
)
from app.services.ios_device_leases import (
    release_ios_device_lease,
)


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
                select(ClientDispatchJob)
                .where(
                    ClientDispatchJob.lease_expires_at <= current,
                    ClientDispatchJob.status.in_(
                        [
                            ClientDispatchJobStatus.queued.value,
                            ClientDispatchJobStatus.claimed.value,
                            ClientDispatchJobStatus.running.value,
                        ]
                    ),
                )
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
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
        job.payload_json = scrub_job_payload_secrets(job.payload_json)
        if not job.error_message:
            job.error_message = "Client lease expired"
        await _release_job_device_lease(db, job)
        run = await lock_bound_case_run(db, job)
        if run is not None and run.status in {CaseRunStatus.pending, CaseRunStatus.running}:
            run.status = CaseRunStatus.cancelled if job.cancel_requested else CaseRunStatus.error
            run.error_message = "用户取消执行" if job.cancel_requested else job.error_message
        expired_jobs += 1

    await db.commit()
    return {
        "offlined_clients": offlined_clients,
        "offlined_devices": offlined_devices,
        "expired_jobs": expired_jobs,
    }
