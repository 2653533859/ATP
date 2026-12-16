"""Standalone Phase 4 API & end-to-end tests for special routing, chunked upload, recover, and client-tasks."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.bootstrap import load_all_models
from app.api.deps import get_current_user, require_engineer
from app.api.v1.desktop_clients import router as desktop_clients_router
from app.api.v1.mobile_special import router as mobile_special_router
from app.core.database import get_db
from app.core.security import hash_password
from app.models.base import Base
from app.models.desktop_client import ClientDispatchJob, ClientDispatchJobStatus, ClientNode, ClientNodeStatus
from app.models.device import Device, DeviceStatus
from app.models.mobile_special import (
    DeviceScopeType,
    MobileIncident,
    MobileMetricSample,
    MobileRunArtifact,
    MobileRunEvent,
    MobileSpecialRun,
    MobileSpecialTask,
    RunStatus,
    SourceType,
    TaskType,
    TriggerType,
)
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject
from atp_device_engine import AdbDriver, DeviceInfo, LocalWalHttpSink
from desktop.gateway.config import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.scheduler import DesktopTaskScheduler
from desktop.gateway.sync import DesktopDeviceSyncService


@pytest_asyncio.fixture()
async def phase4_env(monkeypatch):
    load_all_models()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with sessions() as db:
        owner = User(
            username="p4_owner",
            email="p4_owner@example.com",
            hashed_password=hash_password("Pass123!"),
            role=UserRole.engineer,
            is_active=True,
        )
        db.add(owner)
        await db.flush()

        project = Project(name="P4 Special Project", description="phase4", owner_id=owner.id)
        db.add(project)
        await db.flush()
        db.add(UserProject(project_id=project.id, user_id=owner.id, role=ProjectRole.editor))

        node = ClientNode(
            client_id="desktop-p4-1",
            owner_id=owner.id,
            machine_name="P4-MAC",
            platform="darwin",
            status=ClientNodeStatus.online.value,
            last_heartbeat_at=datetime.now(timezone.utc),
        )
        db.add(node)

        dev = Device(
            serial="USB-P4-001",
            client_id="desktop-p4-1",
            owner_id=owner.id,
            connection_mode="client_owned",
            status=DeviceStatus.online,
        )
        db.add(dev)
        await db.flush()

        startup_task = MobileSpecialTask(
            name="冷启动基准",
            project_id=project.id,
            task_type=TaskType.performance,
            source_type=SourceType.apk_only,
            device_scope_type=DeviceScopeType.single_device,
            device_id=dev.id,
            app_package="com.demo.app",
            schedule_enabled=True,
            cron_expression="0 */2 * * *",
            config_json={
                "test_mode": "startup",
                "startup_mode": "cold",
                "startup_rounds": 2,
                "wait_after_launch_sec": 0.01,
            },
            created_by=owner.id,
        )
        stab_task = MobileSpecialTask(
            name="Monkey 探索",
            project_id=project.id,
            task_type=TaskType.stability,
            source_type=SourceType.monkey,
            device_scope_type=DeviceScopeType.single_device,
            device_id=dev.id,
            app_package="com.demo.app",
            config_json={"duration_seconds": 10, "monkey_seed": 777},
            created_by=owner.id,
        )
        db.add_all([startup_task, stab_task])
        await db.commit()
        for obj in (owner, project, node, dev, startup_task, stab_task):
            await db.refresh(obj)

    uploaded_objects: dict[str, bytes] = {}
    from app.core import minio_client
    from app.api.v1 import mobile_special as ms_api

    monkeypatch.setattr(minio_client, "ensure_bucket", lambda: None)
    monkeypatch.setattr(
        minio_client,
        "upload_bytes",
        lambda obj_name, data, _ct="application/octet-stream": uploaded_objects.__setitem__(obj_name, bytes(data)),
    )
    monkeypatch.setattr(
        minio_client,
        "upload_file",
        lambda obj_name, path, _ct="application/octet-stream": uploaded_objects.__setitem__(
            obj_name, Path(path).read_bytes()
        ),
    )
    monkeypatch.setattr(minio_client, "presigned_url", lambda obj_name, **_kw: f"/api/v1/storage/media/{obj_name}")
    monkeypatch.setattr(ms_api, "request_cancel", lambda _rid: None)

    app = FastAPI()
    app.include_router(desktop_clients_router, prefix="/api/v1")
    app.include_router(mobile_special_router, prefix="/api/v1")

    async def _override_get_db():
        async with sessions() as session:
            yield session

    from tests.api.conftest import override_api_dependencies

    override_api_dependencies(app, db_override=_override_get_db, user_override=lambda: owner)
    # 保留直接覆盖，兼容路由在本文件 import 前已绑定的对象。
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: owner
    app.dependency_overrides[require_engineer] = lambda: owner

    yield {
        "app": app,
        "sessions": sessions,
        "owner": owner,
        "project": project,
        "device": dev,
        "startup_task": startup_task,
        "stab_task": stab_task,
        "uploaded_objects": uploaded_objects,
    }
    await engine.dispose()


@pytest.mark.asyncio
async def test_mobile_special_trigger_replay_stop_and_offline_guard(phase4_env):
    app = phase4_env["app"]
    sessions = phase4_env["sessions"]
    dev = phase4_env["device"]
    startup_task = phase4_env["startup_task"]
    stab_task = phase4_env["stab_task"]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        run_res = await client.post(
            f"/api/v1/mobile-special/tasks/{startup_task.id}/run",
            json={"device_id": dev.id},
        )
        assert run_res.status_code == 201
        run_body = run_res.json()
        run_id = run_body["id"]

        async with sessions() as db:
            job = (
                await db.execute(select(ClientDispatchJob).where(ClientDispatchJob.target_run_id == run_id))
            ).scalar_one()
            assert job.job_type == "startup"
            assert job.target_client_id == "desktop-p4-1"
            assert job.status == ClientDispatchJobStatus.queued.value

        stop_res = await client.post(f"/api/v1/mobile-special/runs/{run_id}/stop")
        assert stop_res.status_code == 200
        assert stop_res.json()["status"] == RunStatus.stopped.value

        async with sessions() as db:
            stopped_job = (
                await db.execute(select(ClientDispatchJob).where(ClientDispatchJob.target_run_id == run_id))
            ).scalar_one()
            assert stopped_job.cancel_requested is True
            assert stopped_job.status == ClientDispatchJobStatus.cancelled.value

        # Replay stability run after stopping the active run (releases device lease)
        stab_res = await client.post(f"/api/v1/mobile-special/tasks/{stab_task.id}/run", json={})
        assert stab_res.status_code == 201
        stab_run_id = stab_res.json()["id"]
        assert (await client.post(f"/api/v1/mobile-special/runs/{stab_run_id}/stop")).status_code == 200
        replay_res = await client.post(f"/api/v1/mobile-special/runs/{stab_run_id}/replay")
        assert replay_res.status_code == 201
        replay_run_id = replay_res.json()["id"]
        assert (await client.post(f"/api/v1/mobile-special/runs/{replay_run_id}/stop")).status_code == 200

        # Offline ClientNode must reject cleanly with 503 worker_offline
        async with sessions() as db:
            node = (await db.execute(select(ClientNode).where(ClientNode.client_id == "desktop-p4-1"))).scalar_one()
            node.status = ClientNodeStatus.offline.value
            await db.commit()

        off_res = await client.post(
            f"/api/v1/mobile-special/tasks/{startup_task.id}/run",
            json={"device_id": dev.id},
        )
        assert off_res.status_code == 503
        assert "worker_offline" in off_res.json()["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize("report_hour", [10, 11], ids=["online", "reconnected"])
async def test_cron_refuses_a_minute_already_dispatched_by_previous_server(phase4_env, monkeypatch, report_hour):
    from app.services import desktop_runs

    task = phase4_env["startup_task"]
    device = phase4_env["device"]
    now = datetime(2026, 12, 14, 10, 0, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(desktop_runs, "_now", lambda: now.replace(hour=report_hour))
    async with phase4_env["sessions"]() as db:
        db.add(
            MobileSpecialRun(
                task_id=task.id, task_type=task.task_type, created_at=now, trigger_type=TriggerType.schedule
            )
        )
        await db.commit()
    payload = {
        "task_id": task.id,
        "client_id": device.client_id,
        "device_id": device.id,
        "device_serial": device.serial,
        "idempotency_key": f"cron-special:{task.id}:2026-12-14T10:00",
    }
    async with AsyncClient(transport=ASGITransport(app=phase4_env["app"]), base_url="http://test") as client:
        response = await client.post("/api/v1/client-special", json=payload)
        assert response.status_code == 409
        assert "已由服务端调度" in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("server_first", [True, False])
async def test_cron_claim_survives_delayed_scan_and_device_migration(phase4_env, server_first):
    from app.services.desktop_runs import claim_server_schedule

    task = phase4_env["startup_task"]
    device = phase4_env["device"]
    task.next_run_at = datetime(2025, 1, 1, 10, 0, tzinfo=timezone.utc)
    payload = {
        "task_id": task.id,
        "client_id": device.client_id,
        "device_id": device.id,
        "device_serial": device.serial,
        "idempotency_key": f"cron-special:{task.id}:2025-01-01T10:00",
        "claim_id": "a" * 32,
    }
    async with phase4_env["sessions"]() as db:
        # A failed scanner transaction must leave the minute available to either owner.
        assert await claim_server_schedule(db, task)
        await db.rollback()
        if server_first:
            assert await claim_server_schedule(db, task)
            db.add(MobileSpecialRun(task_id=task.id, task_type=task.task_type, trigger_type=TriggerType.schedule))
            await db.commit()

    async with AsyncClient(transport=ASGITransport(app=phase4_env["app"]), base_url="http://test") as client:
        response = await client.post("/api/v1/client-special", json=payload)
        assert response.status_code == (409 if server_first else 200)
    async with phase4_env["sessions"]() as db:
        assert not await claim_server_schedule(db, task)
        run = (await db.scalars(select(MobileSpecialRun))).one()
        assert (run.triggered_by is None) == server_first


@pytest.mark.asyncio
@pytest.mark.parametrize("minute", ["2026-12-14T10:01", "2026-12-14T10:0"])
async def test_cron_rejects_future_or_noncanonical_minutes(phase4_env, monkeypatch, minute):
    from app.services import desktop_runs

    now = datetime(2026, 12, 14, 10, 0, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(desktop_runs, "_now", lambda: now)
    task = phase4_env["startup_task"]
    device = phase4_env["device"]
    payload = {
        "task_id": task.id,
        "client_id": device.client_id,
        "device_id": device.id,
        "device_serial": device.serial,
        "idempotency_key": f"cron-special:{task.id}:{minute}",
    }
    async with AsyncClient(transport=ASGITransport(app=phase4_env["app"]), base_url="http://test") as client:
        response = await client.post("/api/v1/client-special", json=payload)
        assert response.status_code == 409
        assert "专项调度时间" in response.text


@pytest.mark.asyncio
async def test_cron_upload_deduplicates_and_respects_device_migration(phase4_env, monkeypatch):
    from app.services import desktop_runs

    now = datetime(2026, 12, 14, 10, 0, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(desktop_runs, "_now", lambda: now)
    task = phase4_env["startup_task"]
    dev = phase4_env["device"]
    client_id = "desktop-p4-1"
    payload = {
        "task_id": task.id,
        "client_id": client_id,
        "device_id": dev.id,
        "device_serial": dev.serial,
        "idempotency_key": f"cron-special:{task.id}:2025-01-01T10:00",
    }
    async with AsyncClient(transport=ASGITransport(app=phase4_env["app"]), base_url="http://test") as client:
        first = await client.post("/api/v1/client-special", json=payload)
        second = await client.post("/api/v1/client-special", json=payload)
        assert first.json()["id"] == second.json()["id"]
        assert second.json()["deduplicated"] is True
        async with phase4_env["sessions"]() as db:
            run = (await db.execute(select(MobileSpecialRun))).scalar_one()
            assert run.trigger_type == TriggerType.schedule
            assert run.started_at.replace(tzinfo=timezone.utc) == datetime(2025, 1, 1, 10, tzinfo=timezone.utc)
            device = await db.get(Device, dev.id)
            device.connection_mode = "worker_owned"
            await db.commit()
        tasks = await client.get("/api/v1/client-tasks", params={"client_id": client_id})
        assert tasks.json() == []
        payload["idempotency_key"] = f"cron-special:{task.id}:{now:%Y-%m-%dT%H:%M}"
        assert (await client.post("/api/v1/client-special", json=payload)).status_code == 409


@pytest.mark.asyncio
async def test_chunked_artifact_resume_recover_and_client_tasks_list(phase4_env):
    app = phase4_env["app"]
    sessions = phase4_env["sessions"]
    dev = phase4_env["device"]
    startup_task = phase4_env["startup_task"]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tasks_res = await client.get("/api/v1/client-tasks", params={"client_id": "desktop-p4-1"})
        assert tasks_res.status_code == 200
        tasks = tasks_res.json()
        assert len(tasks) == 1
        assert tasks[0]["task_id"] == startup_task.id
        assert tasks[0]["app_package"] == "com.demo.app"
        assert tasks[0]["device_serial"] == "USB-P4-001"

        run_res = await client.post(
            f"/api/v1/mobile-special/tasks/{startup_task.id}/run",
            json={"device_id": dev.id},
        )
        assert run_res.status_code == 201
        run_id = run_res.json()["id"]

        claim_res = await client.post("/api/v1/client-dispatch/claim", json={"client_id": "desktop-p4-1"})
        assert claim_res.status_code == 200
        job_id = claim_res.json()["id"]

        # Upload chunks 0 and 2 of 3, skip chunk 1 to test resume
        full_blob = b"AAAA" + b"BBBB" + b"CCCC"
        digest = hashlib.sha256(full_blob).hexdigest()
        upload_id = "trace_upload_1"

        for idx, data_bytes in ((0, b"AAAA"), (2, b"CCCC")):
            up = await client.post(
                f"/api/v1/client-special/{run_id}/artifacts/chunk",
                data={
                    "client_id": "desktop-p4-1",
                    "upload_id": upload_id,
                    "chunk_index": str(idx),
                    "total_chunks": "3",
                },
                files={"file": ("part.bin", data_bytes, "application/octet-stream")},
            )
            assert up.status_code == 200

        status_res = await client.get(
            f"/api/v1/client-special/{run_id}/artifacts/chunk/{upload_id}",
            params={"client_id": "desktop-p4-1"},
        )
        assert status_res.status_code == 200
        assert status_res.json()["uploaded_chunks"] == [0, 2]

        incomplete = await client.post(
            f"/api/v1/client-special/{run_id}/artifacts/complete",
            json={
                "client_id": "desktop-p4-1",
                "upload_id": upload_id,
                "artifact_type": "trace",
                "file_name": "resumed.perfetto-trace",
                "total_chunks": 3,
                "idempotency_key": "chunk-art-1",
                "expected_sha256": digest,
            },
        )
        assert incomplete.status_code == 400

        up1 = await client.post(
            f"/api/v1/client-special/{run_id}/artifacts/chunk",
            data={
                "client_id": "desktop-p4-1",
                "upload_id": upload_id,
                "chunk_index": "1",
                "total_chunks": "3",
            },
            files={"file": ("part.bin", b"BBBB", "application/octet-stream")},
        )
        assert up1.status_code == 200

        completed = await client.post(
            f"/api/v1/client-special/{run_id}/artifacts/complete",
            json={
                "client_id": "desktop-p4-1",
                "upload_id": upload_id,
                "artifact_type": "trace",
                "file_name": "resumed.perfetto-trace",
                "total_chunks": 3,
                "idempotency_key": "chunk-art-1",
                "expected_sha256": digest,
            },
        )
        assert completed.status_code == 200
        art_out = completed.json()
        assert art_out["file_size"] == len(full_blob)
        assert phase4_env["uploaded_objects"][art_out["object_name"]] == full_blob

        # Recover restores rounds, metrics, incidents & finalizes special run cleanly
        rec_res = await client.post(
            f"/api/v1/client-dispatch/{job_id}/recover",
            json={
                "client_id": "desktop-p4-1",
                "idempotency_key": "p4-rec-1",
                "final_status": "completed",
                "duration_ms": 980,
                "rounds": [{"round_index": 1, "total_time_ms": 410}],
                "metrics": [{"metric_type": "frame_time_ms", "metric_value": 410.0}],
                "incidents": [{"incident_type": "anr", "title": "ANR test", "detail": "timeout"}],
                "summary": {"avg_startup_ms": 410.0},
            },
        )
        assert rec_res.status_code == 200
        assert rec_res.json()["recovered_rounds"] == 1

        async with sessions() as db:
            run_row = await db.get(MobileSpecialRun, run_id)
            assert run_row is not None and run_row.status == RunStatus.completed
            assert run_row.duration_ms == 980
            assert run_row.summary_json["avg_startup_ms"] == 410.0
            metrics = (
                (await db.execute(select(MobileMetricSample).where(MobileMetricSample.run_id == run_id)))
                .scalars()
                .all()
            )
            incidents = (
                (await db.execute(select(MobileIncident).where(MobileIncident.run_id == run_id))).scalars().all()
            )
            assert len(metrics) == 1 and len(incidents) == 1


class _SyncStartupDriver(AdbDriver):
    def __init__(self) -> None:
        super().__init__(adb_binary="adb")
        self._round = 0

    def scan_devices(self):
        return [DeviceInfo(serial="USB-P4-001", status="device")]

    def run(self, *args: str, timeout: int = 10) -> str | None:
        if "get-state" in " ".join(args):
            return "device"
        if "resolve-activity" in " ".join(args):
            return "com.demo.app/.MainActivity"
        return ""

    def run_status(self, *args: str, timeout: int = 15) -> tuple[bool, str]:
        if "am start -W" in " ".join(args):
            self._round += 1
            return True, f"LaunchState: COLD\nTotalTime: {350 + self._round * 20}\nWaitTime: 380\nThisTime: 350\n"
        return True, "ok"


def _desktop_worker(app, tmp_path: Path, driver: _SyncStartupDriver) -> DesktopDispatchWorker:
    loop = asyncio.get_running_loop()

    # Bridge DesktopDispatchWorker sync httpx calls onto the active FastAPI event loop
    class _ASGISyncBridge(httpx.BaseTransport):
        def __init__(self, asgi_app: Any, target_loop: asyncio.AbstractEventLoop) -> None:
            self._asgi = asgi_app
            self._loop = target_loop

        def handle_request(self, request: httpx.Request) -> httpx.Response:
            async def _send() -> httpx.Response:
                async with AsyncClient(transport=ASGITransport(app=self._asgi), base_url="http://test") as ac:
                    resp = await ac.request(
                        method=request.method,
                        url=str(request.url),
                        headers=dict(request.headers),
                        content=request.read(),
                    )
                    return httpx.Response(
                        status_code=resp.status_code,
                        headers=list(resp.headers.multi_items()),
                        content=resp.content,
                    )

            return asyncio.run_coroutine_threadsafe(_send(), self._loop).result(timeout=20.0)

    gw_cfg = GatewayConfig(
        client_id="desktop-p4-1",
        machine_name="P4-MAC",
        platform="darwin",
        server_url="http://test",
        outbox_db_path=str(tmp_path / "gw_p4.db"),
    )
    sync_svc = DesktopDeviceSyncService(gw_cfg, driver=driver, remote_transport=ASGITransport(app=app))
    sync_svc._auth_header = "Bearer test-token"
    worker = DesktopDispatchWorker(sync_svc)
    worker._build_sync_httpx_client = lambda timeout=20.0: httpx.Client(  # type: ignore[method-assign]
        base_url="http://test",
        timeout=timeout,
        transport=_ASGISyncBridge(app, loop),
    )

    return worker


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["offline", "response_lost", "online", "other_claim", "stopped"])
async def test_restart_recovers_only_interrupted_cron_claims(phase4_env, tmp_path, interruption):
    task = phase4_env["startup_task"]
    device = phase4_env["device"]
    driver = _SyncStartupDriver()
    worker = _desktop_worker(phase4_env["app"], tmp_path, driver)
    outbox = worker.sync_service.outbox
    key = f"cron-special:{task.id}:2025-01-01T10:00"
    proto = worker._build_protocol_client()
    try:
        local_id = outbox.next_local_run_id()
        online = interruption in {"online", "stopped"}
        await worker.sync_service.sync_once()
        assert worker.sync_service.outbox_scope
        sink = LocalWalHttpSink(
            outbox, proto if online else None, sink_mode="special", scope=worker.sync_service.outbox_scope
        )
        run_id = await asyncio.to_thread(
            sink.create_special_run,
            local_id,
            task.id,
            device_id=device.id,
            device_serial=device.serial,
            idempotency_key=key,
        )
        if interruption in {"response_lost", "other_claim"}:
            claim_id = outbox.list_due()[0]["payload"]["claim_id"]
            await asyncio.to_thread(
                proto.create_client_special_run,
                task_id=task.id,
                device_id=device.id,
                device_serial=device.serial,
                idempotency_key=key,
                claim_id=claim_id if interruption == "response_lost" else "0" * 32,
            )
        if interruption == "stopped":
            async with phase4_env["sessions"]() as db:
                run = await db.get(MobileSpecialRun, run_id)
                run.status = RunStatus.stopped
                await db.commit()
    finally:
        outbox.close()

    worker = _desktop_worker(phase4_env["app"], tmp_path, driver)
    outbox = worker.sync_service.outbox
    try:
        assert outbox.recover_interrupted_schedules() == 1
        assert outbox.recover_interrupted_schedules() == 0
        await worker.sync_service.sync_once()
        await asyncio.to_thread(worker.flush_outbox_due)
        assert outbox.pending_count() == 0
        assert outbox.recover_interrupted_schedules() == 0
        assert await asyncio.to_thread(worker.flush_outbox_due) == 0
        assert driver._round == 0
        async with phase4_env["sessions"]() as db:
            run = (await db.scalars(select(MobileSpecialRun))).one()
            if interruption == "other_claim":
                assert run.status == RunStatus.running
                assert outbox.resolve_run_id(local_id) == local_id
            elif interruption == "stopped":
                assert run.status == RunStatus.stopped
            else:
                assert run.status == RunStatus.failed
                assert run.id == outbox.resolve_run_id(local_id)
                assert "网关" in run.summary_json["error_message"]
    finally:
        outbox.close()


@pytest.mark.asyncio
async def test_offline_cron_reconnect_after_restart_replays_results_without_repeating_device_work(phase4_env, tmp_path):
    app = phase4_env["app"]
    device = phase4_env["device"]
    driver = _SyncStartupDriver()
    minute = datetime(2025, 1, 1, 10, 0, tzinfo=timezone.utc)
    worker = _desktop_worker(app, tmp_path, driver)
    service = worker.sync_service
    try:
        await service.sync_once()
        assert service.local_serials == {device.serial}
        scheduler = DesktopTaskScheduler(worker)
        tasks = await scheduler.sync_tasks()
        assert [task["task_id"] for task in tasks] == [phase4_env["startup_task"].id]
        service.config.server_url = ""
        [result] = await scheduler.tick(now=minute)
        assert result["run_id"] < 0 and result["status"] == "completed"
        assert driver._round == 2
        assert service.outbox.pending_count() > 0
    finally:
        service.outbox.close()

    worker = _desktop_worker(app, tmp_path, driver)
    service = worker.sync_service
    try:
        assert service.outbox.recover_interrupted_schedules() == 0
        await service.sync_once()
        assert service.local_serials == {device.serial}
        scheduler = DesktopTaskScheduler(worker)
        assert scheduler.cached_tasks == tasks
        assert await scheduler.tick(now=minute) == []
        assert await asyncio.to_thread(worker.flush_outbox_due) > 0
        assert service.outbox.pending_count() == 0
        assert await asyncio.to_thread(worker.flush_outbox_due) == 0
        assert driver._round == 2
        async with phase4_env["sessions"]() as db:
            run = (await db.scalars(select(MobileSpecialRun))).one()
            assert run.id == service.outbox.resolve_run_id(result["run_id"])
            assert run.trigger_type == TriggerType.schedule
            assert run.status == RunStatus.completed
            assert run.summary_json["completed_rounds"] == 2
            assert len((await db.scalars(select(MobileRunEvent))).all()) == 2
            assert (await db.scalars(select(MobileRunArtifact))).one().run_id == run.id
    finally:
        service.outbox.close()


@pytest.mark.asyncio
async def test_desktop_dispatch_worker_claims_startup_job_and_finishes_end_to_end(phase4_env, tmp_path: Path):
    app = phase4_env["app"]
    sessions = phase4_env["sessions"]
    dev = phase4_env["device"]
    startup_task = phase4_env["startup_task"]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        run_res = await client.post(
            f"/api/v1/mobile-special/tasks/{startup_task.id}/run",
            json={"device_id": dev.id},
        )
        assert run_res.status_code == 201
        run_id = run_res.json()["id"]

    worker = _desktop_worker(app, tmp_path, _SyncStartupDriver())
    sync_svc = worker.sync_service
    proto = worker._build_protocol_client()
    job = await asyncio.to_thread(proto.claim_job, ["startup", "mobile_special"])
    assert job is not None
    exec_res = await asyncio.to_thread(worker._execute_claimed_job_sync, job)
    assert exec_res["claimed"] is True
    assert exec_res["status"] == "completed"

    async with sessions() as db:
        run_row = await db.get(MobileSpecialRun, run_id)
        assert run_row is not None
        assert run_row.status == RunStatus.completed
        assert run_row.summary_json["completed_rounds"] == 2
        assert run_row.summary_json["avg_startup_ms"] == 380.0
        artifacts = (
            (await db.execute(select(MobileRunArtifact).where(MobileRunArtifact.run_id == run_id))).scalars().all()
        )
        events = (await db.execute(select(MobileRunEvent).where(MobileRunEvent.run_id == run_id))).scalars().all()
        assert len(artifacts) == 1 and artifacts[0].file_name.endswith("_startup.csv")
        assert len(events) == 2
    sync_svc.outbox.close()
