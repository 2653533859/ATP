"""API, concurrency, lease reconciliation, idempotency, and RBAC tests for desktop client protocol."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import desktop_clients as dc_module
from app.core import minio_client
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseType, StepResult, TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob, ClientNode
from app.models.device import Device, DeviceLease, DeviceStatus
from app.models.mobile_special import DeviceScopeType, MobileSpecialTask, SourceType, TaskType
from app.models.project import Module, Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject
from app.services.desktop_client_service import reconcile_desktop_clients_and_jobs

load_all_models()

_get_db = dc_module.get_db
_get_current_user = dc_module.get_current_user
_require_engineer = dc_module.require_engineer


@pytest_asyncio.fixture
async def protocol_env(tmp_path: Path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'desktop_proto.sqlite3').as_posix()}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with sessions() as db:
        owner = User(id=1, username="alice", email="alice@example.com", hashed_password="x", role=UserRole.engineer)
        other = User(id=2, username="bob", email="bob@example.com", hashed_password="x", role=UserRole.engineer)
        viewer = User(id=3, username="carol", email="carol@example.com", hashed_password="x", role=UserRole.viewer)
        admin = User(id=4, username="root", email="root@example.com", hashed_password="x", role=UserRole.admin)
        db.add_all([owner, other, viewer, admin])
        await db.flush()

        project = Project(id=10, name="Mobile App", owner_id=owner.id)
        db.add(project)
        await db.flush()
        module = Module(id=50, project_id=project.id, name="Auth")
        db.add(module)
        await db.flush()
        db.add(UserProject(user_id=owner.id, project_id=project.id, role=ProjectRole.owner))
        db.add(UserProject(user_id=other.id, project_id=project.id, role=ProjectRole.editor))

        case = TestCase(
            id=100,
            module_id=module.id,
            name="Login Android",
            case_code="ATP-APP-100",
            summary="Verify login",
            case_type=CaseType.android,
            config={},
            creator_id=owner.id,
            owner_id=owner.id,
        )
        task = MobileSpecialTask(
            id=200,
            name="Cold Startup Benchmark",
            project_id=project.id,
            task_type=TaskType.performance,
            source_type=SourceType.apk_only,
            device_scope_type=DeviceScopeType.single_device,
            app_package="com.demo.app",
            schedule_enabled=True,
            cron_expression="0 9 * * *",
            created_by=owner.id,
        )
        db.add_all([case, task])
        await db.commit()

    uploaded_objects: dict[str, bytes] = {}
    monkeypatch.setattr(minio_client, "ensure_bucket", lambda: None)
    monkeypatch.setattr(
        minio_client, "upload_bytes", lambda obj, data, _ct="": uploaded_objects.setdefault(obj, data) and obj
    )
    monkeypatch.setattr(
        minio_client,
        "upload_file",
        lambda obj, path, _ct="": uploaded_objects.setdefault(obj, Path(path).read_bytes()) and obj,
    )
    monkeypatch.setattr(minio_client, "presigned_url", lambda obj, _exp=86400: f"/api/v1/storage/media/{obj}")

    active_user: dict[str, User] = {"user": owner}

    app = FastAPI()
    app.include_router(dc_module.router, prefix="/api/v1")

    async def override_get_db():
        async with sessions() as session:
            yield session

    async def override_current_user():
        return active_user["user"]

    async def override_require_engineer():
        u = active_user["user"]
        if u.role not in (UserRole.admin, UserRole.engineer):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return u

    app.dependency_overrides[_get_db] = override_get_db
    app.dependency_overrides[_get_current_user] = override_current_user
    app.dependency_overrides[_require_engineer] = override_require_engineer

    yield {
        "app": app,
        "sessions": sessions,
        "active_user": active_user,
        "owner": owner,
        "other": other,
        "viewer": viewer,
        "admin": admin,
        "project": project,
        "case": case,
        "task": task,
        "uploaded": uploaded_objects,
    }
    await engine.dispose()


@pytest.mark.asyncio
async def test_client_device_lifecycle_takeover_and_rbac(protocol_env):
    app = protocol_env["app"]
    active_user = protocol_env["active_user"]
    other = protocol_env["other"]
    viewer = protocol_env["viewer"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        server_info = await client.get("/api/v1/client/info")
        assert server_info.status_code == 200
        assert server_info.json() == {"is_client": False, "protocol_version": "1.0", "mode": "server"}

        # 1. Register client + two devices on macOS host
        res = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "mac-alice",
                "machine_name": "Alice-MBP",
                "platform": "darwin",
                "capabilities": ["android", "scrcpy"],
                "devices": [
                    {"serial": "USB-001", "status": "online", "model": "Pixel 8", "brand": "Google"},
                    {"serial": "USB-002", "status": "online", "model": "Find X7", "brand": "OPPO"},
                ],
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["node"]["client_id"] == "mac-alice"
        assert len(body["devices"]) == 2
        dev1_id = body["devices"][0]["id"]

        # 2. Viewer is forbidden
        active_user["user"] = viewer
        res_viewer = await client.post(
            "/api/v1/client-devices/heartbeat",
            json={"client_id": "mac-alice", "devices": []},
        )
        assert res_viewer.status_code == 403

        # 3. Another non-admin engineer cannot hijack mac-alice heartbeats
        active_user["user"] = other
        res_other_hb = await client.post(
            "/api/v1/client-devices/heartbeat",
            json={"client_id": "mac-alice", "devices": []},
        )
        assert res_other_hb.status_code == 403

        # 4. Physical USB cable moves USB-002 to Bob's Windows PC -> automatic takeover when idle
        res_takeover = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "win-bob",
                "machine_name": "Bob-PC",
                "platform": "windows",
                "capabilities": ["android"],
                "devices": [{"serial": "USB-002", "status": "online", "model": "Find X7"}],
            },
        )
        assert res_takeover.status_code == 200
        assert res_takeover.json()["devices"][0]["client_id"] == "win-bob"
        assert res_takeover.json()["devices"][0]["owner_id"] == other.id

        # 5. Unplugging USB-001 from mac-alice marks it offline on re-register, logout offlines remaining
        active_user["user"] = protocol_env["owner"]
        res_hb = await client.post(
            "/api/v1/client-devices/heartbeat",
            json={
                "client_id": "mac-alice",
                "devices": [{"serial": "USB-001", "status": "online"}],
            },
        )
        assert res_hb.status_code == 200
        assert res_hb.json()["online_device_count"] == 1

        res_logout = await client.post("/api/v1/client-devices/logout", json={"client_id": "mac-alice"})
        assert res_logout.status_code == 200
        assert res_logout.json()["offlined_devices"] == 1

    async with protocol_env["sessions"]() as db:
        dev1 = await db.get(Device, dev1_id)
        assert dev1 is not None and dev1.status == DeviceStatus.offline


@pytest.mark.asyncio
async def test_dispatch_concurrent_claim_cancel_expiry_and_idempotent_recover(protocol_env):
    app = protocol_env["app"]
    sessions = protocol_env["sessions"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "win-runner",
                "machine_name": "Runner-PC",
                "platform": "windows",
                "devices": [{"serial": "EMU-5554", "status": "online", "model": "Pixel"}],
            },
        )
        dev_id = reg.json()["devices"][0]["id"]

        # Web triggers remote case_run job onto client-owned device
        job_res = await client.post(
            "/api/v1/client-dispatch/jobs",
            json={
                "job_type": "case_run",
                "project_id": 10,
                "device_id": dev_id,
                "payload": {"case_id": 100},
                "idempotency_key": "dispatch-case-100",
            },
        )
        assert job_res.status_code == 200
        job_id = job_res.json()["id"]
        lease_token = job_res.json()["lease_token"]
        assert job_res.json()["status"] == "queued"

        # Two concurrent claims must yield exactly 1 winner and 1 None
        claim_a, claim_b = await asyncio.gather(
            client.post("/api/v1/client-dispatch/claim", json={"client_id": "win-runner"}),
            client.post("/api/v1/client-dispatch/claim", json={"client_id": "win-runner"}),
        )
        assert claim_a.status_code == 200 and claim_b.status_code == 200
        winners = [r.json() for r in (claim_a, claim_b) if r.json() is not None]
        losers = [r.json() for r in (claim_a, claim_b) if r.json() is None]
        assert len(winners) == 1 and len(losers) == 1
        assert winners[0]["id"] == job_id
        assert winners[0]["status"] == "claimed"

        # Web requests cancellation while client reports progress -> client observes cancel_requested=True
        cancel_res = await client.post(f"/api/v1/client-dispatch/{job_id}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["cancel_requested"] is True

        prog_res = await client.post(
            f"/api/v1/client-dispatch/{job_id}/progress",
            json={
                "client_id": "win-runner",
                "lease_token": lease_token,
                "progress": {"step": 1},
                "extend_lease_seconds": 90,
            },
        )
        assert prog_res.status_code == 200
        assert prog_res.json()["status"] == "running"
        assert prog_res.json()["cancel_requested"] is True

        # Simulate network drop -> lease expires -> reconciliation marks client offline and job expired
        async with sessions() as db:
            node = (await db.execute(select(ClientNode).where(ClientNode.client_id == "win-runner"))).scalar_one()
            job = await db.get(ClientDispatchJob, job_id)
            assert job is not None
            past = datetime.now(timezone.utc) - timedelta(seconds=120)
            node.last_heartbeat_at = past
            job.lease_expires_at = past
            await db.commit()

        async with sessions() as db:
            reconcile_stats = await reconcile_desktop_clients_and_jobs(db)
            assert reconcile_stats["offlined_clients"] == 1
            assert reconcile_stats["offlined_devices"] == 1
            assert reconcile_stats["expired_jobs"] == 1
            lease = (await db.execute(select(DeviceLease).where(DeviceLease.device_id == dev_id))).scalar_one_or_none()
            assert lease is None

        # Client reconnects and sends idempotent recover twice -> deduplicated on replay
        rec1 = await client.post(
            f"/api/v1/client-dispatch/{job_id}/recover",
            json={
                "client_id": "win-runner",
                "idempotency_key": "recover-key-1",
                "final_status": "completed",
                "rounds": [{"round_index": 1, "metrics": {"startup_ms": 340}}],
                "summary": {"avg_startup_ms": 340},
            },
        )
        assert rec1.status_code == 200
        assert rec1.json()["deduplicated"] is False
        assert rec1.json()["recovered_rounds"] == 1
        assert rec1.json()["status"] == "completed"

        rec2 = await client.post(
            f"/api/v1/client-dispatch/{job_id}/recover",
            json={
                "client_id": "win-runner",
                "idempotency_key": "recover-key-1",
                "final_status": "completed",
                "rounds": [{"round_index": 1, "metrics": {"startup_ms": 340}}],
                "summary": {"avg_startup_ms": 340},
            },
        )
        assert rec2.status_code == 200
        assert rec2.json()["deduplicated"] is True


@pytest.mark.asyncio
async def test_client_runs_templates_special_artifacts_and_tasks(protocol_env):
    app = protocol_env["app"]
    sessions = protocol_env["sessions"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "mac-special",
                "machine_name": "Mac-Lab",
                "platform": "darwin",
                "devices": [{"serial": "SER-999", "status": "online", "model": "Xiaomi 14"}],
            },
        )
        dev_id = reg.json()["devices"][0]["id"]

        async with sessions() as db:
            task = await db.get(MobileSpecialTask, 200)
            assert task is not None
            task.device_id = dev_id
            await db.commit()

        # 1. Scheduled task sync
        tasks_res = await client.get("/api/v1/client-tasks", params={"client_id": "mac-special"})
        assert tasks_res.status_code == 200
        assert len(tasks_res.json()) == 1
        assert tasks_res.json()[0]["device_serial"] == "SER-999"

        # 2. UI run lifecycle (create -> steps -> template upload -> finish)
        run_res = await client.post(
            "/api/v1/client-runs",
            json={
                "project_id": 10,
                "case_id": 100,
                "client_id": "mac-special",
                "device_id": dev_id,
                "device_serial": "SER-999",
                "idempotency_key": "create-run-1",
            },
        )
        assert run_res.status_code == 200
        run_id = run_res.json()["id"]

        steps_res = await client.post(
            f"/api/v1/client-runs/{run_id}/steps",
            json={
                "client_id": "mac-special",
                "idempotency_key": "steps-batch-1",
                "steps": [
                    {"step_index": 0, "name": "Launch", "status": "passed", "duration_ms": 110},
                    {"step_index": 1, "name": "Tap Login", "status": "passed", "duration_ms": 80},
                ],
            },
        )
        assert steps_res.status_code == 200
        assert steps_res.json()["upserted"] == 2

        tpl_res = await client.post(
            "/api/v1/client-templates",
            data={"project_id": "10", "client_id": "mac-special"},
            files={"file": ("login_btn.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        )
        assert tpl_res.status_code == 200
        assert tpl_res.json()["object_name"].startswith("client-templates/projects/10/")

        fin_res = await client.post(
            f"/api/v1/client-runs/{run_id}/finish",
            json={
                "client_id": "mac-special",
                "idempotency_key": "finish-run-1",
                "status": "passed",
                "duration_ms": 190,
                "result_summary": {"passed": 2, "total": 2},
            },
        )
        assert fin_res.status_code == 200
        assert fin_res.json()["status"] == "passed"

        # 3. Mobile special run lifecycle (create -> artifact streaming upload -> finish with metrics)
        sp_create = await client.post(
            "/api/v1/client-special",
            json={
                "task_id": 200,
                "client_id": "mac-special",
                "device_id": dev_id,
                "device_serial": "SER-999",
            },
        )
        assert sp_create.status_code == 200
        sp_run_id = sp_create.json()["id"]

        art1 = await client.post(
            f"/api/v1/client-special/{sp_run_id}/artifacts",
            data={
                "client_id": "mac-special",
                "artifact_type": "trace",
                "idempotency_key": "trace-upload-1",
            },
            files={"file": ("perfetto.trace", b"PERFETTO-DATA", "application/octet-stream")},
        )
        assert art1.status_code == 200
        assert art1.json()["deduplicated"] is False

        # Replaying artifact upload with the same idempotency_key deduplicates cleanly
        art2 = await client.post(
            f"/api/v1/client-special/{sp_run_id}/artifacts",
            data={
                "client_id": "mac-special",
                "artifact_type": "trace",
                "idempotency_key": "trace-upload-1",
            },
            files={"file": ("perfetto.trace", b"PERFETTO-DATA", "application/octet-stream")},
        )
        assert art2.status_code == 200
        assert art2.json()["deduplicated"] is True

        sp_fin = await client.post(
            f"/api/v1/client-special/{sp_run_id}/finish",
            json={
                "client_id": "mac-special",
                "idempotency_key": "sp-finish-1",
                "status": "completed",
                "duration_ms": 2500,
                "summary": {"avg_fps": 59.4},
                "metrics": [{"metric_type": "fps", "metric_value": 59.4}],
                "incidents": [],
            },
        )
        assert sp_fin.status_code == 200
        assert sp_fin.json()["status"] == "completed"

    async with sessions() as db:
        stored_run = await db.get(TestRun, run_id)
        stored_steps = (await db.execute(select(StepResult).where(StepResult.run_id == run_id))).scalars().all()
        assert stored_run is not None and stored_run.status.value == "passed"
        assert len(stored_steps) == 2


def test_android_case_client_incompatibility_reason_blocks_unsupported_steps() -> None:
    from types import SimpleNamespace

    from app.services.execution_routing import android_case_client_incompatibility_reason

    ok_case = SimpleNamespace(config={"steps": [{"action": "click", "params": {"text": "登录"}}]})
    assert android_case_client_incompatibility_reason(ok_case) is None

    disabled_img_case = SimpleNamespace(
        config={
            "steps": [
                {"action": "click_image", "disabled": True, "params": {"image_object_name": "a.png"}},
                {"action": "wait", "params": {"ms": 100}},
            ]
        }
    )
    assert android_case_client_incompatibility_reason(disabled_img_case) is None

    img_case = SimpleNamespace(config={"steps": [{"action": "click_image", "params": {"image_object_name": "a.png"}}]})
    reason_img = android_case_client_incompatibility_reason(img_case)
    assert reason_img is not None and "click_image" in reason_img

    ocr_case = SimpleNamespace(config={"steps": [{"action": "extract_by_ocr", "params": {"region": [0, 0, 1, 1]}}]})
    reason_ocr = android_case_client_incompatibility_reason(ocr_case)
    assert reason_ocr is not None and "extract_by_ocr" in reason_ocr

    xpath_case = SimpleNamespace(config={"steps": [{"action": "click", "params": {"xpath": "//node[@text='OK']"}}]})
    reason_xpath = android_case_client_incompatibility_reason(xpath_case)
    assert reason_xpath is not None and "xpath" in reason_xpath

    xpath_partial_coord = SimpleNamespace(
        config={"steps": [{"action": "click", "params": {"xpath": "//node", "x": 10}}]}
    )
    assert android_case_client_incompatibility_reason(xpath_partial_coord) is not None

    xpath_zero_x = SimpleNamespace(
        config={"steps": [{"action": "click", "params": {"xpath": "//node", "x": 0, "y": 100}}]}
    )
    assert android_case_client_incompatibility_reason(xpath_zero_x) is None


@pytest.mark.asyncio
async def test_deleted_offline_client_device_does_not_resurrect_on_heartbeat(protocol_env) -> None:
    app = protocol_env["app"]
    sessions = protocol_env["sessions"]
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "win-no-resurrect",
                "machine_name": "WIN-NR",
                "platform": "windows",
                "devices": [{"serial": "172.16.102.247:5555", "status": "online", "model": "Pixel"}],
            },
        )
        assert reg.status_code == 200
        dev_id = reg.json()["devices"][0]["id"]

        # Simulate deleting the offline device from DB
        async with sessions() as db:
            dev = await db.get(Device, dev_id)
            assert dev is not None
            await db.delete(dev)
            await db.commit()

        # Subsequent heartbeat/register reporting the same serial as offline must NOT recreate it
        hb = await client.post(
            "/api/v1/client-devices/heartbeat",
            json={
                "client_id": "win-no-resurrect",
                "devices": [{"serial": "172.16.102.247:5555", "status": "offline"}],
            },
        )
        assert hb.status_code == 200

        async with sessions() as db:
            reloaded = (
                await db.execute(select(Device).where(Device.serial == "172.16.102.247:5555"))
            ).scalar_one_or_none()
            assert reloaded is None
