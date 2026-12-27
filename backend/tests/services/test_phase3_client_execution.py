"""Standalone tests for Phase 3 lowcode_runner, LocalWalHttpSink, and DesktopDispatchWorker."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from atp_device_engine import (
    AdbDriver,
    DesktopProtocolClient,
    DeviceInfo,
    InMemorySink,
    LocalWalHttpSink,
    LocalWalOutboxSink,
    execute_lowcode_case,
)
from desktop.gateway.config import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.sync import DesktopDeviceSyncService

SAMPLE_UI_XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node index="0" text="登录" resource-id="com.app:id/btn_login" class="android.widget.Button" bounds="[100,400][300,500]" visible-to-user="true" />
</hierarchy>
"""


class FakeExecAdbDriver(AdbDriver):
    def __init__(self) -> None:
        super().__init__(adb_binary="/usr/bin/adb")
        self.calls: list[tuple[str, ...]] = []

    def scan_devices(self) -> list[DeviceInfo]:
        return [DeviceInfo(serial="USB-EXEC-01", status="device", model="Pixel")]

    def run(self, *args: str, timeout: int = 10) -> str | None:
        self.calls.append(args)
        joined = " ".join(args)
        if "uiautomator dump" in joined:
            return "dumped"
        if "cat /sdcard/atp-ui-hierarchy.xml" in joined:
            return SAMPLE_UI_XML
        return "ok"

    def run_bytes(self, *args: str, timeout: int = 10) -> bytes | None:
        self.calls.append(args)
        if "screencap" in args:
            return b"\x89PNG\r\n\x1a\nFAKE_STEP_PNG"
        return b""


def test_lowcode_runner_and_local_wal_http_sink_reconnect_flush(tmp_path: Path) -> None:
    driver = FakeExecAdbDriver()
    sink = InMemorySink()

    steps = [
        {"action": "click", "name": "点击登录", "params": {"text": "登录"}},
        {"action": "input", "name": "输入账号", "params": {"text": "user-{{DEVICE_SERIAL}}"}},
        {"action": "assert_text", "name": "校验页面", "params": {"text": "登录"}},
    ]
    summary = execute_lowcode_case(
        driver,
        serial="USB-EXEC-01",
        run_id=501,
        steps=steps,
        sink=sink,
        screenshot_uploader=lambda idx, raw: f"/api/v1/storage/media/screenshots/runs/501/step_{idx}.png",
    )
    assert summary.status == "passed"
    assert len(sink.steps) == 3
    assert sink.steps[0][1].screenshot_url == "/api/v1/storage/media/screenshots/runs/501/step_0.png"
    assert any("input" in c and "user-USB-EXEC-01" in c for c in driver.calls)

    # Simulate offline WAL write followed by online flush_due()
    outbox = LocalWalOutboxSink(tmp_path / "wal.db")
    delivered: list[str] = []
    online = {"flag": False}

    def _req(method: str, path: str, *, json_body=None, params=None):
        if not online["flag"]:
            raise RuntimeError("network offline")
        delivered.append(path)
        return {"ok": True}

    proto = DesktopProtocolClient("desktop-w1", _req)
    wal_sink = LocalWalHttpSink(outbox, proto, dispatch_job_id=77, lease_token="lease-77")
    summary2 = execute_lowcode_case(
        driver,
        serial="USB-EXEC-01",
        run_id=502,
        steps=[{"action": "screenshot", "name": "截图"}],
        screenshot_uploader=lambda idx, raw: f"/api/v1/storage/media/screenshots/runs/502/step_{idx}.png",
        sink=wal_sink,
    )
    assert summary2.status == "passed"
    assert outbox.pending_count() == 2  # 1 step + 1 finish preserved in WAL

    online["flag"] = True
    flushed = wal_sink.flush_due(force=True)
    assert flushed == 2
    assert outbox.pending_count() == 0
    assert delivered == ["/client-runs/502/steps", "/client-runs/502/finish"]


def test_lowcode_runner_collaborative_cancel_during_wait() -> None:
    driver = FakeExecAdbDriver()
    sink = InMemorySink()
    checks = {"n": 0}

    def _cancel_check() -> bool:
        checks["n"] += 1
        return checks["n"] >= 3

    summary = execute_lowcode_case(
        driver,
        serial="USB-EXEC-01",
        run_id=601,
        steps=[
            {"action": "wait", "name": "长等待", "params": {"ms": 1500}},
            {"action": "screenshot", "name": "后续步骤"},
        ],
        sink=sink,
        cancel_check=_cancel_check,
    )
    assert summary.status == "cancelled"
    assert [s[1].status for s in sink.steps] == ["cancelled", "skipped"]


def test_desktop_dispatch_worker_claims_uploads_screenshot_and_finishes(tmp_path: Path) -> None:
    seen_calls: list[tuple[str, str]] = []
    finished_payload: dict[str, object] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_calls.append((request.method, request.url.path))
        if request.url.path == "/api/v1/client-devices/register":
            return httpx.Response(200, json={"node": {"owner_id": 9}})
        if request.url.path == "/api/v1/client-dispatch/claim":
            return httpx.Response(
                200,
                json={
                    "id": 91,
                    "job_type": "case_run",
                    "project_id": 7,
                    "target_run_id": 3001,
                    "target_client_id": "desktop-exec-1",
                    "device_id": 12,
                    "device_serial": "USB-EXEC-01",
                    "lease_token": "lease-91",
                    "payload": {
                        "run_id": 3001,
                        "case_id": 55,
                        "config": {"steps": [{"action": "click", "name": "点击登录", "params": {"text": "登录"}}]},
                        "extra_vars": {},
                    },
                },
            )
        if request.url.path == "/api/v1/client-dispatch/91/progress":
            return httpx.Response(200, json={"job_id": 91, "status": "running", "cancel_requested": False})
        if request.url.path == "/api/v1/client-runs/3001/steps/0/screenshot":
            return httpx.Response(
                200,
                json={
                    "object_name": "screenshots/runs/3001/step_0.png",
                    "url": "/api/v1/storage/media/screenshots/runs/3001/step_0.png",
                    "file_name": "step_0.png",
                    "file_size": 16,
                },
            )
        if request.url.path == "/api/v1/client-runs/3001/steps":
            return httpx.Response(200, json={"run_id": 3001, "upserted": 1, "deduplicated": False})
        if request.url.path == "/api/v1/client-runs/3001/finish":
            finished_payload["url"] = request.url.path
            return httpx.Response(200, json={"id": 3001, "case_id": 55, "status": "passed", "deduplicated": False})
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-exec-1",
        machine_name="QA-MAC",
        platform="darwin",
        server_url="https://atp.example.com",
        local_token="tok",
        config_path=tmp_path / "config.json",
        outbox_db_path=tmp_path / "outbox.db",
        frontend_dist_dir=tmp_path,
    )
    sync_service = DesktopDeviceSyncService(
        cfg,
        driver=FakeExecAdbDriver(),
        remote_transport=httpx.MockTransport(_handler),
    )
    sync_service._auth_header = "Bearer fake-jwt"
    worker = DesktopDispatchWorker(sync_service, progress_interval_sec=5.0)

    assert asyncio.run(worker.poll_and_execute_once()) == {"claimed": False, "reason": "unregistered"}
    assert not seen_calls
    asyncio.run(sync_service.sync_once())
    result = asyncio.run(worker.poll_and_execute_once())
    assert result == {"claimed": True, "job_id": 91, "run_id": 3001, "status": "passed"}
    assert ("POST", "/api/v1/client-runs/3001/steps/0/screenshot") in seen_calls
    assert ("POST", "/api/v1/client-runs/3001/steps") in seen_calls
    assert finished_payload.get("url") == "/api/v1/client-runs/3001/finish"


def test_wal_sink_drops_progress_from_outbox_clears_legacy_progress_and_dead_letters(tmp_path: Path) -> None:
    from atp_device_engine.sink import _MAX_RETRY_ATTEMPTS

    outbox = LocalWalOutboxSink(tmp_path / "wal_dead_letter.db")
    delivered: list[str] = []

    class _Http400Error(RuntimeError):
        def __init__(self, status_code: int):
            super().__init__(f"HTTP {status_code}")
            self.status_code = status_code

    def _failing_req(_method: str, path: str, **_kwargs):
        if "progress" in path:
            raise RuntimeError("transient network drop")
        delivered.append(path)
        return {"ok": True}

    proto = DesktopProtocolClient("desktop-wal-2", _failing_req)
    sink = LocalWalHttpSink(outbox, proto, dispatch_job_id=88, lease_token="lease-88")

    # 1. Failed on_progress does NOT enqueue into persistent WAL outbox
    sink.on_progress(88, {"phase": "running", "idempotency_key": "prog-ephemeral"})
    assert outbox.pending_count() == 0

    # 2. Seed 55 legacy progress rows without lease_token + 1 real step + 1 finish
    for i in range(55):
        outbox.enqueue("progress", 88, f"legacy-prog-{i}", {"phase": "running"})
    outbox.enqueue(
        "step",
        701,
        "step:701:0",
        {"step_index": 0, "name": "s0", "status": "passed", "duration_ms": 5},
    )
    outbox.enqueue("finish", 701, "finish:701:passed", {"status": "passed", "duration_ms": 10})

    replay_sink = LocalWalHttpSink(outbox, DesktopProtocolClient("desktop-wal-2", _failing_req))
    # First batch clears 50 legacy progress rows; second batch clears remaining 5 + flushes step & finish
    replay_sink.flush_due(limit=50, force=True)
    replay_sink.flush_due(limit=50, force=True)
    assert outbox.pending_count() == 0
    assert delivered == ["/client-runs/701/steps", "/client-runs/701/finish"]

    # 3. Non-retryable 400 immediately transitions to dead_letter; transient fails dead-letter at cap
    outbox.enqueue("round", 702, "round-400", {"round_index": 0, "status": "failed", "dispatch_job_id": 88})

    def _req_400(_method: str, _path: str, **_kwargs):
        raise _Http400Error(400)

    sink_400 = LocalWalHttpSink(outbox, DesktopProtocolClient("desktop-wal-2", _req_400), dispatch_job_id=88)
    sink_400.flush_due(force=True)
    assert outbox.pending_count() == 0

    outbox.enqueue("round", 703, "round-transient", {"round_index": 0, "status": "failed", "dispatch_job_id": 88})
    for _ in range(_MAX_RETRY_ATTEMPTS):
        outbox.mark_failed("round-transient", "timeout")
    assert outbox.pending_count() == 0


def test_gateway_only_accepts_text_screenshot_url_in_success_response(tmp_path: Path) -> None:
    responses = [
        (200, True, None),
        (200, {"error": "unavailable"}, None),
        (200, "   ", None),
        (302, "/login", None),
        (503, "/error", None),
        (201, " /media/a.png ", "/media/a.png"),
    ]
    cfg = GatewayConfig(
        client_id="desktop-upload",
        machine_name="QA",
        platform="windows",
        server_url="https://atp.example.com",
        config_path=tmp_path / "config.json",
        outbox_db_path=tmp_path / "outbox.db",
        frontend_dist_dir=tmp_path,
    )

    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/client-runs/42/steps/0/screenshot"
        return httpx.Response(status, json={"url": value})

    service = DesktopDeviceSyncService(cfg, driver=FakeExecAdbDriver(), remote_transport=httpx.MockTransport(reply))
    worker = DesktopDispatchWorker(service)
    try:
        for status, value, expected in responses:
            assert worker._upload_step_screenshot(42, 0, b"png") == expected
    finally:
        worker.close()
