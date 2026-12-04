import base64
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def test_scan_adb_devices_skip_sync_when_scan_failed(monkeypatch):
    from app.core import config as config_module

    class FakeCeleryApp:
        def task(self, *args, **kwargs):
            def decorator(func):
                return func

            return decorator

    fake_celery_module = types.SimpleNamespace(celery_app=FakeCeleryApp())
    monkeypatch.setitem(sys.modules, "app.worker.celery_app", fake_celery_module)

    from app.worker import tasks_device

    sync_calls = 0
    session_factory_calls = 0

    monkeypatch.setattr(config_module.settings, "ADB_SCAN_ENABLED", True)
    monkeypatch.setattr(tasks_device, "scan_devices", lambda: None)

    def fake_sync(session, scanned):
        nonlocal sync_calls
        sync_calls += 1

    monkeypatch.setattr(tasks_device, "sync_devices_to_db_sync", fake_sync)

    def fake_session_factory():
        nonlocal session_factory_calls
        session_factory_calls += 1
        raise AssertionError("scan failed 时不应创建数据库会话")

    fake_database_module = types.SimpleNamespace(sync_session_factory=fake_session_factory)
    monkeypatch.setitem(sys.modules, "app.core.database", fake_database_module)

    result = tasks_device.scan_adb_devices()

    assert result == {"status": "failed", "error": "ADB 扫描失败", "count": 0}
    assert sync_calls == 0
    assert session_factory_calls == 0


def test_android_worker_heartbeat_registers_and_reschedules(monkeypatch):
    from app.core import config as config_module
    from app.worker import tasks_device

    class FakeTask:
        def __init__(self):
            self.calls = []

        def apply_async(self, **kwargs):
            self.calls.append(kwargs)

    async def fake_register(worker_id, *, queues):
        return {"worker_id": worker_id, "status": "online", "queues": queues}

    monkeypatch.setattr(config_module.settings, "ANDROID_WORKER_ID", "win-a")
    monkeypatch.setattr(config_module.settings, "ANDROID_WORKER_QUEUE", "mobile_special")
    monkeypatch.setattr(config_module.settings, "ANDROID_MULTI_NODE_ENABLED", False)
    monkeypatch.setattr(config_module.settings, "ANDROID_WORKER_HEARTBEAT_SECONDS", 15)
    monkeypatch.setattr(tasks_device, "register_android_worker", fake_register)
    monkeypatch.setattr(tasks_device, "run_async", lambda coroutine: __import__("asyncio").run(coroutine))

    task = FakeTask()
    hb_task = tasks_device.heartbeat_android_worker
    runner = getattr(getattr(hb_task, "run", None), "__func__", hb_task)
    result = runner(task)

    assert result == {"worker_id": "win-a", "status": "online", "queues": ["android", "mobile_special"]}
    assert task.calls == [{"countdown": 15, "queue": "android"}]


def test_android_worker_heartbeat_task_stops_recursion_when_thread_active(monkeypatch):
    from app.core import config as config_module
    from app.services import android_worker_registry as reg
    from app.worker import tasks_device

    class FakeTask:
        def __init__(self):
            self.calls = []

        def apply_async(self, **kwargs):
            self.calls.append(kwargs)

    reg.set_current_worker_runtime("win-a", 123, "tok-1")
    try:
        monkeypatch.setattr(config_module.settings, "ANDROID_WORKER_ID", "win-a")
        task = FakeTask()
        hb_task = tasks_device.heartbeat_android_worker
        runner = getattr(getattr(hb_task, "run", None), "__func__", hb_task)
        result = runner(task)
        assert result == {"status": "superseded_by_heartbeat_thread", "worker_id": "win-a"}
        assert task.calls == []
    finally:
        reg.clear_current_worker_runtime()


def test_periodic_scan_is_not_queued_without_remote_worker(monkeypatch):
    from app.core import config as config_module
    from app.worker import tasks_device

    async def no_workers():
        return []

    calls = []
    monkeypatch.setattr(config_module.settings, "ADB_SCAN_ENABLED", True)
    monkeypatch.setattr(config_module.settings, "ADB_SCAN_MODE", "worker")
    monkeypatch.setattr(tasks_device, "list_android_workers", no_workers)
    monkeypatch.setattr(tasks_device, "run_async", lambda coroutine: __import__("asyncio").run(coroutine))
    monkeypatch.setattr(
        tasks_device.scan_adb_devices,
        "apply_async",
        lambda **kwargs: calls.append(kwargs),
        raising=False,
    )

    result = tasks_device.dispatch_android_device_scan()

    assert result == {"status": "no_worker"}
    assert calls == []


def test_periodic_scan_uses_expiring_android_control_queue(monkeypatch):
    from app.core import config as config_module
    from app.worker import tasks_device

    async def online_workers():
        return [{"worker_id": "win-a", "status": "online"}]

    calls = []
    monkeypatch.setattr(config_module.settings, "ADB_SCAN_ENABLED", True)
    monkeypatch.setattr(config_module.settings, "ADB_SCAN_MODE", "worker")
    monkeypatch.setattr(config_module.settings, "ANDROID_MULTI_NODE_ENABLED", False)
    monkeypatch.setattr(config_module.settings, "ADB_SCAN_INTERVAL", 15)
    monkeypatch.setattr(tasks_device, "list_android_workers", online_workers)
    monkeypatch.setattr(tasks_device, "run_async", lambda coroutine: __import__("asyncio").run(coroutine))
    monkeypatch.setattr(
        tasks_device.scan_adb_devices,
        "apply_async",
        lambda **kwargs: calls.append(kwargs),
        raising=False,
    )

    result = tasks_device.dispatch_android_device_scan()

    assert result == {"status": "queued"}
    assert calls == [{"queue": "android", "ignore_result": True, "expires": 15}]


def test_android_worker_device_operation_returns_json_safe_results(monkeypatch):
    from app.worker import tasks_device

    calls = []
    fake_mirror = types.SimpleNamespace(
        _adb_screenshot=lambda serial: b"png",
        _adb_input=lambda serial, *args: calls.append((serial, args)) or True,
        _adb_ui_target_diagnostic=lambda serial, x, y: (
            {"text": "登录", "x": x, "y": y},
            {"status": "found", "code": None},
        ),
    )
    monkeypatch.setitem(sys.modules, "app.api.v1.device_mirror", fake_mirror)
    task = tasks_device.run_android_device_operation
    runner = getattr(task, "run", task)

    screenshot = runner("screenshot", "WIN-DEVICE", {})
    tap = runner("tap", "WIN-DEVICE", {"x": 10, "y": 20})
    target = runner("ui_target", "WIN-DEVICE", {"x": 10, "y": 20})

    assert screenshot == {"ok": True, "data_base64": base64.b64encode(b"png").decode("ascii"), "error": None}
    assert tap == {"ok": True, "error": None}
    assert target == {
        "ok": True,
        "target": {"text": "登录", "x": 10, "y": 20},
        "diagnostic": {"status": "found", "code": None},
    }
    assert calls == [("WIN-DEVICE", ("tap", "10", "20"))]


def test_android_worker_forwards_mirror_key_and_text(monkeypatch):
    from app.api.v1 import device_mirror
    from app.worker.tasks_device import run_android_device_operation

    calls = []
    monkeypatch.setattr(device_mirror, "_adb_input", lambda serial, *args: calls.append((serial, args)) or True)
    runner = getattr(run_android_device_operation, "run", run_android_device_operation)

    assert runner("keyevent", "WIN-DEVICE", {"keycode": "3"}) == {"ok": True, "error": None}
    assert runner("text", "WIN-DEVICE", {"text": "hello%sworld"}) == {"ok": True, "error": None}
    assert runner("keyevent", "WIN-DEVICE", {})["ok"] is False
    assert calls == [("WIN-DEVICE", ("keyevent", "3")), ("WIN-DEVICE", ("text", "hello%sworld"))]


def test_android_worker_handles_ui_anchors_operation(monkeypatch):
    from app.worker import tasks_device

    fake_mirror = types.SimpleNamespace(
        _adb_ui_anchors_diagnostic=lambda serial: (
            {"text": "工作台", "resourceId": "com.demo:id/home", "contentDesc": None, "packageName": serial},
            {"status": "found", "code": None},
        )
    )
    monkeypatch.setitem(sys.modules, "app.api.v1.device_mirror", fake_mirror)
    runner = getattr(tasks_device.run_android_device_operation, "run", tasks_device.run_android_device_operation)

    result = runner("ui_anchors", "WIN-DEVICE", {})

    assert result == {
        "ok": True,
        "anchors": {
            "text": "工作台",
            "resourceId": "com.demo:id/home",
            "contentDesc": None,
            "packageName": "WIN-DEVICE",
        },
        "diagnostic": {"status": "found", "code": None},
    }


def test_worker_registry_lifecycle_conflict_exit_and_expiry_rotation(monkeypatch):
    import json
    import pytest
    from app.core import config as config_module
    from app.services import android_worker_registry as reg
    from app.worker import celery_app as celery_module

    store: dict[str, str] = {}

    class FakeDictRedis:
        def __init__(self):
            self.closed = False

        def get(self, key):
            return store.get(key)

        def set(self, key, value, ex=None, nx=False):
            if nx and key in store:
                return False
            store[key] = value
            return True

        def delete(self, key):
            return 1 if store.pop(key, None) is not None else 0

        def close(self):
            self.closed = True

    reg.clear_current_worker_runtime()
    monkeypatch.setattr(config_module.settings, "ANDROID_WORKER_ID", "win-a")
    monkeypatch.setattr(config_module.settings, "ANDROID_MULTI_NODE_ENABLED", True)

    client1 = FakeDictRedis()
    monkeypatch.setattr(reg, "_sync_redis_client", lambda: client1)

    try:
        # 1. Worker A1 starts cleanly and claims slot
        celery_module._schedule_android_worker_heartbeat()
        gen1 = reg.get_current_worker_generation()
        assert gen1 is not None
        assert reg.verify_worker_execution_target(expected_worker_id="win-a", expected_generation=gen1) == (True, None)

        # 2. Duplicate Worker A2 with same ID must abort with SystemExit(1) and mark conflict
        client2 = FakeDictRedis()
        monkeypatch.setattr(reg, "_sync_redis_client", lambda: client2)
        with pytest.raises(SystemExit) as exc_info:
            celery_module._schedule_android_worker_heartbeat()
        assert exc_info.value.code == 1
        assert client2.closed is True
        assert reg.verify_worker_execution_target(expected_worker_id="win-a", expected_generation=gen1) == (
            False,
            "worker_conflict_detected",
        )

        # Restore A1 state and simulate TTL expiry with nobody else taking over -> rotates generation
        reg.set_current_worker_runtime(
            "win-a",
            celery_module._android_heartbeat_thread.instance_generation,
            celery_module._android_heartbeat_thread.instance_token,
        )
        store.clear()
        assert celery_module._android_heartbeat_thread.beat_once() is True
        gen2 = reg.get_current_worker_generation()
        assert gen2 is not None and gen2 > gen1
        assert reg.verify_worker_execution_target(expected_worker_id="win-a", expected_generation=gen1) == (
            False,
            "worker_generation_mismatch",
        )

        # Simulate usurpation by another live worker -> conflict callback & rejection
        conflicts: list[bool] = []
        celery_module._android_heartbeat_thread._on_conflict = lambda: conflicts.append(True)
        store[reg.worker_key("win-a")] = json.dumps({"worker_id": "win-a", "instance_token": "other-owner"})
        assert celery_module._android_heartbeat_thread.beat_once() is False
        assert celery_module._android_heartbeat_thread.conflict_detected is True
        assert conflicts == [True]
    finally:
        # 3. Graceful solo shutdown releases slot and resets runtime
        celery_module._shutdown_android_worker_heartbeat()
        reg.clear_current_worker_runtime()


def test_offline_worker_convergence_respects_grace_period_and_reconnect(monkeypatch):
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from app.core import config as config_module
    from app.models.base import Base
    from app.models.bootstrap import load_all_models
    from app.models.device import Device, DeviceStatus
    from app.services import android_worker_registry as reg
    from app.worker import tasks_device

    load_all_models()
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as s:
        s.add_all(
            [
                Device(serial="emu-1", worker_id="win-lost", status=DeviceStatus.online),
                Device(serial="emu-1", worker_id="win-alive", status=DeviceStatus.online),
                Device(
                    serial="b01ac8cb",
                    model="OPPO R11",
                    status=DeviceStatus.busy,
                    connection_mode="client_owned",
                    client_id="desktop-c291b42e1154",
                    worker_id="client:desktop-c291b42e1154",
                ),
            ]
        )
        s.commit()

    store: dict[str, str] = {}

    class FakeRedis:
        def get(self, key):
            return store.get(key)

        def set(self, key, value, ex=None, nx=False):
            if nx and key in store:
                return False
            store[key] = value
            return True

        def delete(self, key):
            store.pop(key, None)

        def close(self):
            pass

    monkeypatch.setattr(config_module.settings, "ANDROID_WORKER_OFFLINE_GRACE_SECONDS", 15)
    monkeypatch.setitem(sys.modules, "app.core.database", types.SimpleNamespace(sync_session_factory=SessionLocal))
    monkeypatch.setattr(tasks_device, "_sync_redis_client", FakeRedis)

    # First check: win-lost missing, enters grace window -> NOT marked offline yet
    now_ref = [1000.0]
    monkeypatch.setattr(tasks_device.time, "time", lambda: now_ref[0])
    assert tasks_device._reconcile_offline_worker_devices({"win-alive"}) == []
    with SessionLocal() as s:
        statuses = {d.worker_id: d.status for d in s.scalars(select(Device)).all()}
        assert statuses["win-lost"] == DeviceStatus.online

    # Reconnect before grace elapses -> missing key cleared, stays online
    store[reg.worker_key("win-lost")] = '{"worker_id":"win-lost"}'
    now_ref[0] = 1020.0
    assert tasks_device._reconcile_offline_worker_devices(set()) == []
    store.pop(reg.worker_key("win-lost"), None)

    # Goes missing again -> grace elapses -> marked offline; win-alive untouched
    now_ref[0] = 2000.0
    assert tasks_device._reconcile_offline_worker_devices({"win-alive"}) == []
    now_ref[0] = 2016.0
    assert tasks_device._reconcile_offline_worker_devices({"win-alive"}) == ["win-lost"]
    with SessionLocal() as s:
        statuses = {d.worker_id: d.status for d in s.scalars(select(Device)).all()}
        assert statuses["win-lost"] == DeviceStatus.offline
        assert statuses["win-alive"] == DeviceStatus.online
        assert statuses["client:desktop-c291b42e1154"] == DeviceStatus.busy
    engine.dispose()


def test_worker_device_operation_supports_ui_hierarchy_and_execute_step(monkeypatch):
    from app.api.v1 import device_mirror
    from app.worker import tasks_device
    from app.worker.executors import android_lowcode_executor

    monkeypatch.setattr(
        device_mirror,
        "_adb_ui_hierarchy_diagnostic",
        lambda serial: (
            [{"text": "首页", "bounds": {"left": 0, "top": 0, "right": 100, "bottom": 50}}],
            {"status": "found", "code": None},
        ),
    )
    monkeypatch.setattr(
        android_lowcode_executor,
        "_execute_step_sync",
        lambda serial, action, params: {"success": True, "error": None, "data": {"action": action}},
    )

    hier_res = tasks_device.run_android_device_operation("ui_hierarchy", "EMU-1", {})
    assert hier_res["ok"] is True
    assert len(hier_res["nodes"]) == 1

    step_res = tasks_device.run_android_device_operation(
        "execute_step",
        "EMU-1",
        {"action": "wait", "step_params": {"ms": 100}},
    )
    assert step_res["ok"] is True
    assert step_res["step_result"] == {"success": True, "error": None, "data": {"action": "wait"}}


def test_worker_ui_target_fallback_bounds_and_rolling_operations(monkeypatch, tmp_path):
    from app.api.v1 import device_mirror
    from app.core import minio_client
    from app.device_stream import manager as ds_manager
    from app.services import scrcpy_ring_recorder
    from app.worker import tasks_device

    xml = '<hierarchy><node class="android.widget.ImageView" bounds="[10,20][50,60]" /></hierarchy>'
    monkeypatch.setattr(device_mirror, "_read_ui_hierarchy_xml", lambda _s: (xml, {"status": "found", "code": None}))
    target_res = tasks_device.run_android_device_operation(
        "ui_target",
        "EMU-W1",
        {"x": 20, "y": 30, "include_fallback_bounds": True},
    )
    assert target_res["ok"] is True
    assert target_res["fallback_bounds"] == {"left": 10, "top": 20, "right": 50, "bottom": 60}

    monkeypatch.setattr(ds_manager.scrcpy_manager, "get_init_packets", lambda _s: [b"\x00\x00\x00\x01\x67\x42\x00\x1e"])
    monkeypatch.setattr(ds_manager.scrcpy_manager, "ensure_device_stream", lambda _s: None)
    start_res = tasks_device.run_android_device_operation("rolling_start", "EMU-W1", {"pre_roll_sec": 12.0})
    assert start_res["ok"] is True

    scrcpy_ring_recorder.rolling_scrcpy_recorder.record_chunk("EMU-W1", b"\x00\x00\x00\x01\x65\x88", now=10.0)
    uploaded = []
    monkeypatch.setattr(minio_client, "upload_file", lambda obj, path, _ct: uploaded.append((obj, str(path))))
    cap_res = tasks_device.run_android_device_operation("rolling_capture", "EMU-W1", {"device_id": 7})
    assert cap_res["ok"] is True
    assert cap_res["media_url"].startswith("/api/v1/storage/media/rolling-videos/devices/7/")
    assert len(uploaded) == 1

    stop_res = tasks_device.run_android_device_operation("rolling_stop", "EMU-W1", {})
    assert stop_res["ok"] is True


def test_worker_keyevent_and_text_sanitization(monkeypatch):
    from app.api.v1 import device_mirror
    from app.worker import tasks_device

    adb_calls = []
    monkeypatch.setattr(device_mirror, "_adb_input", lambda serial, *args: adb_calls.append((serial, args)) or True)

    bad_key = tasks_device.run_android_device_operation("keyevent", "EMU-1", {"keycode": "BACK;id"})
    assert bad_key["ok"] is False

    ok_text = tasks_device.run_android_device_operation("text", "EMU-1", {"text": "hello # world\t!"})
    assert ok_text["ok"] is True
    assert adb_calls[-1] == ("EMU-1", ("text", "hello%s\\#%sworld%s\\!"))
