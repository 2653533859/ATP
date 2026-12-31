"""A terminal delivery must never overtake the desktop lease heartbeat."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from atp_device_engine import LocalWebUnavailableError, RunSummary
from desktop.gateway import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.sync import DesktopDeviceSyncService


@pytest.fixture
def dispatch(tmp_path):
    def build(handler):
        cfg = GatewayConfig(
            client_id="heartbeat-test",
            machine_name="test",
            platform="win32",
            server_url="http://test",
            local_token="local",
            config_path=tmp_path / "cfg.json",
            outbox_db_path=tmp_path / "wal.db",
        )
        service = DesktopDeviceSyncService(cfg, remote_transport=httpx.MockTransport(handler))
        service._session_cookies = {"atp_access_token": "test"}
        worker = DesktopDispatchWorker(service, progress_interval_sec=0.2)
        workers.append(worker)
        return worker

    workers = []
    yield build
    for worker in workers:
        worker.close()
        worker.sync_service.outbox.close()


def _job(kind="web_case_run"):
    return {"id": 14, "project_id": 1, "target_run_id": 574, "job_type": kind, "lease_token": "lease-14"}


@pytest.mark.parametrize("outcome", ["passed", "failed", "fallback_to_server", "special"])
def test_terminal_delivery_waits_for_inflight_heartbeat(dispatch, monkeypatch, outcome):
    inflight = threading.Event()
    release = threading.Event()
    finishing = threading.Event()
    terminal = threading.Event()
    events = []

    def remote(request):
        if request.url.path.endswith("/progress"):
            if threading.current_thread().name == "DesktopJobWatch-14":
                inflight.set()
                if not release.wait(5):
                    events.append("timeout")
                events.append("heartbeat returned")
            else:
                events.append("initial")
            return httpx.Response(200, json={"cancel_requested": False})
        events.append(request.url.path.rsplit("/", 1)[1])
        terminal.set()
        return httpx.Response(200, json={})

    worker = dispatch(remote)

    def execute(*, run_id, sink, **kwargs):
        assert inflight.wait(4)
        finishing.set()
        if outcome == "fallback_to_server":
            raise LocalWebUnavailableError("no browser")
        if outcome == "failed":
            raise RuntimeError("runner exception")
        summary = RunSummary(status="passed", duration_ms=10)
        sink.on_finish(run_id, summary)
        return summary

    monkeypatch.setattr("desktop.gateway.dispatcher.execute_web_lowcode_case", execute)
    monkeypatch.setattr(worker, "_run_special_executor_sync", execute)
    job = _job("mobile_special" if outcome == "special" else "web_case_run")
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(worker._execute_claimed_job_sync, job)
        try:
            assert finishing.wait(5)
            assert not terminal.wait(0.1), "finish/fallback raced a still pending progress request"
        finally:
            release.set()
        assert result.result(timeout=5)["status"] == ("passed" if outcome == "special" else outcome)
    assert events == [
        "initial",
        "heartbeat returned",
        "fallback-server" if outcome == "fallback_to_server" else "finish",
    ]
    assert worker.active_job_id is None
    assert not any(t.name == "DesktopJobWatch-14" for t in threading.enumerate())


def test_only_one_initial_progress_and_no_heartbeat_during_finish(dispatch, monkeypatch):
    requests = []
    late = threading.Event()

    def remote(request):
        action = request.url.path.rsplit("/", 1)[1]
        requests.append(action)
        if action == "progress":
            if "finish" in requests:
                late.set()
                return httpx.Response(409)
            return httpx.Response(200, json={"cancel_requested": True})
        late.wait(0.45)
        return httpx.Response(200, json={})

    def execute(*, cancel_check, run_id, sink, **kwargs):
        summary = RunSummary(status="cancelled" if cancel_check() else "passed", duration_ms=0)
        sink.on_finish(run_id, summary)
        return summary

    monkeypatch.setattr("desktop.gateway.dispatcher.execute_web_lowcode_case", execute)
    assert dispatch(remote)._execute_claimed_job_sync(_job())["status"] == "cancelled"
    assert requests == ["progress", "finish"]


def test_transient_heartbeat_failure_does_not_disable_cancel(dispatch, monkeypatch):
    seen = []
    cancelled = threading.Event()

    def remote(request):
        action = request.url.path.rsplit("/", 1)[1]
        seen.append(action)
        if len(seen) == 1:
            raise httpx.ReadTimeout("first request lost")
        return httpx.Response(200, json={"cancel_requested": True})

    def execute(*, cancel_check, run_id, sink, **kwargs):
        for _ in range(100):
            if cancel_check():
                cancelled.set()
                break
            cancelled.wait(0.02)
        summary = RunSummary(status="cancelled" if cancelled.is_set() else "passed", duration_ms=250)
        sink.on_finish(run_id, summary)
        return summary

    monkeypatch.setattr("desktop.gateway.dispatcher.execute_web_lowcode_case", execute)
    assert dispatch(remote)._execute_claimed_job_sync(_job())["status"] == "cancelled"
    assert seen == ["progress", "progress", "finish"]
