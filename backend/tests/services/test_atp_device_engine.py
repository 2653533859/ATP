"""Unit tests for the standalone zero-backend-dependency atp_device_engine package."""

from __future__ import annotations

import ast
from pathlib import Path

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
