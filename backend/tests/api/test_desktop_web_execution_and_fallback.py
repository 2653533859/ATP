"""Standalone tests for desktop bundled Playwright Web execution and server fallback."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, require_engineer
from app.api.v1.cases import runs as cases_runs_api
from app.api.v1.desktop_clients import router as desktop_clients_router
from app.core.database import get_db
from app.core.security import hash_password
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseStatus, CaseType, RunStatus, StepResult, TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob, ClientDispatchJobStatus
from app.models.project import Module, Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject
from atp_device_engine import (
    InMemorySink,
    LocalWebUnavailableError,
    check_playwright_runtime,
    execute_web_lowcode_case,
)
from desktop.gateway.config import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.sync import DesktopDeviceSyncService


def _make_fake_browsers_dir(root: Path) -> Path:
    browsers_root = root / "playwright-browsers"
    if sys.platform.startswith("win"):
        exe = browsers_root / "chromium-1228" / "chrome-win64" / "chrome.exe"
    elif sys.platform == "darwin":
        exe = (
            browsers_root
            / "chromium-1228"
            / "chrome-mac-arm64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing"
        )
    else:
        exe = browsers_root / "chromium-1228" / "chrome-linux64" / "chrome"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"FAKE_CHROMIUM")
    return browsers_root


class _FakePage:
    def __init__(self, ops: list[tuple[Any, ...]]) -> None:
        self.url = "about:blank"
        self._ops = ops

    def on(self, _event: str, _cb: Any) -> None:
        return None

    def goto(self, url: str, **_kwargs: Any) -> None:
        self.url = url
        self._ops.append(("goto", url))

    def fill(self, selector: str, value: str, **_kwargs: Any) -> None:
        self._ops.append(("fill", selector, value))

    def click(self, selector: str, **_kwargs: Any) -> None:
        self._ops.append(("click", selector))

    def inner_text(self, _selector: str) -> str:
        return "欢迎回来 admin"

    def locator(self, _sel: str) -> Any:
        class _Loc:
            def wait_for(self, **_kw: Any) -> None:
                return None

        return _Loc()

    def screenshot(self, **_kwargs: Any) -> bytes:
        return b"\x89PNG\r\n\x1a\nFAKE_WEB"


class _FakeContext:
    def __init__(self, ops: list[tuple[Any, ...]]) -> None:
        self._ops = ops

    def new_page(self) -> _FakePage:
        return _FakePage(self._ops)

    def close(self) -> None:
        return None


class _FakeBrowser:
    def __init__(self, ops: list[tuple[Any, ...]]) -> None:
        self._ops = ops

    def new_context(self, **_kwargs: Any) -> _FakeContext:
        return _FakeContext(self._ops)

    def close(self) -> None:
        return None


class _FakeChromium:
    def __init__(self, ops: list[tuple[Any, ...]], *, fail_launch: bool = False) -> None:
        self._ops = ops
        self._fail_launch = fail_launch

    def launch(self, **kwargs: Any) -> _FakeBrowser:
        if self._fail_launch:
            raise RuntimeError("Chromium failed to start: missing sandbox")
        self._ops.append(("launch", kwargs.get("executable_path"), kwargs.get("headless")))
        return _FakeBrowser(self._ops)


class _FakeSyncPlaywrightCM:
    def __init__(self, ops: list[tuple[Any, ...]], *, fail_launch: bool = False) -> None:
        self._ops = ops
        self._fail_launch = fail_launch

    def __enter__(self) -> Any:
        ops = self._ops
        fail_launch = self._fail_launch

        class _PW:
            chromium = _FakeChromium(ops, fail_launch=fail_launch)

        return _PW()

    def __exit__(self, *args: Any) -> None:
        return None


def test_local_web_runner_executes_and_validates_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "atp_device_engine.web_runner.importlib.util.find_spec", lambda name: object() if name == "playwright" else None
    )
    browsers_dir = _make_fake_browsers_dir(tmp_path)
    ok, exe, reason = check_playwright_runtime(browsers_dir)
    assert ok is True and exe is not None and reason is None

    ops: list[tuple[Any, ...]] = []
    sink = InMemorySink()
    summary = execute_web_lowcode_case(
        run_id=701,
        steps=[
            {"action": "goto", "name": "打开登录页", "params": {"url": "https://app.example.test/login"}},
            {"action": "fill", "name": "输入账号", "params": {"selector": "#user", "value": "{{USER}}"}},
            {"action": "click", "name": "点击登录", "params": {"selector": "button[type=submit]"}},
            {"action": "assert_text", "name": "断言欢迎语", "params": {"text": "欢迎回来"}},
        ],
        config={"browser": "chromium", "headless": True},
        sink=sink,
        extra_vars={"USER": "alice"},
        screenshot_uploader=lambda idx, raw: f"/api/v1/storage/media/screenshots/runs/701/step_{idx}.png",
        browsers_path=browsers_dir,
        playwright_factory=lambda: _FakeSyncPlaywrightCM(ops),
    )
    assert summary.status == "passed"
    assert summary.summary["execution_target"] == "client"
    assert len(sink.steps) == 4
    assert ("fill", "#user", "alice") in ops

    # Non-Chromium browser triggers fallback signal instead of failing locally
    with pytest.raises(LocalWebUnavailableError):
        execute_web_lowcode_case(
            run_id=702,
            steps=[{"action": "goto", "name": "打开", "params": {"url": "https://app.example.test"}}],
            config={"browser": "firefox"},
            sink=InMemorySink(),
            browsers_path=browsers_dir,
            playwright_factory=lambda: _FakeSyncPlaywrightCM(ops),
        )

    # Browser launch crash before steps triggers fallback signal
    with pytest.raises(LocalWebUnavailableError):
        execute_web_lowcode_case(
            run_id=703,
            steps=[{"action": "goto", "name": "打开", "params": {"url": "https://app.example.test"}}],
            config={"browser": "chromium"},
            sink=InMemorySink(),
            browsers_path=browsers_dir,
            playwright_factory=lambda: _FakeSyncPlaywrightCM([], fail_launch=True),
        )


@pytest_asyncio.fixture()
async def web_dispatch_env(monkeypatch, tmp_path: Path):
    load_all_models()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'web_dispatch.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with sessions() as db:
        owner = User(
            username="web_owner",
            email="web_owner@example.com",
            hashed_password=hash_password("Pass123!"),
            role=UserRole.engineer,
            is_active=True,
        )
        db.add(owner)
        await db.flush()

        project = Project(name="Desktop Web Project", description="web", owner_id=owner.id)
        db.add(project)
        await db.flush()
        db.add(UserProject(project_id=project.id, user_id=owner.id, role=ProjectRole.editor))

        module = Module(name="Web Module", project_id=project.id)
        db.add(module)
        await db.flush()

        web_case = TestCase(
            name="Web 登录流",
            case_code="ATP-WEB-CLIENT-1",
            summary="desktop web lowcode",
            case_type=CaseType.web,
            status=CaseStatus.active,
            review_status="approved",
            automation_status="auto",
            module_id=module.id,
            creator_id=owner.id,
            owner_id=owner.id,
            config={
                "browser": "chromium",
                "headless": True,
                "steps": [
                    {"action": "goto", "name": "打开首页", "params": {"url": "https://example.test"}},
                    {"action": "assert_text", "name": "校验标题", "params": {"text": "欢迎回来"}},
                ],
            },
        )
        db.add(web_case)
        await db.commit()
        for obj in (owner, project, module, web_case):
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

    async def _override_get_db():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: owner
    app.dependency_overrides[require_engineer] = lambda: owner

    yield {"app": app, "sessions": sessions, "owner": owner, "project": project, "web_case": web_case}
    await engine.dispose()


@pytest.mark.asyncio
async def test_web_case_routing_client_first_and_auto_fallback(web_dispatch_env, tmp_path: Path, monkeypatch) -> None:
    app = web_dispatch_env["app"]
    sessions = web_dispatch_env["sessions"]
    web_case = web_dispatch_env["web_case"]

    server_enqueued: list[tuple[int, dict[str, Any], Any]] = []
    from app.services import execution_routing

    def _fake_enqueue_case_run(_task, run_id, extra_vars, trace_id, case_type, **_kw):
        server_enqueued.append((run_id, dict(extra_vars), case_type))
        return "default"

    monkeypatch.setattr(cases_runs_api, "enqueue_case_run", _fake_enqueue_case_run)
    monkeypatch.setattr(execution_routing, "enqueue_case_run", _fake_enqueue_case_run)

    browsers_dir = _make_fake_browsers_dir(tmp_path)
    monkeypatch.setattr(
        "atp_device_engine.web_runner.importlib.util.find_spec",
        lambda name: object() if name == "playwright" else None,
    )

    # 1. Register desktop client advertising "web_playwright" capability
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": "win-desktop-web-1",
                "machine_name": "WIN-WEB-LAB",
                "platform": "windows",
                "capabilities": ["android", "web_playwright"],
                "devices": [],
            },
        )
        assert reg.status_code == 200

        # 2. Trigger run with execution_target="auto" + client_id -> routes to desktop client!
        trigger_auto = await client.post(
            f"/api/v1/cases/{web_case.id}/run",
            json={"execution_target": "auto", "client_id": "win-desktop-web-1"},
        )
        assert trigger_auto.status_code == 202
        client_run_id = trigger_auto.json()["id"]
        assert server_enqueued == []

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
        client_id="win-desktop-web-1",
        machine_name="WIN-WEB-LAB",
        platform="windows",
        server_url="http://test",
        playwright_browsers_path=str(browsers_dir),
        outbox_db_path=tmp_path / "web_wal.db",
    )
    sync_svc = DesktopDeviceSyncService(cfg, remote_transport=ASGITransport(app=app))
    sync_svc._auth_header = "Bearer test"
    ops: list[tuple[Any, ...]] = []
    worker = DesktopDispatchWorker(
        sync_svc,
        web_playwright_factory=lambda: _FakeSyncPlaywrightCM(ops),
    )
    worker._build_sync_httpx_client = lambda timeout=20.0: httpx.Client(  # type: ignore[method-assign]
        base_url="http://test",
        timeout=timeout,
        transport=_ASGISyncBridge(),
    )

    proto = worker._build_protocol_client()
    claimed = await asyncio.to_thread(proto.claim_job, ["web_case_run"])
    assert claimed is not None and claimed["job_type"] == "web_case_run"
    exec_out = await asyncio.to_thread(worker._execute_claimed_job_sync, claimed)
    assert exec_out["status"] == "passed"

    async with sessions() as db:
        run_row = await db.get(TestRun, client_run_id)
        assert run_row is not None and run_row.status == RunStatus.passed
        assert (run_row.result_summary or {}).get("execution_target") == "client"
        steps = (await db.execute(select(StepResult).where(StepResult.run_id == client_run_id))).scalars().all()
        assert len(steps) == 2

    # 3. Trigger with execution_target="server" -> bypasses desktop client cleanly
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        trigger_srv = await client.post(
            f"/api/v1/cases/{web_case.id}/run",
            json={"execution_target": "server", "client_id": "win-desktop-web-1"},
        )
        assert trigger_srv.status_code == 202
        srv_run_id = trigger_srv.json()["id"]
        assert any(rid == srv_run_id for rid, _, _ in server_enqueued)

    # 4. Trigger with execution_target="auto", simulate local browser launch failure -> auto fallback to server!
    server_enqueued.clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        trigger_fb = await client.post(
            f"/api/v1/cases/{web_case.id}/run",
            json={"execution_target": "auto", "client_id": "win-desktop-web-1"},
        )
        assert trigger_fb.status_code == 202
        fb_run_id = trigger_fb.json()["id"]

    worker.web_playwright_factory = lambda: _FakeSyncPlaywrightCM([], fail_launch=True)
    claimed_fb = await asyncio.to_thread(proto.claim_job, ["web_case_run"])
    assert claimed_fb is not None
    fb_out = await asyncio.to_thread(worker._execute_claimed_job_sync, claimed_fb)
    assert fb_out["status"] == "fallback_to_server"
    assert any(rid == fb_run_id for rid, _, _ in server_enqueued)

    async with sessions() as db:
        fb_run = await db.get(TestRun, fb_run_id)
        assert fb_run is not None and fb_run.status == RunStatus.pending
        assert (fb_run.result_summary or {}).get("execution_target") == "server"
        assert (fb_run.result_summary or {}).get("fallback_from_client_id") == "win-desktop-web-1"
        fb_job = await db.get(ClientDispatchJob, claimed_fb["id"])
        assert fb_job is not None and fb_job.status == ClientDispatchJobStatus.cancelled.value
        assert (fb_job.result_json or {}).get("fallback_to_server") is True

    # 5. Pre-dispatch fallback: when client loses "web_playwright" capability, "auto" routes directly to server
    server_enqueued.clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post(
            "/api/v1/client-devices/heartbeat",
            json={"client_id": "win-desktop-web-1", "capabilities": ["android"], "devices": []},
        )
        trigger_pre_fb = await client.post(
            f"/api/v1/cases/{web_case.id}/run",
            json={"execution_target": "auto", "client_id": "win-desktop-web-1"},
        )
        assert trigger_pre_fb.status_code == 202
        pre_fb_id = trigger_pre_fb.json()["id"]
        assert any(rid == pre_fb_id for rid, _, _ in server_enqueued)
        assert "Playwright" in (trigger_pre_fb.json().get("result_summary") or {}).get("fallback_reason", "")

    sync_svc.outbox.close()
    await sync_svc.close_remote_client()
    worker.close()
