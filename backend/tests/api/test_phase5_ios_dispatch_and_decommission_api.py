"""Standalone Phase 5 API tests for desktop iOS dispatch and legacy tunnel decommission."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, require_engineer
from app.api.v1.cases import runs as cases_runs_api
from app.api.v1.desktop_clients import router as desktop_clients_router
from app.api.v1.device_agents import router as device_agents_router, ws_router as device_agents_ws_router
from app.core.database import get_db
from app.core.security import hash_password
from app.models.base import Base
from app.models.case import CaseStatus, CaseType, RunStatus, StepResult, TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob
from app.models.ios import IosDevice, IosDeviceStatus
from app.models.bootstrap import load_all_models
from app.models.project import Module, Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject
from desktop.gateway.config import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.sync import DesktopDeviceSyncService


@pytest_asyncio.fixture()
async def phase5_env(monkeypatch, tmp_path: Path):
    load_all_models()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'phase5.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with sessions() as db:
        owner = User(
            username="p5_owner",
            email="p5_owner@example.com",
            hashed_password=hash_password("Pass123!"),
            role=UserRole.engineer,
            is_active=True,
        )
        db.add(owner)
        await db.flush()

        project = Project(name="P5 iOS Project", description="phase5", owner_id=owner.id)
        db.add(project)
        await db.flush()
        db.add(UserProject(project_id=project.id, user_id=owner.id, role=ProjectRole.editor))

        module = Module(name="iOS Module", project_id=project.id)
        db.add(module)
        await db.flush()

        ios_case = TestCase(
            name="iOS 登录冒烟",
            case_code="ATP-P5-IOS-1",
            summary="desktop ios test",
            case_type=CaseType.ios,
            status=CaseStatus.active,
            review_status="approved",
            automation_status="auto",
            module_id=module.id,
            creator_id=owner.id,
            owner_id=owner.id,
            config={
                "steps": [
                    {"action": "click", "name": "点击按钮", "params": {"x": 120, "y": 240}},
                ]
            },
        )
        db.add(ios_case)
        await db.commit()
        for obj in (owner, project, module, ios_case):
            await db.refresh(obj)

    from app.core import minio_client
    from app.services import notifier

    monkeypatch.setattr(minio_client, "ensure_bucket", lambda: None)
    monkeypatch.setattr(minio_client, "upload_bytes", lambda *args, **kwargs: None)
    monkeypatch.setattr(minio_client, "presigned_url", lambda obj_name, **_kw: f"/api/v1/storage/media/{obj_name}")

    async def _no_email(_db, _pid):
        return False

    async def _no_notify(*_args, **_kwargs):
        return None

    monkeypatch.setattr(notifier, "email_html_report_enabled", _no_email)
    monkeypatch.setattr(notifier, "send_notifications", _no_notify)

    app = FastAPI()
    app.include_router(desktop_clients_router, prefix="/api/v1")
    app.include_router(cases_runs_api.router, prefix="/api/v1")
    app.include_router(device_agents_router, prefix="/api/v1/device-agents")
    app.include_router(device_agents_ws_router)

    async def _override_get_db():
        async with sessions() as session:
            yield session

    from tests.api.conftest import override_api_dependencies

    override_api_dependencies(app, db_override=_override_get_db, user_override=lambda: owner)
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: owner
    app.dependency_overrides[require_engineer] = lambda: owner

    yield {"app": app, "sessions": sessions, "owner": owner, "project": project, "ios_case": ios_case}
    await engine.dispose()


def test_legacy_ws_device_agent_and_script_retired_by_default():
    app = FastAPI()
    app.include_router(device_agents_router, prefix="/api/v1/device-agents")
    app.include_router(device_agents_ws_router)
    app.dependency_overrides[get_current_user] = lambda: User(id=1, username="u", role=UserRole.engineer)

    with TestClient(app) as client:
        script_resp = client.get("/api/v1/device-agents/agent-script")
        assert script_resp.status_code == 410

        list_resp = client.get("/api/v1/device-agents/")
        assert list_resp.status_code == 200
        assert list_resp.json()["deprecated"] is True

        with client.websocket_connect("/ws/device-agent") as ws:
            msg = json.loads(ws.receive_text())
            assert msg["code"] == "deprecated_tunnel"


import json  # noqa: E402


class _FakeWdaClient:
    def screenshot(self) -> bytes:
        return b"\x89PNG\r\n\x1a\nIOS_PNG"

    def source(self) -> str:
        return "<AppiumAUT />"

    def tap(self, _x: int, _y: int) -> None:
        return None

    def swipe(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def send_keys(self, _text: str) -> None:
        return None

    def press_home(self) -> None:
        return None

    def launch_app(self, _bid: str) -> None:
        return None

    def terminate_app(self, _bid: str) -> None:
        return None

    def delete_session(self) -> None:
        return None


@pytest.mark.asyncio
async def test_desktop_ios_register_dispatch_and_execute_end_to_end(phase5_env, tmp_path: Path, monkeypatch):
    app = phase5_env["app"]
    sessions = phase5_env["sessions"]
    ios_case = phase5_env["ios_case"]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "mac-desktop-ios-1",
                "machine_name": "Mac-Mini-Lab",
                "platform": "darwin",
                "capabilities": ["android", "ios"],
                "devices": [],
                "ios_devices": [
                    {
                        "udid": "00008130-IOS-USB-01",
                        "name": "iPhone 15 Lab",
                        "model": "iPhone16,1",
                        "os_version": "17.5",
                        "wda_local_port": 8100,
                        "status": "online",
                    }
                ],
            },
        )
        assert reg.status_code == 200

        async with sessions() as db:
            ios_dev = (await db.execute(select(IosDevice).where(IosDevice.udid == "00008130-IOS-USB-01"))).scalar_one()
            assert ios_dev.status == IosDeviceStatus.online
            assert ios_dev.appium_server_url == "client://mac-desktop-ios-1/wda/00008130-IOS-USB-01"
            ios_dev_id = ios_dev.id

        run_resp = await client.post(
            f"/api/v1/cases/{ios_case.id}/run",
            json={"extra_vars": {"ios_device_id": str(ios_dev_id)}},
        )
        assert run_resp.status_code == 202
        run_id = run_resp.json()["id"]

        async with sessions() as db:
            job = (
                await db.execute(select(ClientDispatchJob).where(ClientDispatchJob.target_run_id == run_id))
            ).scalar_one()
            assert job.job_type == "ios_case_run"
            assert job.target_client_id == "mac-desktop-ios-1"

        # Active iOS lease blocks another desktop client from hijacking the device
        hijack = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "mac-desktop-ios-2",
                "machine_name": "Hijack-Mac",
                "platform": "darwin",
                "capabilities": ["ios"],
                "devices": [],
                "ios_devices": [{"udid": "00008130-IOS-USB-01", "status": "online"}],
            },
        )
        assert hijack.status_code == 409

    loop = asyncio.get_running_loop()

    class _ASGISyncBridge(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            async def _send() -> httpx.Response:
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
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

            return asyncio.run_coroutine_threadsafe(_send(), loop).result(timeout=20.0)

    cfg = GatewayConfig(
        client_id="mac-desktop-ios-1",
        machine_name="Mac-Mini-Lab",
        platform="darwin",
        server_url="http://test",
        outbox_db_path=str(tmp_path / "ios_wal.db"),
    )
    sync_svc = DesktopDeviceSyncService(cfg, remote_transport=ASGITransport(app=app))
    sync_svc._auth_header = "Bearer test"
    worker = DesktopDispatchWorker(
        sync_svc,
        wda_client_factory=lambda _udid, _port: _FakeWdaClient(),  # type: ignore[arg-type, return-value]
    )
    worker._build_sync_httpx_client = lambda timeout=20.0: httpx.Client(  # type: ignore[method-assign]
        base_url="http://test",
        timeout=timeout,
        transport=_ASGISyncBridge(),
    )

    proto = worker._build_protocol_client()
    claimed = await asyncio.to_thread(proto.claim_job, ["ios_case_run"])
    assert claimed is not None
    exec_out = await asyncio.to_thread(worker._execute_claimed_job_sync, claimed)
    assert exec_out["status"] == "passed"

    async with sessions() as db:
        run_row = await db.get(TestRun, run_id)
        assert run_row is not None and run_row.status == RunStatus.passed
        steps = (await db.execute(select(StepResult).where(StepResult.run_id == run_id))).scalars().all()
        assert (
            len(steps) == 1 and steps[0].screenshot_url == f"/api/v1/storage/media/screenshots/runs/{run_id}/step_0.png"
        )

        # Suite orchestrator also routes CaseType.ios cleanly without KeyError
        from app.models.suite import SuiteRun, SuiteRunStatus, TestSuite
        from app.services import suite_orchestrator

        monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *args, **kwargs: False)
        monkeypatch.setattr(suite_orchestrator.settings, "SUITE_CHILD_TASK_TIMEOUT_SECONDS", 5)

        ios_suite = TestSuite(
            name="P5 iOS Suite",
            project_id=phase5_env["project"].id,
            creator_id=phase5_env["owner"].id,
            case_ids=[{"case_id": ios_case.id, "sort": 0}],
        )
        db.add(ios_suite)
        await db.flush()
        s_run = SuiteRun(
            suite_id=ios_suite.id,
            triggered_by=phase5_env["owner"].id,
            status=SuiteRunStatus.running,
        )
        db.add(s_run)
        await db.commit()
        await db.refresh(s_run)

        async def _complete_suite_ios():
            for _ in range(30):
                await asyncio.sleep(0.05)
                claimed_suite = await asyncio.to_thread(proto.claim_job, ["ios_case_run"])
                if claimed_suite is not None:
                    await asyncio.to_thread(worker._execute_claimed_job_sync, claimed_suite)
                    return

        completer = asyncio.create_task(_complete_suite_ios())
        suite_res = await suite_orchestrator.execute_case_run(
            db,
            s_run,
            ios_case,
            {"ios_device_id": str(ios_dev_id)},
            route_to_worker=True,
        )
        await completer
        assert suite_res["status"] == "passed"

    sync_svc.outbox.close()
