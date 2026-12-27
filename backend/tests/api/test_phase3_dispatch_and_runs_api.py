"""Standalone API tests for Phase 3 case/suite dispatch to client_id, screenshots, finish notifications, and stop cancel."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models.bootstrap  # noqa: F401
from app.api.deps import get_current_user, require_engineer
from app.api.v1.cases import runs as cases_runs_api
from app.api.v1.desktop_clients import router as desktop_clients_router
from app.core.database import get_db
from app.core.security import hash_password
from app.models.base import Base
from app.models.case import CaseStatus, CaseType, TestCase
from app.models.desktop_client import ClientDispatchJob, ClientNode, ClientNodeStatus
from app.models.device import Device, DeviceStatus
from app.models.project import Module, Project
from app.models.suite import SuiteRun, SuiteRunStatus, TestSuite
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject


@pytest_asyncio.fixture()
async def phase3_env(monkeypatch, tmp_path: Path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'phase3.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with sessions() as db:
        owner = User(
            username="p3_owner",
            email="p3_owner@example.com",
            hashed_password=hash_password("Pass123!"),
            role=UserRole.engineer,
            is_active=True,
        )
        db.add(owner)
        await db.flush()

        project = Project(name="P3 Project", description="phase3", owner_id=owner.id)
        db.add(project)
        await db.flush()
        db.add(UserProject(project_id=project.id, user_id=owner.id, role=ProjectRole.editor))

        module = Module(name="Mobile", project_id=project.id)
        db.add(module)
        await db.flush()

        case = TestCase(
            name="登录冒烟用例",
            case_code="ATP-P3-1",
            summary="phase3 smoke",
            case_type=CaseType.android,
            status=CaseStatus.active,
            review_status="approved",
            automation_status="auto",
            module_id=module.id,
            creator_id=owner.id,
            owner_id=owner.id,
            config={"steps": [{"action": "click", "name": "点击登录", "params": {"text": "登录"}}]},
        )
        db.add(case)
        await db.commit()
        for obj in (owner, project, module, case):
            await db.refresh(obj)

    uploaded_bytes: list[tuple[str, int]] = []
    sent_notifications: list[dict] = []

    from app.core import minio_client
    from app.services import notifier

    monkeypatch.setattr(minio_client, "ensure_bucket", lambda: None)
    monkeypatch.setattr(
        minio_client,
        "upload_bytes",
        lambda obj_name, data, ct="application/octet-stream": uploaded_bytes.append((obj_name, len(data))),
    )
    monkeypatch.setattr(minio_client, "presigned_url", lambda obj_name, **_kw: f"/api/v1/storage/media/{obj_name}")

    async def _fake_email_enabled(_db, _project_id):
        return False

    async def _fake_send_notifications(_db, _project_id, summary, report_html=None):
        sent_notifications.append({"summary": summary, "report_html": report_html})

    monkeypatch.setattr(notifier, "email_html_report_enabled", _fake_email_enabled)
    monkeypatch.setattr(notifier, "send_notifications", _fake_send_notifications)
    monkeypatch.setattr(cases_runs_api, "request_cancel", lambda _rid: None)

    from app.services import suite_orchestrator

    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *args, **kwargs: False)

    app = FastAPI()
    app.include_router(desktop_clients_router, prefix="/api/v1")
    app.include_router(cases_runs_api.router, prefix="/api/v1")

    async def override_get_db():
        async with sessions() as session:
            yield session

    async def override_user():
        return owner

    from tests.api.conftest import override_api_dependencies

    override_api_dependencies(app, db_override=override_get_db, user_override=override_user)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[require_engineer] = override_user

    yield {
        "app": app,
        "sessions": sessions,
        "owner": owner,
        "project": project,
        "module": module,
        "case": case,
        "uploaded": uploaded_bytes,
        "notifications": sent_notifications,
    }
    await engine.dispose()


@pytest.mark.asyncio
async def test_case_run_routes_to_client_dispatch_uploads_screenshot_notifies_and_cancels(phase3_env):
    app = phase3_env["app"]
    case = phase3_env["case"]
    sessions = phase3_env["sessions"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Register Windows desktop client with USB Android phone
        reg = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "desktop-win-p3",
                "machine_name": "WIN-P3",
                "platform": "windows",
                "devices": [{"serial": "USB-P3-001", "status": "online", "model": "Pixel 9"}],
            },
        )
        assert reg.status_code == 200
        device_id = reg.json()["devices"][0]["id"]

        # 2. Trigger run via standard /cases/{id}/run -> auto-routes to client_dispatch_jobs (not Celery)
        run_res = await client.post(
            f"/api/v1/cases/{case.id}/run",
            json={"extra_vars": {"device_id": device_id}},
        )
        assert run_res.status_code == 202
        run_body = run_res.json()
        run_id = run_body["id"]
        assert run_body["status"] == "pending"
        dispatch_job_id = run_body["result_summary"]["dispatch_job_id"]
        assert run_body["result_summary"]["client_id"] == "desktop-win-p3"

        # 3. Long-poll /events wakes immediately with queued_job_count == 1
        events_res = await client.get("/api/v1/client-dispatch/events?client_id=desktop-win-p3&timeout=0.5")
        assert events_res.status_code == 200
        assert events_res.json()["queued_job_count"] == 1

        # 4. Desktop claims job, uploads step screenshot, reports step, and finishes run -> notification triggered
        claim_res = await client.post(
            "/api/v1/client-dispatch/claim",
            json={"client_id": "desktop-win-p3", "supported_job_types": ["case_run"]},
        )
        assert claim_res.status_code == 200
        claimed_job = claim_res.json()
        assert claimed_job["id"] == dispatch_job_id
        assert claimed_job["target_run_id"] == run_id
        lease_token = claimed_job["lease_token"]

        shot_res = await client.post(
            f"/api/v1/client-runs/{run_id}/steps/0/screenshot",
            data={"client_id": "desktop-win-p3"},
            files={"file": ("step_0.png", b"\x89PNG\r\n\x1a\nSHOT", "image/png")},
        )
        assert shot_res.status_code == 200
        shot_url = shot_res.json()["url"]
        assert shot_url.startswith("/api/v1/storage/media/screenshots/runs/")

        steps_res = await client.post(
            f"/api/v1/client-runs/{run_id}/steps",
            json={
                "client_id": "desktop-win-p3",
                "idempotency_key": f"p3-steps-{run_id}",
                "steps": [
                    {
                        "step_index": 0,
                        "name": "点击登录",
                        "status": "passed",
                        "duration_ms": 180,
                        "screenshot_url": shot_url,
                    }
                ],
            },
        )
        assert steps_res.status_code == 200

        finish_res = await client.post(
            f"/api/v1/client-runs/{run_id}/finish",
            json={
                "client_id": "desktop-win-p3",
                "status": "passed",
                "duration_ms": 320,
                "dispatch_job_id": dispatch_job_id,
                "lease_token": lease_token,
                "idempotency_key": f"p3-finish-{run_id}",
            },
        )
        assert finish_res.status_code == 200
        assert finish_res.json()["status"] == "passed"
        assert len(phase3_env["notifications"]) == 1
        assert phase3_env["notifications"][0]["summary"]["status"] == "passed"

        # 5. Web /runs/{id}/stop immediately propagates cancel_requested to client dispatch job
        run2 = (await client.post(f"/api/v1/cases/{case.id}/run", json={"extra_vars": {"device_id": device_id}})).json()
        claim2 = (await client.post("/api/v1/client-dispatch/claim", json={"client_id": "desktop-win-p3"})).json()
        stop_res = await client.post(f"/api/v1/runs/{run2['id']}/stop")
        assert stop_res.status_code == 200

        prog2 = await client.post(
            f"/api/v1/client-dispatch/{claim2['id']}/progress",
            json={
                "client_id": "desktop-win-p3",
                "lease_token": claim2["lease_token"],
                "progress": {"executed_steps": 1},
            },
        )
        assert prog2.status_code == 200
        assert prog2.json()["cancel_requested"] is True

        events2 = await client.get("/api/v1/client-dispatch/events?client_id=desktop-win-p3&timeout=0.5")
        assert claim2["id"] in events2.json()["cancel_job_ids"]

    # 6. Offline client node returns 503 worker_offline on run trigger
    async with sessions() as db:
        node = (await db.execute(select(ClientNode).where(ClientNode.client_id == "desktop-win-p3"))).scalar_one()
        node.status = ClientNodeStatus.offline.value
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        offline_res = await client.post(f"/api/v1/cases/{case.id}/run", json={"extra_vars": {"device_id": device_id}})
        assert offline_res.status_code == 503
        assert "worker_offline" in offline_res.json()["detail"]


@pytest.mark.asyncio
async def test_suite_execute_case_run_routes_client_owned_device_and_finishes(phase3_env):
    import asyncio
    from app.services.desktop_client_service import finish_client_run
    from app.schemas.desktop_client import ClientRunFinishIn
    from app.services.suite_orchestrator import execute_case_run

    sessions = phase3_env["sessions"]
    owner = phase3_env["owner"]
    project = phase3_env["project"]
    case = phase3_env["case"]

    async with sessions() as db:
        node = ClientNode(
            client_id="desktop-suite-1",
            owner_id=owner.id,
            machine_name="SUITE-PC",
            platform="darwin",
            status=ClientNodeStatus.online.value,
            last_heartbeat_at=datetime.now(timezone.utc),
        )
        db.add(node)
        dev = Device(
            serial="USB-SUITE-01",
            client_id="desktop-suite-1",
            owner_id=owner.id,
            connection_mode="client_owned",
            status=DeviceStatus.online,
        )
        db.add(dev)
        suite = TestSuite(
            name="P3 Suite",
            project_id=project.id,
            creator_id=owner.id,
            case_ids=[{"case_id": case.id, "sort": 0}],
        )
        db.add(suite)
        await db.flush()
        suite_run = SuiteRun(
            suite_id=suite.id,
            triggered_by=owner.id,
            status=SuiteRunStatus.running,
        )
        db.add(suite_run)
        await db.commit()
        for obj in (dev, suite_run):
            await db.refresh(obj)

        async def _complete_from_desktop():
            for _ in range(30):
                await asyncio.sleep(0.05)
                async with sessions() as d2:
                    job = (
                        await d2.execute(
                            select(ClientDispatchJob).where(ClientDispatchJob.target_client_id == "desktop-suite-1")
                        )
                    ).scalar_one_or_none()
                    if job is not None and job.target_run_id:
                        from app.models.case import StepResult, RunStatus

                        d2.add(StepResult(run_id=job.target_run_id, step_index=0, name="wait", status=RunStatus.passed))
                        await d2.flush()
                        await finish_client_run(
                            d2,
                            owner,
                            job.target_run_id,
                            ClientRunFinishIn(
                                client_id="desktop-suite-1",
                                status="passed",
                                duration_ms=210,
                                dispatch_job_id=job.id,
                                lease_token=job.lease_token,
                                idempotency_key=f"suite-fin-{job.id}",
                            ),
                        )
                        return

        completer = asyncio.create_task(_complete_from_desktop())
        res = await execute_case_run(
            db,
            suite_run,
            case,
            {"device_id": dev.id},
            route_to_worker=True,
        )
        await completer
        assert res["status"] == "passed"
        assert res["case_id"] == case.id
