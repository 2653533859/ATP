"""Unit tests for the standalone zero-backend-dependency atp_device_engine package."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

from atp_device_engine import (
    ArtifactRef,
    DesktopProtocolClient,
    DeviceInfo,
    InMemorySink,
    LocalWalOutboxSink,
    RoundResult,
    RunSummary,
    StepEvent,
    parse_adb_devices_output,
    parse_dumpsys_battery,
    parse_wm_size_output,
    resolve_adb_binary,
    sanitize_adb_input_text,
)


_FORBIDDEN_IMPORTS = {"app", "sqlalchemy", "celery", "redis", "minio", "fastapi", "pydantic"}


def test_package_includes_both_recorder_scripts(repo_root: Path):
    package = repo_root / "atp_device_engine"
    config = tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["atp_device_engine"]
    files = {path.name for pattern in patterns for path in package.glob(pattern)}
    assert {"web_recorder_injected.js", "web_recorder_assertion.js"} <= files


def test_atp_device_engine_has_zero_backend_dependencies(repo_root: Path):
    pkg_dir = repo_root / "atp_device_engine"
    for py_file in pkg_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".")[0] for alias in node.names}
                assert not (roots & _FORBIDDEN_IMPORTS), f"{py_file.name} imports forbidden module {roots}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                assert root_mod not in _FORBIDDEN_IMPORTS, f"{py_file.name} imports forbidden module {root_mod}"


def test_adb_driver_helpers_across_windows_and_macos(tmp_path: Path):
    assert sanitize_adb_input_text("hello world!#$&") == r"hello%sworld\!\#\$\&"

    win_adb = tmp_path / "win" / "platform-tools" / "adb.exe"
    win_adb.parent.mkdir(parents=True)
    win_adb.write_bytes(b"")
    resolved_win = resolve_adb_binary(
        env={"ANDROID_HOME": str(tmp_path / "win"), "HOME": str(tmp_path), "PATH": ""},
        platform_name="win32",
    )
    assert resolved_win == str(win_adb)

    mac_home = tmp_path / "machome"
    mac_adb = mac_home / "Library" / "Android" / "sdk" / "platform-tools" / "adb"
    mac_adb.parent.mkdir(parents=True)
    mac_adb.write_bytes(b"")
    resolved_mac = resolve_adb_binary(
        env={"HOME": str(mac_home), "PATH": ""},
        platform_name="darwin",
    )
    assert resolved_mac == str(mac_adb)

    devices_raw = "List of devices attached\nemulator-5554\tdevice\n192.168.1.50:5555\tunauthorized\n\n"
    assert parse_adb_devices_output(devices_raw) == [
        ("emulator-5554", "device"),
        ("192.168.1.50:5555", "unauthorized"),
    ]
    assert parse_wm_size_output("Physical size: 1080x2400\nOverride size: 720x1600\n") == "720x1600"
    assert parse_wm_size_output("Physical size: 1440x3200\n") == "1440x3200"
    assert parse_dumpsys_battery("  level: 87\n  temperature: 325\n") == (87, 32.5)


def test_local_wal_outbox_sink_durability_dedup_and_backoff(tmp_path: Path):
    mem_sink = InMemorySink()
    mem_sink.on_step(1, StepEvent(step_index=0, name="Tap Login", status="passed", duration_ms=120))
    assert len(mem_sink.steps) == 1

    db_file = tmp_path / "outbox.db"
    sink = LocalWalOutboxSink(db_file)
    sink.on_step(
        10,
        StepEvent(step_index=0, name="Open", status="passed", duration_ms=50, idempotency_key="run10:step0"),
    )
    # Duplicate idempotency_key must not create a second outbox row
    inserted_dup = sink.enqueue("step", 10, "run10:step0", {"step_index": 0}, now=100.0)
    assert inserted_dup is False

    sink.on_round(10, RoundResult(round_index=1, metrics={"startup_ms": 412}, idempotency_key="run10:round1"))
    sink.on_artifact(
        10,
        ArtifactRef(
            artifact_type="replay",
            local_path=str(tmp_path / "video.mp4"),
            file_name="video.mp4",
            idempotency_key="run10:art1",
        ),
    )
    sink.on_finish(10, RunSummary(status="passed", duration_ms=500, idempotency_key="run10:finish"))
    assert sink.pending_count() == 4
    sink.close()

    reopened = LocalWalOutboxSink(db_file)
    due = reopened.list_due(now=1000.0)
    assert [item["idempotency_key"] for item in due] == [
        "run10:step0",
        "run10:round1",
        "run10:art1",
        "run10:finish",
    ]
    reopened.mark_failed("run10:step0", "network reset", now=1000.0)
    assert reopened.list_due(now=1002.0)[0]["idempotency_key"] == "run10:round1"  # step0 delayed 5s backoff
    assert reopened.list_due(now=1006.0)[0]["idempotency_key"] == "run10:step0"
    reopened.mark_synced("run10:step0", now=1006.0)
    assert reopened.pending_count() == 3
    reopened.close()


def test_desktop_protocol_client_builds_expected_payloads():
    calls: list[tuple[str, str, dict]] = []

    def fake_request(method: str, path: str, *, json_body=None, **_kwargs):
        calls.append((method, path, json_body or {}))
        return {"ok": True}

    client = DesktopProtocolClient("mac-client-1", fake_request)
    client.register_devices(
        machine_name="MacBook-Pro",
        platform="darwin",
        devices=[DeviceInfo(serial="R5CT123", status="device", model="Pixel 8", battery_level=90)],
    )
    client.claim_job(supported_job_types=["case_run", "startup"])
    client.report_progress(42, lease_token="tok-1", progress={"round": 2})
    client.recover_job(
        42,
        idempotency_key="rec-42",
        rounds=[RoundResult(round_index=1, metrics={"startup_ms": 380})],
        summary=RunSummary(status="completed", summary={"avg_ms": 380}),
    )
    assert [path for _, path, _ in calls] == [
        "/client-devices/register",
        "/client-dispatch/claim",
        "/client-dispatch/42/progress",
        "/client-dispatch/42/recover",
    ]
    assert calls[0][2]["devices"][0]["status"] == "online"
    assert calls[2][2]["extend_lease_seconds"] == 90
    assert calls[3][2]["final_status"] == "completed"


def test_collect_h264_nal_types_and_scrcpy_failure_cleanup(tmp_path: Path):
    import subprocess
    from atp_device_engine.adb_driver import AdbDriver, _PROP_BATCH_SEPARATOR
    from atp_device_engine.scrcpy import ScrcpyStreamManager, _collect_h264_nal_types

    # 1. Fast Annex-B NAL parser handles 3-byte & 4-byte start codes and raw fallback
    sample = b"\x00\x00\x00\x01\x67sps\x00\x00\x01\x68pps\x00\x00\x00\x01\x65idr"
    assert _collect_h264_nal_types(sample) == {7, 8, 5}
    assert _collect_h264_nal_types(b"\x65raw") == {5}

    # 2. Scrcpy cleanup on connect failure removes adb forward, kills timed-out proc, and frees port
    class _StubDriver(AdbDriver):
        def __init__(self) -> None:
            super().__init__(adb_binary="/usr/bin/adb")
            self.cmds: list[tuple[str, ...]] = []

        def run(self, *args: str, timeout: int = 10) -> str | None:
            self.cmds.append(args)
            if "shell" in args and "wc -c" in args[-1]:
                return "4"
            return "ok"

    jar = tmp_path / "scrcpy-server.jar"
    jar.write_bytes(b"1234")
    driver = _StubDriver()
    mgr = ScrcpyStreamManager(driver, scrcpy_jar_path=jar)

    class _HungProc:
        def __init__(self) -> None:
            self.stderr = None
            self.terminated = 0
            self.killed = 0
            self.waits = 0

        def poll(self):
            return 1  # triggers early exit after proc.poll() check

        def terminate(self):
            self.terminated += 1

        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                raise subprocess.TimeoutExpired("scrcpy", timeout or 2)
            return 0

        def kill(self):
            self.killed += 1

    hung = _HungProc()
    from atp_device_engine import scrcpy as scrcpy_mod

    orig_popen = scrcpy_mod.subprocess.Popen
    scrcpy_mod.subprocess.Popen = lambda *_a, **_kw: hung  # type: ignore[assignment]
    try:
        mgr._connect_device_sync("USB-FAIL-1")
    finally:
        scrcpy_mod.subprocess.Popen = orig_popen  # type: ignore[assignment]

    assert any("forward" in c and "--remove" in c for c in driver.cmds)
    assert mgr._used_ports == set()

    # Verify _terminate_process escalates to kill() when wait() times out
    hung_running = _HungProc()
    hung_running.poll = lambda: None  # type: ignore[method-assign]
    scrcpy_mod._terminate_process(hung_running)  # type: ignore[arg-type]
    assert hung_running.terminated == 1
    assert hung_running.killed == 1

    # 3. AdbDriver.get_device_props uses single 1-RTT batch call
    class _BatchDriver(AdbDriver):
        def __init__(self) -> None:
            super().__init__(adb_binary="/usr/bin/adb")
            self.calls = 0

        def run(self, *args: str, timeout: int = 10) -> str | None:
            self.calls += 1
            return f" {_PROP_BATCH_SEPARATOR} ".join(
                ["Pixel 9", "Google", "15", "35", "Physical size: 1080x2424", "  level: 92\n  temperature: 310\n"]
            )

    batch_drv = _BatchDriver()
    props = batch_drv.get_device_props("SER-BATCH")
    assert batch_drv.calls == 1
    assert props == {
        "model": "Pixel 9",
        "brand": "Google",
        "os_version": "15",
        "sdk_version": "35",
        "resolution": "1080x2424",
        "battery_level": 92,
        "temperature_c": 31.0,
    }


def test_scrcpy_cleanup_device_removes_forward_before_releasing_port(tmp_path: Path) -> None:
    from atp_device_engine import AdbDriver, ScrcpyDeviceStreamState
    from atp_device_engine.scrcpy import ScrcpyStreamManager

    order: list[str] = []

    class _OrderDriver(AdbDriver):
        def __init__(self) -> None:
            super().__init__(adb_binary="/usr/bin/adb")

        def run(self, *args: str, timeout: int = 10) -> str | None:
            if "forward" in args and "--remove" in args:
                order.append("remove_forward")
            return "ok"

    jar = tmp_path / "scrcpy-server.jar"
    jar.write_bytes(b"1234")
    mgr = ScrcpyStreamManager(_OrderDriver(), scrcpy_jar_path=jar)
    mgr._devices["DEV-ORDER"] = ScrcpyDeviceStreamState(serial="DEV-ORDER", local_port=27222)
    mgr._used_ports.add(27222)

    orig_release = mgr._release_port

    def _wrapped_release(port: int) -> None:
        order.append("release_port")
        orig_release(port)

    mgr._release_port = _wrapped_release  # type: ignore[method-assign]
    mgr.cleanup_device("DEV-ORDER")

    assert order == ["remove_forward", "release_port"]
    assert 27222 not in mgr._used_ports


def test_wal_sink_create_special_run_does_not_dead_letter_on_401(tmp_path: Path) -> None:
    import httpx
    from atp_device_engine.sink import LocalWalHttpSink

    outbox = LocalWalOutboxSink(tmp_path / "wal401.db")
    try:
        local_id = outbox.next_local_run_id()

        class _Client401:
            def create_client_special_run(self, **_kw):
                req = httpx.Request("POST", "https://example.test/api/v1/client-special-runs")
                raise httpx.HTTPStatusError("401", request=req, response=httpx.Response(401, request=req))

        sink = LocalWalHttpSink(outbox, _Client401(), sink_mode="special", scope="https://example.test|u1")  # type: ignore[arg-type]
        returned_id = sink.create_special_run(
            local_id,
            task_id=7,
            device_id=1,
            device_serial="SER-1",
            idempotency_key="cron-special:7:202612151200",
        )

        assert returned_id == local_id
        assert sink.protocol_client is None
        assert outbox.pending_count() == 1
        due = outbox.list_due(scope="https://example.test|u1")
        assert len(due) == 1
        assert due[0]["status"] == "pending"
        assert due[0]["event_kind"] == "special_create"

        # 并发置空后，on_step / flush_due 不会因为 TOCTOU 抛 AttributeError
        sink.on_step(local_id, StepEvent(step_index=1, name="tap", status="passed", duration_ms=5))
        assert sink.flush_due() == 0
    finally:
        outbox.close()


def test_scrcpy_terminate_process_swallows_timeout_after_kill() -> None:
    import subprocess
    from atp_device_engine import scrcpy as scrcpy_mod

    class _AlwaysHungProc:
        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("scrcpy", timeout or 1)

        def kill(self):
            pass

    scrcpy_mod._terminate_process(_AlwaysHungProc())  # type: ignore[arg-type]


def test_wal_outbox_next_local_run_id_decrements_atomically_within_transaction(tmp_path: Path) -> None:
    outbox = LocalWalOutboxSink(tmp_path / "wal_ids.db")
    try:
        ids = [outbox.next_local_run_id(), outbox.next_local_run_id(), outbox.next_local_run_id()]
        assert ids == [-1, -2, -3]
        assert outbox.get_state("next_local_run_id") == -4
    finally:
        outbox.close()


def test_scrcpy_cleanup_device_with_expected_dev_info_does_not_evict_new_session() -> None:
    from atp_device_engine.scrcpy import ScrcpyDeviceStreamState, ScrcpyStreamManager

    mgr = ScrcpyStreamManager(adb_driver=None)
    old_dev = ScrcpyDeviceStreamState("SER-1", 27183)
    new_dev = ScrcpyDeviceStreamState("SER-1", 27184)
    mgr._devices["SER-1"] = new_dev
    mgr._connecting.add("SER-1")

    mgr.cleanup_device("SER-1", expected_dev_info=old_dev)

    assert mgr._devices.get("SER-1") is new_dev
    assert "SER-1" in mgr._connecting
    assert old_dev.local_port == 0
    assert new_dev.local_port == 27184


def test_wal_outbox_mark_failed_rolls_back_on_error_so_next_local_run_id_succeeds(tmp_path: Path) -> None:
    import sqlite3

    outbox = LocalWalOutboxSink(tmp_path / "wal_rollback.db")
    try:
        outbox.enqueue("special_create", -1, "k-fail", {"x": 1})
        outbox._conn.execute(
            """
            CREATE TRIGGER fail_dead_letter BEFORE UPDATE OF status ON outbox_events
            WHEN NEW.status = 'dead_letter'
            BEGIN
                SELECT RAISE(ABORT, 'injected_write_error');
            END;
            """
        )
        outbox._conn.commit()
        with pytest.raises(sqlite3.DatabaseError, match="injected_write_error"):
            outbox.mark_failed("k-fail", "err", permanent=True)

        assert outbox._conn.in_transaction is False
        assert outbox.next_local_run_id() == -1
    finally:
        outbox.close()


@pytest.mark.parametrize(
    ("module", "symbols"),
    [
        ("step_variables", ("render_step_params", "render_step_text")),
        ("web_locators", ("web_locator", "locator_action")),
    ],
)
def test_backend_ui_helpers_reexport_atp_device_engine(repo_root: Path, module: str, symbols: tuple[str, ...]):
    import importlib

    desktop_mod = importlib.import_module(f"atp_device_engine.{module}")
    server_mod = importlib.import_module(f"app.services.{module}")
    for name in symbols:
        assert getattr(server_mod, name) is getattr(desktop_mod, name)

    server_source = (repo_root / "backend" / "app" / "services" / f"{module}.py").read_text(encoding="utf-8")
    assert "\ndef " not in server_source
    assert not server_source.startswith("def ")


def test_backend_dockerfiles_and_compose_bundle_atp_device_engine(repo_root: Path):
    import yaml

    for dockerfile_name in ("Dockerfile", "Dockerfile.worker"):
        content = (repo_root / "backend" / dockerfile_name).read_text(encoding="utf-8")
        assert "COPY backend/requirements.txt ." in content
        assert "COPY atp_device_engine ./atp_device_engine" in content
        assert "COPY backend/ ." in content

    root_dockerignore = (repo_root / ".dockerignore").read_text(encoding="utf-8")
    for pattern in ("frontend/", "desktop/", ".venv*/", "backend/tests/"):
        assert pattern in root_dockerignore

    for compose_name in (
        "docker-compose.yml",
        "docker-compose.app.yml",
        "docker-compose.performance-acceptance.yml",
    ):
        compose = yaml.safe_load((repo_root / compose_name).read_text(encoding="utf-8"))
        for service_name, service in compose.get("services", {}).items():
            build = service.get("build")
            if not isinstance(build, dict):
                continue
            dockerfile = str(build.get("dockerfile", ""))
            if dockerfile in {"backend/Dockerfile", "backend/Dockerfile.worker"}:
                assert build.get("context") == ".", f"{compose_name}:{service_name} must use repo root context"
