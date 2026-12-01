"""Standalone Phase 4 tests for special runners, Perfetto capture, chunked WAL sync, and cron scheduler."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from atp_device_engine import (
    AdbDriver,
    ArtifactRef,
    DesktopProtocolClient,
    InMemorySink,
    LocalWalHttpSink,
    LocalWalOutboxSink,
    RoundResult,
    RunSummary,
    build_perfetto_trace_config,
    capture_perfetto_trace,
    detect_perfetto_support,
    execute_fluency_test,
    execute_stability_test,
    execute_startup_test,
    parse_am_start_timing,
    parse_cpuinfo,
    parse_gfxinfo_framestats,
    parse_logcat_anr,
    parse_logcat_crash,
    parse_meminfo,
)
from desktop.gateway.config import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.scheduler import DesktopTaskScheduler, cron_matches
from desktop.gateway.sync import DesktopDeviceSyncService


class _FakePopen:
    def __init__(self, stdout_lines: list[bytes] | None = None, returncode: int = 0) -> None:
        self._stdout_lines = list(stdout_lines or [])
        self.returncode: int | None = None
        self._final_rc = returncode
        self.stdout = self._FakeStream(self._stdout_lines)

    class _FakeStream:
        def __init__(self, lines: list[bytes]) -> None:
            self._lines = list(lines)

        def readline(self) -> bytes:
            return self._lines.pop(0) if self._lines else b""

    def poll(self) -> int | None:
        return self.returncode

    def communicate(self, timeout: float | None = None) -> tuple[bytes, bytes]:
        self.returncode = self._final_rc
        return b"ok", b""

    def wait(self, timeout: float | None = None) -> int:
        self.returncode = self._final_rc
        return self._final_rc

    def terminate(self) -> None:
        self.returncode = 0

    def kill(self) -> None:
        self.returncode = -9


class _MockSpecialDriver(AdbDriver):
    def __init__(self, *, fastbot_lines: list[bytes] | None = None) -> None:
        super().__init__(adb_binary="adb")
        self.commands: list[tuple[str, ...]] = []
        self._round = 0
        self._fastbot_lines = fastbot_lines or [b":Sending Touch (ACTION_DOWN): 0:(500,500)\n"]

    def run(self, *args: str, timeout: int = 10) -> str | None:
        self.commands.append(args)
        joined = " ".join(args)
        if "get-state" in joined:
            return "device"
        if "resolve-activity" in joined:
            return "com.example.app/.MainActivity"
        if "gfxinfo" in joined and "framestats" in joined:
            return "Total frames: 120\nJanky frames: 2 (1.67%)\nHISTOGRAM: 16.0 ms=110 32.0 ms=10"
        if "logcat -d" in joined:
            return (
                "--------- beginning of crash\n"
                "Process: com.example.app\n"
                "java.lang.IllegalStateException: Boom\n"
                "  at com.example.app.Main.onClick(Main.kt:12)\n"
            )
        return ""

    def run_status(self, *args: str, timeout: int = 15) -> tuple[bool, str]:
        self.commands.append(args)
        joined = " ".join(args)
        if "getprop ro.build.version.sdk" in joined:
            return True, "33"
        if "which perfetto" in joined:
            return True, "/system/bin/perfetto"
        if "am start -W" in joined:
            self._round += 1
            return (
                True,
                f"Activity: com.example.app/.MainActivity\nLaunchState: COLD\nThisTime: {400 + self._round * 10}\nTotalTime: {400 + self._round * 10}\nWaitTime: {410 + self._round * 10}\n",
            )
        if "pull" in joined and ".perfetto-trace" in joined:
            dest = Path(args[-1])
            dest.write_bytes(b"PERFETTO-MOCK-TRACE-DATA" * 8)
            return True, "1 file pulled"
        return True, "ok"

    def popen(self, *args: str, **kwargs: Any) -> Any:
        self.commands.append(args)
        joined = " ".join(args)
        if "pull" in joined and ".perfetto-trace" in joined:
            dest = Path(args[-1])
            dest.write_bytes(b"PERFETTO-MOCK-TRACE-DATA" * 8)
            return _FakePopen()
        if "com.bytedance.fastbot.Monkey" in joined or "monkey" in joined:
            return _FakePopen(stdout_lines=self._fastbot_lines)
        return _FakePopen()


def test_special_parsers_and_perfetto_capture(tmp_path: Path):
    am = parse_am_start_timing("LaunchState: COLD\nTotalTime: 512\nWaitTime: 530\nThisTime: 498\n")
    assert am is not None and am["total_time_ms"] == 512 and am["launch_state"] == "COLD"
    assert parse_cpuinfo("+6.5% 1234 com.demo.app: 40%user + 10%kernel", "com.demo.app")["metric_value"] == 6.5
    assert parse_meminfo("  TOTAL PSS:   102400 KB", "com.demo.app")["metric_value"] == 100.0
    gfx = parse_gfxinfo_framestats("Total frames: 100\nJanky frames: 3\n16.0 ms=90 25.0 ms=10", "com.demo.app")
    assert gfx is not None and gfx["metric_value"] > 50 and gfx["extra"]["jank_count"] == 3
    assert (
        len(parse_logcat_crash("FATAL EXCEPTION: main\nProcess: p\njava.lang.RuntimeException: x\n at A.b(A.java:1)"))
        == 1
    )
    assert len(parse_logcat_anr("ANR in com.demo.app\nReason: keyDispatchingTimedOut")) == 1

    driver = _MockSpecialDriver()
    support = detect_perfetto_support(driver, "USB-1")
    assert support.available and support.frame_timeline_supported and support.sdk_int == 33
    pbtx = build_perfetto_trace_config("com.example.app", frame_timeline_supported=True, duration_ms=5000)
    assert "android.surfaceflinger.frametimeline" in pbtx
    trace_file, err = capture_perfetto_trace(
        driver,
        "USB-1",
        "com.example.app",
        run_id=88,
        duration_seconds=5,
        output_dir=tmp_path,
    )
    assert err is None and trace_file is not None and trace_file.is_file()


def test_startup_fluency_stability_runners_and_cancel(tmp_path: Path):
    driver = _MockSpecialDriver()
    sink = InMemorySink()

    startup_res = execute_startup_test(
        driver,
        "USB-1",
        run_id=11,
        package="com.example.app",
        startup_mode="cold",
        rounds=3,
        wait_after_launch_sec=0.01,
        sink=sink,
        output_dir=tmp_path / "startup",
    )
    assert startup_res.status == "completed"
    assert startup_res.summary["completed_rounds"] == 3
    assert startup_res.summary["avg_startup_ms"] == 420.0
    assert startup_res.summary["p95_startup_ms"] == 430.0
    assert len(sink.rounds) == 3
    assert any(a.artifact_type == "csv" for _, a in sink.artifacts)

    flu_sink = InMemorySink()
    flu_res = execute_fluency_test(
        driver,
        "USB-1",
        run_id=12,
        package="com.example.app",
        stages=[{"name": "首页滑动", "action": "swipe", "duration_seconds": 0.05}],
        enable_perfetto=True,
        perfetto_duration_seconds=5,
        sink=flu_sink,
        output_dir=tmp_path / "fluency",
    )
    assert flu_res.status == "completed"
    assert flu_res.summary["perfetto_captured"] is True
    assert any(a.artifact_type == "trace" for _, a in flu_sink.artifacts)

    stab_sink = InMemorySink()
    cancel_state = {"stop": False}

    def _cancel_after_launch() -> bool:
        return cancel_state["stop"]

    # Immediate cancel check triggers clean stop without crash
    cancel_state["stop"] = True
    stab_res = execute_stability_test(
        driver,
        "USB-1",
        run_id=13,
        package="com.example.app",
        duration_seconds=2.0,
        engine="fastbot",
        sink=stab_sink,
        cancel_check=_cancel_after_launch,
        output_dir=tmp_path / "stab",
    )
    assert stab_res.status == "stopped"
    assert stab_res.summary["engine"] == "fastbot"
    assert stab_res.summary["crash_count"] == 1
    assert any("com.bytedance.fastbot.Monkey" in " ".join(c) for c in driver.commands)


def test_local_wal_http_sink_resumable_chunks_and_offline_replay(tmp_path: Path):
    db_file = tmp_path / "wal.db"
    outbox = LocalWalOutboxSink(db_file)
    big_trace = tmp_path / "sample.perfetto-trace"
    payload_bytes = b"0123456789ABCDEF" * 160  # 2560 bytes -> 3 chunks at 1024B
    big_trace.write_bytes(payload_bytes)

    network_up = {"online": False}
    uploaded_chunks: dict[str, set[int]] = {}
    fail_chunk_once = {"chunk_1_failed": False}
    server_calls: list[tuple[str, str, dict[str, Any]]] = []

    def _request_fn(
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> Any:
        if not network_up["online"]:
            raise RuntimeError("offline")
        server_calls.append((method, path, dict(json_body or data or params or {})))
        if path == "/client-special":
            return {"id": 501, "task_id": json_body["task_id"], "status": "running"}  # type: ignore[index]
        if path.startswith("/client-special/") and "/artifacts/chunk/" in path and method == "GET":
            uid = path.rsplit("/", 1)[-1]
            return {"upload_id": uid, "uploaded_chunks": sorted(uploaded_chunks.get(uid, set()))}
        if path.endswith("/artifacts/chunk") and method == "POST":
            uid = str((data or {})["upload_id"])
            cidx = int((data or {})["chunk_index"])
            if cidx == 1 and not fail_chunk_once["chunk_1_failed"]:
                fail_chunk_once["chunk_1_failed"] = True
                raise RuntimeError("transient drop on chunk 1")
            uploaded_chunks.setdefault(uid, set()).add(cidx)
            return {"upload_id": uid, "chunk_index": cidx, "uploaded_chunks": sorted(uploaded_chunks[uid])}
        if path.endswith("/artifacts/complete") and method == "POST":
            return {
                "artifact_id": 9,
                "object_name": "mobile-special/trace.pb",
                "url": "/media/t",
                "file_size": len(payload_bytes),
                "artifact_type": "trace",
            }
        if path.endswith("/finish") and method == "POST":
            return {"id": 501, "status": "completed"}
        return {}

    proto = DesktopProtocolClient("desktop-wal-1", _request_fn)
    sink = LocalWalHttpSink(
        outbox,
        proto,
        sink_mode="special",
        chunk_threshold_bytes=1024,
        chunk_size_bytes=1024,
    )

    local_run = outbox.next_local_run_id()
    assert local_run == -1
    created_id = sink.create_special_run(local_run, task_id=77, device_serial="USB-WAL")
    assert created_id == -1
    sink.on_artifact(
        local_run,
        ArtifactRef(
            artifact_type="trace",
            local_path=str(big_trace),
            file_name="sample.perfetto-trace",
            size_bytes=len(payload_bytes),
            idempotency_key="art-trace-1",
            cleanup_after_sync=True,
        ),
    )
    sink.on_finish(
        local_run,
        RunSummary(
            status="completed",
            duration_ms=1200,
            summary={"avg_fps": 59.5},
            idempotency_key="fin-special-1",
        ),
    )
    assert outbox.pending_count() == 3
    assert big_trace.exists()

    # Reconnect pass 1: creates remote run 501, uploads chunk 0, fails on chunk 1 -> finish MUST stay blocked!
    network_up["online"] = True
    synced_1 = sink.flush_due(force=True)
    assert synced_1 == 1
    assert outbox.resolve_run_id(-1) == 501
    assert not any(p.endswith("/finish") for _, p, _ in server_calls)
    assert big_trace.exists()

    # Reconnect pass 2: skips already-uploaded chunk 0, uploads chunk 1 & 2, completes artifact, then finishes run 501!
    synced_2 = sink.flush_due(force=True)
    assert synced_2 == 2
    assert outbox.pending_count() == 0
    assert not big_trace.exists()
    chunk_posts = [(c["chunk_index"]) for m, p, c in server_calls if p.endswith("/artifacts/chunk") and m == "POST"]
    assert chunk_posts == ["0", "1", "1", "2"]
    assert any(p == "/client-special/501/finish" for _, p, _ in server_calls)
    outbox.close()


def test_desktop_task_scheduler_cron_matching_and_dedup(tmp_path: Path):
    assert cron_matches("30 14 * * 1-5", datetime(2026, 11, 30, 14, 30, tzinfo=timezone.utc)) is True  # Monday
    assert cron_matches("30 14 * * 1-5", datetime(2026, 11, 29, 14, 30, tzinfo=timezone.utc)) is False  # Sunday
    assert cron_matches("*/5 * * * *", datetime(2026, 11, 30, 10, 15, tzinfo=timezone.utc)) is True

    cfg = GatewayConfig(
        client_id="desktop-sched-1",
        machine_name="SCHED-PC",
        platform="darwin",
        server_url="",
        outbox_db_path=str(tmp_path / "sched_outbox.db"),
    )
    driver = _MockSpecialDriver()
    sync_svc = DesktopDeviceSyncService(cfg, driver=driver)
    sync_svc.local_serials = {"USB-SCHED-1"}
    worker = DesktopDispatchWorker(sync_svc)
    scheduler = DesktopTaskScheduler(worker)
    scheduler.cached_tasks = [
        {
            "task_id": 91,
            "name": "Cold Startup Cron",
            "project_id": 1,
            "task_type": "performance",
            "device_id": 5,
            "device_serial": "USB-SCHED-1",
            "app_package": "com.example.app",
            "cron_expression": "*/5 * * * *",
            "schedule_enabled": True,
            "config": {"test_mode": "startup", "startup_rounds": 2, "wait_after_launch_sec": 0.01},
        }
    ]

    tick_time = datetime(2026, 11, 30, 10, 15, tzinfo=timezone.utc)
    first = asyncio.run(scheduler.tick(now=tick_time))
    second = asyncio.run(scheduler.tick(now=tick_time))
    assert len(first) == 1 and first[0]["status"] == "completed"
    assert second == []  # Deduped within same minute
    assert sync_svc.outbox.pending_count() >= 2  # Offline run safely buffered into WAL
    sync_svc.outbox.close()
