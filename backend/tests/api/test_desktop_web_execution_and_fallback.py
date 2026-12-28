"""Standalone tests for desktop bundled Playwright Web execution and server fallback."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from tests.desktop_case_env import SyncBridge, desktop_env_fixture as desktop_env_fixture

from app.api.v1.cases import runs as cases_runs_api
from app.models.case import CaseType, RunStatus, StepResult, TestCase, TestRun
from app.models.dataset import TestDataset
from app.models.desktop_client import ClientDispatchJob, ClientDispatchJobStatus
from app.models.project import Module, Project
from app.models.execution_dispatch import ExecutionDispatch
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


@pytest.mark.parametrize("first", ["blank", "loading", "empty", "error", "upload", "ready"])
def test_local_navigation_persists_one_painted_frame(tmp_path, monkeypatch, web_screenshot_frames, first):
    blank, loading, painted = web_screenshot_frames
    captured, uploaded, ops = [], [], []

    def capture(_page, **kwargs):
        captured.append(kwargs)
        if len(captured) == 1:
            if first == "error":
                raise RuntimeError("frame replaced")
            if first == "empty":
                return b""
            if first == "blank":
                return blank
            if first == "loading":
                return loading
        return painted

    def upload(index, data):
        uploaded.append((index, data))
        if first == "upload" and len(uploaded) == 1:
            return None
        return "/step_0.png"

    monkeypatch.setattr(_FakePage, "screenshot", capture)
    sink = InMemorySink()
    summary = execute_web_lowcode_case(
        run_id=704,
        steps=[{"action": "goto", "params": {"url": "https://example.test/login"}}],
        config={},
        sink=sink,
        screenshot_uploader=upload,
        browsers_path=_make_fake_browsers_dir(tmp_path),
        playwright_factory=lambda: _FakeSyncPlaywrightCM(ops),
    )
    assert summary.status == "passed"
    assert [o[0] for o in ops].count("goto") == 1
    assert captured[0].get("timeout") is None  # 冷启动时首次截图沿用 Playwright 原超时
    if len(captured) > 1:
        assert 0 < captured[1]["timeout"] <= 2000
    assert len(captured) == (2 if first in {"blank", "loading", "empty", "error"} else 1)
    assert uploaded == [(0, painted)] * (2 if first == "upload" else 1)
    assert len(sink.steps) == 1 and sink.steps[0][1].screenshot_url == "/step_0.png"


@pytest.mark.parametrize("cancelled", [False, True])
def test_local_navigation_keeps_last_frame_unless_cancelled(tmp_path, monkeypatch, web_screenshot_frames, cancelled):
    from atp_device_engine import web_runner

    blank, _, _ = web_screenshot_frames
    captured, uploaded = [], []

    def capture(_page, **kwargs):
        captured.append(kwargs)
        return blank if len(captured) == 1 else b""

    monkeypatch.setattr(_FakePage, "screenshot", capture)
    monkeypatch.setattr(web_runner, "_NAVIGATION_RETRY_DELAYS", (0.001, 0.001))
    summary = execute_web_lowcode_case(
        run_id=705,
        steps=[{"action": "goto", "params": {"url": "https://example.test/solid"}}],
        config={},
        sink=InMemorySink(),
        screenshot_uploader=lambda idx, data: uploaded.append((idx, data)) or "/step_0.png",
        cancel_check=lambda: cancelled and bool(captured),
        browsers_path=_make_fake_browsers_dir(tmp_path),
        playwright_factory=lambda: _FakeSyncPlaywrightCM([]),
    )
    assert summary.status == ("cancelled" if cancelled else "passed")
    assert len(captured) == (1 if cancelled else 3)
    assert uploaded == ([] if cancelled else [(0, blank)])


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


@pytest.mark.parametrize(
    "config",
    [
        {"browser_matrix": [{"browser": "firefox"}]},
        {"parameterized_matrix": True},
        {"save_storage_state": "session"},
        {"use_storage_state": "session"},
        {"use_storage_state": "session", "_resolved_storage_state": []},
    ],
)
def test_local_web_runner_rejects_unsupported_config_before_launch(config):
    with pytest.raises(LocalWebUnavailableError):
        execute_web_lowcode_case(
            run_id=704,
            steps=[{"action": "click", "params": {"selector": "#button"}}],
            config=config,
            sink=InMemorySink(),
            playwright_factory=lambda: pytest.fail("unsupported configuration started a browser"),
        )


@pytest.mark.parametrize(
    "step, expected",
    [
        ({"action": "assert_text", "params": {"text": "   "}}, "文本断言不能为空"),
        ({"action": "screenshot"}, "截图生成或保存失败"),
    ],
)
def test_local_web_runner_rejects_noop_steps(tmp_path, step, expected):
    sink = InMemorySink()

    result = execute_web_lowcode_case(
        run_id=705,
        steps=[step],
        config={},
        sink=sink,
        screenshot_uploader=lambda *_: None,
        browsers_path=_make_fake_browsers_dir(tmp_path),
        playwright_factory=lambda: _FakeSyncPlaywrightCM([]),
    )

    assert result.status == "failed"
    assert sink.steps[0][1].error_message == expected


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

    monkeypatch.setattr(
        "app.services.execution_dispatch.record_dispatch",
        lambda db, *, run, extra_vars, **kw: server_enqueued.append((run.id, dict(extra_vars), kw["queue"])),
    )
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

    bridge = SyncBridge(app)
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
        transport=bridge,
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reported,steps,expected",
    [
        ("passed", [], "error"),
        ("passed", ["skipped", "skipped"], "skipped"),
        ("skipped", ["skipped"], "skipped"),
        ("passed", ["skipped", "passed"], "passed"),
        ("passed", ["failed"], "failed"),
    ],
)
async def test_desktop_finish_agrees_with_step_evidence(web_dispatch_env, reported, steps, expected):
    env = web_dispatch_env
    cid = "win-web-regression"
    async with AsyncClient(transport=ASGITransport(app=env["app"]), base_url="http://test") as client:
        await _register_web_desktop(client)
        case_id = env["web_case"].id
        trigger = await client.post(f"/api/v1/cases/{case_id}/run", json={"client_id": cid, "execution_target": "auto"})
        trigger.raise_for_status()
        rid = trigger.json()["id"]
        claim = await client.post("/api/v1/client-dispatch/claim", json={"client_id": cid})
        claim.raise_for_status()
        job = claim.json()
        if steps:
            res = await client.post(
                f"/api/v1/client-runs/{rid}/steps",
                json={
                    "client_id": cid,
                    "idempotency_key": "record",
                    "steps": [{"name": f"s{i}", "step_index": i, "status": status} for i, status in enumerate(steps)],
                },
            )
            res.raise_for_status()
        finish = await client.post(
            f"/api/v1/client-runs/{rid}/finish",
            json={
                "client_id": cid,
                "idempotency_key": "finish",
                "status": reported,
                "dispatch_job_id": job["id"],
                "lease_token": job["lease_token"],
            },
        )
        finish.raise_for_status()
        assert finish.json()["status"] == expected
        async with env["sessions"]() as db:
            run = await db.get(TestRun, rid)
            assert run.status.value == expected
            if expected == "skipped":
                assert run.result_summary["warning"] == "all_steps_skipped"


@pytest.mark.asyncio
async def test_current_asset_is_authoritative_for_desktop_and_worker(web_dispatch_env):
    from unittest.mock import AsyncMock, Mock
    from app.models.web_assets import WebElementAsset
    from app.services.desktop_dispatch import _prepare_web_client_config, ClientConflictError
    from app.worker.executors import web_lowcode_executor as worker
    from atp_device_engine import web_runner as desktop

    env = web_dispatch_env
    async with env["sessions"]() as db:
        project_id = env["project"].id
        case = await db.get(TestCase, env["web_case"].id)
        asset = WebElementAsset(
            project_id=project_id,
            name="active",
            version=3,
            locator={"strategy": "css", "value": "#new"},
            fallback_locators=[{"strategy": "css", "value": "#backup"}],
        )
        db.add(asset)
        await db.flush()
        old = {"element_asset_id": asset.id, "selector": "#old", "_asset_selectors": ["#old", "#retired"]}
        config = {"steps": [{"action": "click", "params": old}]}
        prepared = await _prepare_web_client_config(db, project_id, config)
        params = prepared["steps"][0]["params"]
        worker_params, _, error = await worker._resolve_element_asset(db, case, old)
        assert not error and params == worker_params
        assert params["selector"] == "#new" and params["element_asset_version"] == 3
        assert params["_asset_selectors"] == ["#new", "#backup"] and old["selector"] == "#old"
        page = Mock()
        page.click.side_effect = [TimeoutError("not visible"), None]
        result = desktop._execute_step_with_fallbacks(
            page, action="click", params=params, timeout_ms=50, cancel_check=None
        )
        assert result["success"] and result["data"]["fallback_locator_index"] == 1
        assert [c.args[0] for c in page.click.call_args_list] == ["#new", "#backup"]
        remote = AsyncMock()
        remote.click.side_effect = [TimeoutError("not visible"), None]
        assert (await worker._execute_step_with_asset_fallback(remote, "click", worker_params, 50))["success"]
        assert [c.args[0] for c in remote.click.call_args_list] == ["#new", "#backup"]
        page.reset_mock()
        unbound = desktop._execute_step_with_fallbacks(
            page, action="click", params=old, timeout_ms=50, cancel_check=None
        )
        assert not unbound["success"]
        page.click.assert_not_called()
        for bad_id in [True, 1.1, "oops", asset.id + 1000]:
            with pytest.raises(ClientConflictError, match="元素资产"):
                await _prepare_web_client_config(
                    db, project_id, {"steps": [{"action": "click", "params": {**old, "element_asset_id": bad_id}}]}
                )
        with pytest.raises(ClientConflictError, match="元素资产"):
            await _prepare_web_client_config(db, project_id + 99, config)
        asset.locator = {"strategy": "css", "value": ""}
        asset.fallback_locators = []
        await db.flush()
        with pytest.raises(ClientConflictError, match="定位器"):
            await _prepare_web_client_config(db, project_id, config)


async def _register_web_desktop(client):
    response = await client.post(
        "/api/v1/client-devices/register",
        json={
            "client_id": "win-web-regression",
            "machine_name": "WIN-WEB-LAB",
            "platform": "windows",
            "capabilities": ["web_playwright"],
            "devices": [],
        },
    )
    response.raise_for_status()


@pytest.mark.asyncio
@pytest.mark.parametrize("feature", ["browser_matrix", "dataset_id", "save_storage_state"])
async def test_web_dispatch_routes_server_only_features_to_worker(web_dispatch_env, monkeypatch, feature):
    case_id = web_dispatch_env["web_case"].id
    owner_id = web_dispatch_env["owner"].id
    project_id = web_dispatch_env["project"].id
    async with web_dispatch_env["sessions"]() as db:
        case = await db.get(TestCase, case_id)
        if feature == "dataset_id":
            dataset = TestDataset(name="Web dataset", project_id=project_id, creator_id=owner_id, rows=[{"USER": "a"}])
            db.add(dataset)
            await db.flush()
            case.dataset_id = dataset.id
            assert feature not in case.config
        else:
            value = [{"browser": "chromium"}, {"browser": "firefox"}] if feature == "browser_matrix" else "session"
            case.config = {**case.config, feature: value}
        await db.commit()

    enqueued = []
    monkeypatch.setattr(
        "app.services.execution_dispatch.record_dispatch", lambda db, *, run, **kw: enqueued.append(run.id)
    )
    transport = ASGITransport(app=web_dispatch_env["app"])
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _register_web_desktop(client)
        payload = {"client_id": "win-web-regression", "execution_target": "auto"}
        auto = await client.post(f"/api/v1/cases/{case_id}/run", json=payload)
        assert auto.status_code == 202
        assert auto.json()["result_summary"]["execution_target"] == "server"
        assert auto.json()["result_summary"]["fallback_reason"]
        assert enqueued == [auto.json()["id"]]

        payload["execution_target"] = "client"
        local = await client.post(f"/api/v1/cases/{case_id}/run", json=payload)
        assert local.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("late_action", ["unclaimed", "finish", "fallback", "recover"])
async def test_stop_desktop_web_propagates_and_preserves_cancelled(web_dispatch_env, monkeypatch, late_action):
    from app.services import execution_routing

    redis_signals = []
    monkeypatch.setattr(cases_runs_api, "request_cancel", redis_signals.append)
    monkeypatch.setattr(
        execution_routing, "enqueue_case_run", lambda *_a, **_kw: pytest.fail("cancelled run enqueued again")
    )
    transport = ASGITransport(app=web_dispatch_env["app"])
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _register_web_desktop(client)
        case_id = web_dispatch_env["web_case"].id
        client_id = "win-web-regression"
        trigger = await client.post(
            f"/api/v1/cases/{case_id}/run", json={"client_id": client_id, "execution_target": "auto"}
        )
        assert trigger.status_code == 202
        run_id = trigger.json()["id"]
        claim_payload = {"client_id": client_id, "supported_job_types": ["web_case_run"]}
        if late_action != "unclaimed":
            claim = await client.post("/api/v1/client-dispatch/claim", json=claim_payload)
            claim.raise_for_status()
            job = claim.json()
            async with web_dispatch_env["sessions"]() as db:
                run = await db.get(TestRun, run_id)
                run.status = RunStatus.running
                await db.commit()

        stopped = await client.post(f"/api/v1/runs/{run_id}/stop")
        stopped.raise_for_status()
        assert redis_signals == [run_id]
        if late_action == "unclaimed":
            assert stopped.json()["status"] == "cancelled"
            unclaimed = await client.post("/api/v1/client-dispatch/claim", json=claim_payload)
            assert unclaimed.json() is None
        else:
            assert stopped.json()["status"] == "running"
            job_path = f"/api/v1/client-dispatch/{job['id']}"
            lease = {"client_id": client_id, "lease_token": job["lease_token"]}
            progress = await client.post(f"{job_path}/progress", json=lease)
            progress.raise_for_status()
            assert progress.json()["cancel_requested"] is True
            if late_action == "finish":
                finished = await client.post(
                    f"/api/v1/client-runs/{run_id}/finish",
                    json={**lease, "dispatch_job_id": job["id"], "idempotency_key": "late-finish", "status": "passed"},
                )
                finished.raise_for_status()
                assert finished.json()["status"] == "cancelled"
            elif late_action == "recover":
                recovered = await client.post(
                    f"{job_path}/recover",
                    json={"client_id": client_id, "idempotency_key": "late-recover", "final_status": "completed"},
                )
                recovered.raise_for_status()
                assert recovered.json()["status"] == "cancelled"
            else:
                fallback = await client.post(f"{job_path}/fallback-server", json={**lease, "reason": "browser offline"})
                fallback.raise_for_status()
                assert fallback.json()["fallback_status"] == "cancelled"

    async with web_dispatch_env["sessions"]() as db:
        run = await db.get(TestRun, run_id)
        dispatch = (
            await db.execute(select(ClientDispatchJob).where(ClientDispatchJob.target_run_id == run_id))
        ).scalar_one()
        assert run.status == RunStatus.cancelled
        assert dispatch.status == ClientDispatchJobStatus.cancelled.value
        assert dispatch.cancel_requested is True


@pytest.mark.asyncio
async def test_run_history_filters_type_module_and_case_keyword_before_pagination(web_dispatch_env):
    owner = web_dispatch_env["owner"]
    project = web_dispatch_env["project"]
    module_id = web_dispatch_env["web_case"].module_id
    async with web_dispatch_env["sessions"]() as db:
        hidden_project = Project(name="Hidden history", description="", owner_id=owner.id)
        db.add(hidden_project)
        await db.flush()
        other_module = Module(name="Other visible", project_id=project.id)
        hidden_module = Module(name="No access", project_id=hidden_project.id)
        db.add_all([other_module, hidden_module])
        await db.flush()
        cases = [
            ("needle title", "unrelated", "HIS-1", CaseType.web, module_id),
            ("unrelated", "needle summary", "HIS-2", CaseType.web, module_id),
            ("unrelated", "unrelated", "HIS-NEEDLE-3", CaseType.web, module_id),
            ("no match", "unrelated", "HIS-4", CaseType.web, module_id),
            ("needle title", "unrelated", "HIS-5", CaseType.api, module_id),
            ("needle title", "unrelated", "HIS-6", CaseType.web, other_module.id),
            ("needle title", "unrelated", "HIS-7", CaseType.web, hidden_module.id),
        ]
        created = datetime(2026, 11, 1, tzinfo=timezone.utc)
        ids = []
        for name, summary, case_code, case_type, case_module_id in cases:
            case = TestCase(
                name=name,
                summary=summary,
                case_code=case_code,
                case_type=case_type,
                module_id=case_module_id,
                creator_id=owner.id,
            )
            db.add(case)
            await db.flush()
            run = TestRun(case_id=case.id, triggered_by=owner.id, status=RunStatus.passed, created_at=created)
            db.add(run)
            await db.flush()
            ids.append(run.id)
        hidden_module_id = hidden_module.id
        await db.commit()

    transport = ASGITransport(app=web_dispatch_env["app"])
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        params = {"case_type": "web", "module_id": module_id, "keyword": "  NEEDLE  ", "page_size": 2}
        first = await client.get("/api/v1/runs", params=params)
        first.raise_for_status()
        assert first.json()["total"] == 3
        assert [item["id"] for item in first.json()["items"]] == ids[:3][::-1][:2]

        params["cursor"] = cases_runs_api._encode_cursor(datetime(2026, 12, 1, tzinfo=timezone.utc), 0)
        params["limit"] = 2
        keyset = await client.get("/api/v1/runs", params=params)
        keyset.raise_for_status()
        assert keyset.json()["has_more"] is True
        assert [item["id"] for item in keyset.json()["items"]] == ids[:3][::-1][:2]

        hidden = await client.get("/api/v1/runs", params={"module_id": hidden_module_id, "keyword": "needle"})
        hidden.raise_for_status()
        assert hidden.json()["total"] == 0


def test_web_client_rejects_visual_element_and_page_object_for_local_fallback(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from app.services.execution_routing import web_case_client_incompatibility_reason

    for action in ("assert_visual_element", "page_object"):
        reason = web_case_client_incompatibility_reason(
            SimpleNamespace(config={"browser": "chromium", "steps": [{"action": action, "params": {}}]})
        )
        assert reason is not None and action in reason

    sink = InMemorySink()
    with pytest.raises(LocalWebUnavailableError, match="assert_visual_element"):
        execute_web_lowcode_case(
            run_id=709,
            steps=[{"action": "assert_visual_element", "params": {"expected_text": "确定"}}],
            config={},
            sink=sink,
            browsers_path=_make_fake_browsers_dir(tmp_path),
            playwright_factory=lambda: _FakeSyncPlaywrightCM([]),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["success", "rollback", "terminal", "executed"])
async def test_web_fallback_transfers_ownership_once(web_dispatch_env, monkeypatch, scenario):
    from app.services import execution_dispatch
    from app.services import execution_routing

    monkeypatch.setattr(execution_routing, "enqueue_case_run", lambda *_a, **_kw: pytest.fail("direct publish"))
    sessions = web_dispatch_env["sessions"]
    async with AsyncClient(transport=ASGITransport(app=web_dispatch_env["app"]), base_url="http://test") as client:
        await _register_web_desktop(client)
        cid = "win-web-regression"
        response = await client.post(
            f"/api/v1/cases/{web_dispatch_env['web_case'].id}/run",
            json={"client_id": cid, "execution_target": "auto", "extra_vars": {"marker": "private-variable"}},
        )
        response.raise_for_status()
        rid = response.json()["id"]
        result = await client.post(
            "/api/v1/client-dispatch/claim", json={"client_id": cid, "supported_job_types": ["web_case_run"]}
        )
        result.raise_for_status()
        job = result.json()
        jid = job["id"]
        url = f"/api/v1/client-dispatch/{jid}/fallback-server"
        lease = {"client_id": cid, "lease_token": job["lease_token"]}
        payload = {**lease, "reason": "browser offline"}
        if scenario == "terminal":
            async with sessions.begin() as db:
                (await db.get(TestRun, rid)).status = RunStatus.error
            assert (await client.post(url, json=payload)).status_code == 409
        elif scenario == "executed":
            step = {"step_index": 0, "name": "already executed", "status": "passed"}
            saved_step = await client.post(
                f"/api/v1/client-runs/{rid}/steps",
                json={"client_id": cid, "idempotency_key": "first-step", "steps": [step]},
            )
            saved_step.raise_for_status()
            assert (await client.post(url, json=payload)).status_code == 409
        elif scenario == "rollback":

            def fail(*args, **kwargs):
                raise RuntimeError("intent failed")

            monkeypatch.setattr(execution_dispatch, "record_dispatch", fail)
            with pytest.raises(RuntimeError, match="intent failed"):
                await client.post(url, json=payload)
        else:
            result = await client.post(url, json=payload)
            result.raise_for_status()
            assert result.json()["fallback_status"] == "requeued_to_server"
            assert (await client.post(url, json=payload)).status_code == 409
            finish = {**lease, "dispatch_job_id": jid, "idempotency_key": "late-client", "status": "passed"}
            assert (await client.post(f"/api/v1/client-runs/{rid}/finish", json=finish)).status_code == 409
            steps = {
                "client_id": cid,
                "idempotency_key": "late-steps",
                "steps": [{"step_index": 0, "name": "late", "status": "passed"}],
            }
            assert (await client.post(f"/api/v1/client-runs/{rid}/steps", json=steps)).status_code == 409
            assert (await client.post(f"/api/v1/client-dispatch/{jid}/progress", json=lease)).status_code == 409
    async with sessions() as db:
        run = await db.get(TestRun, rid)
        saved = await db.get(ClientDispatchJob, jid)
        intents = (await db.scalars(select(ExecutionDispatch).where(ExecutionDispatch.run_id == rid))).all()
        if scenario == "success":
            assert len(intents) == 1
            assert intents[0].run_identity == run.identity_token and intents[0].task_name == "run_test_case"
            assert "private-variable" not in intents[0].args_ciphertext
            assert saved.status == "cancelled" and run.status == RunStatus.pending
            assert run.result_summary["execution_target"] == "server"
            assert not await db.scalar(select(StepResult.id).where(StepResult.run_id == rid))
        else:
            assert not intents and saved.status == "claimed" and run.result_summary["execution_target"] == "client"
            assert run.status == (RunStatus.error if scenario == "terminal" else RunStatus.running)
            if scenario == "executed":
                assert await db.scalar(select(StepResult.name).where(StepResult.run_id == rid)) == "already executed"


@pytest.mark.asyncio
async def test_web_desktop_stop_then_finish_and_scrubs_terminal_payload(web_dispatch_env):
    sessions = web_dispatch_env["sessions"]
    async with AsyncClient(transport=ASGITransport(app=web_dispatch_env["app"]), base_url="http://test") as client:
        await _register_web_desktop(client)
        cid = "win-web-regression"
        resp = await client.post(
            f"/api/v1/cases/{web_dispatch_env['web_case'].id}/run",
            json={"client_id": cid, "execution_target": "auto", "extra_vars": {"secret_token": "top-secret"}},
        )
        resp.raise_for_status()
        rid = resp.json()["id"]

        claim = await client.post(
            "/api/v1/client-dispatch/claim", json={"client_id": cid, "supported_job_types": ["web_case_run"]}
        )
        claim.raise_for_status()
        job = claim.json()
        assert job["payload"]["extra_vars"]["secret_token"] == "top-secret"
        assert "_sealed_context" not in job["payload"]
        async with sessions() as db:
            stored = (await db.get(ClientDispatchJob, job["id"])).payload_json
            assert "_sealed_context" in stored and "top-secret" not in str(stored)

        stop_resp = await client.post(f"/api/v1/runs/{rid}/stop")
        stop_resp.raise_for_status()

        finish_resp = await client.post(
            f"/api/v1/client-runs/{rid}/finish",
            json={
                "client_id": cid,
                "dispatch_job_id": job["id"],
                "lease_token": job["lease_token"],
                "idempotency_key": "finish-after-stop",
                "status": "failed",
            },
        )
        finish_resp.raise_for_status()
        assert finish_resp.json()["status"] == "cancelled"

        # 已终结的取消任务不得再次通过 fallback 篡改，且 cancel 响应不含明文敏感变量。
        fb_resp = await client.post(
            f"/api/v1/client-dispatch/{job['id']}/fallback-server",
            json={"client_id": cid, "lease_token": job["lease_token"], "reason": "late fallback"},
        )
        assert fb_resp.status_code == 409

        cancel_resp = await client.post(f"/api/v1/client-dispatch/{job['id']}/cancel")
        cancel_resp.raise_for_status()
        assert "extra_vars" not in cancel_resp.json()["payload"]

    async with sessions() as db:
        saved_job = await db.get(ClientDispatchJob, job["id"])
        assert saved_job.status == "cancelled"
        assert "extra_vars" not in (saved_job.payload_json or {})


@pytest.mark.parametrize("kind", ["ios_case_run", "case_run"])
def test_mobile_job_omits_api_credentials_and_seals_variables(kind):
    from app.services.desktop_common import open_job_payload, scrub_job_payload_secrets, seal_job_payload

    raw = {
        "extra_vars": {
            "token": "private-value",
            "_env_auth_headers": {"Authorization": "secret"},
            "_env_auth_cookies": {"sid": "session"},
        }
    }
    sealed = seal_job_payload(raw, kind)
    assert "private-value" not in str(sealed)
    assert open_job_payload(ClientDispatchJob(payload_json=sealed)) == {"extra_vars": {"token": "private-value"}}
    assert scrub_job_payload_secrets(sealed) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["expired", "wrong_project", "wrong_job", "wrong_client", "server"])
async def test_desktop_claim_and_expiry_only_update_bound_run(web_dispatch_env, scenario):
    from datetime import timedelta
    from app.services.desktop_devices import reconcile_desktop_clients_and_jobs

    sessions = web_dispatch_env["sessions"]
    async with AsyncClient(transport=ASGITransport(app=web_dispatch_env["app"]), base_url="http://test") as client:
        await _register_web_desktop(client)
        cid = "win-web-regression"
        resp = await client.post(
            f"/api/v1/cases/{web_dispatch_env['web_case'].id}/run", json={"client_id": cid, "execution_target": "auto"}
        )
        resp.raise_for_status()
        rid = resp.json()["id"]
        forged = await client.post(
            "/api/v1/client-dispatch/jobs",
            json={
                "job_type": "web_case_run",
                "client_id": cid,
                "target_run_id": rid,
                "project_id": web_dispatch_env["project"].id,
                "payload": {},
            },
        )
        assert forged.status_code == 409
        async with sessions() as db:
            run = await db.get(TestRun, rid)
            job = await db.get(ClientDispatchJob, run.result_summary["dispatch_job_id"])
            if scenario == "wrong_project":
                job.project_id += 1
            if scenario == "wrong_job":
                run.result_summary = {**run.result_summary, "dispatch_job_id": job.id + 1}
            if scenario == "wrong_client":
                run.result_summary = {**run.result_summary, "client_id": "another"}
            if scenario == "server":
                run.result_summary = {**run.result_summary, "execution_target": "server"}
            await db.commit()
        claim = await client.post("/api/v1/client-dispatch/claim", json={"client_id": cid})
        claim.raise_for_status()
        async with sessions() as db:
            run = await db.get(TestRun, rid)
            if scenario != "expired":
                assert claim.json() is None and run.status == RunStatus.pending
                return
            assert run.status == RunStatus.running
            stats = await reconcile_desktop_clients_and_jobs(db, now=datetime.now(timezone.utc) + timedelta(hours=1))
            assert stats["expired_jobs"] == 1
            await db.refresh(run)
            assert run.status == RunStatus.error and "expired" in run.error_message


@pytest.mark.parametrize(
    ("uploaded", "expected"),
    [(None, None), ("", None), ("  ", None), (True, None), ({"error": "no upload"}, None), ("  /a.png  ", "/a.png")],
)
def test_web_manual_screenshot_requires_an_uploaded_address(tmp_path, monkeypatch, uploaded, expected):
    monkeypatch.setattr(
        "atp_device_engine.web_runner.importlib.util.find_spec", lambda name: object() if name == "playwright" else None
    )
    sink = InMemorySink()
    summary = execute_web_lowcode_case(
        run_id=42,
        steps=[{"action": "screenshot", "params": {}}],
        config={"browser": "chromium", "headless": True},
        sink=sink,
        screenshot_uploader=lambda *_: uploaded,
        browsers_path=_make_fake_browsers_dir(tmp_path),
        playwright_factory=lambda: _FakeSyncPlaywrightCM([]),
    )
    step = sink.steps[0][1]
    assert step.screenshot_url == expected
    assert summary.status == step.status == ("passed" if expected else "failed")
