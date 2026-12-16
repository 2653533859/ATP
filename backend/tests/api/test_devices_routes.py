import asyncio
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


from app.api.v1 import devices
from app.models.device import DeviceStatus
from app.schemas.device import DeviceUpdate
from app.schemas.device_lease import (
    DeviceLeaseAcquireIn,
    DeviceLeaseForceTakeoverIn,
    DeviceLeaseTokenIn,
)
from app.services.device_sync import device_scan_lock


class _Result:
    def __init__(self, rows, rowcount=None):
        self._rows = rows
        self.rowcount = len(rows) if rowcount is None else rowcount

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _DB:
    def __init__(self, *, rows=None, objects=None):
        self.rows = list(rows or [])
        self.objects = dict(objects or {})
        self.deleted = []
        self.commits = 0
        self.refreshes = 0
        self.executed = []

    async def execute(self, query):
        self.executed.append(query)
        rows = self.rows.pop(0) if self.rows else []
        return _Result(rows)

    async def get(self, model, pk):
        return self.objects.get((model.__name__, pk))

    async def commit(self):
        self.commits += 1

    async def refresh(self, obj):
        self.refreshes += 1

    async def delete(self, obj):
        self.deleted.append(obj)


def _device(device_id=1, status=DeviceStatus.online):
    now = datetime(2026, 7, 11, tzinfo=timezone.utc)
    return SimpleNamespace(
        id=device_id,
        serial=f"serial-{device_id}",
        name="Pixel",
        model="Pixel 8",
        brand="Google",
        os_version="15",
        sdk_version="35",
        resolution="1080x2400",
        status=status,
        ip_address="127.0.0.1",
        port=5555,
        description=None,
        last_seen_at=now,
        created_at=now,
        updated_at=now,
    )


def test_list_devices_returns_ordered_query_rows():
    dev = _device()
    db = _DB(rows=[[dev]])

    result = asyncio.run(devices.list_devices(status_filter=DeviceStatus.online, db=db, _=None))

    assert result == [dev]
    assert len(db.executed) == 1


def test_scan_devices_503_when_adb_scan_fails(monkeypatch):
    async def fake_scan():
        return None

    monkeypatch.setattr(devices, "async_scan_devices", fake_scan)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.scan_devices(db=_DB(), _=None))

    assert exc.value.status_code == 503
    assert "ADB" in exc.value.detail


def test_scan_devices_syncs_and_returns_latest_rows(monkeypatch):
    calls = {}
    latest = _device(2)
    db = _DB(rows=[[latest]])

    async def fake_scan():
        return [{"serial": "serial-2", "status": "online"}]

    async def fake_sync(sync_db, scanned):
        calls["db"] = sync_db
        calls["scanned"] = scanned

    monkeypatch.setattr(devices, "async_scan_devices", fake_scan)
    monkeypatch.setattr(devices, "sync_devices_to_db_async", fake_sync)

    result = asyncio.run(devices.scan_devices(db=db, _=None))

    assert result.status == "completed"
    assert [device.id for device in result.devices] == [latest.id]
    assert calls == {"db": db, "scanned": [{"serial": "serial-2", "status": "online"}]}
    assert db.commits == 1


def test_scan_devices_waits_for_a_scan_already_in_progress(monkeypatch):
    # 手动扫描与本地后台巡检共用扫描锁，先开始的扫描不能晚提交、覆盖本次结果。
    events = []

    async def fake_scan():
        events.append("endpoint-scan")
        return []

    async def fake_sync(_db, _scanned):
        events.append("endpoint-sync")

    monkeypatch.setattr(devices, "async_scan_devices", fake_scan)
    monkeypatch.setattr(devices, "sync_devices_to_db_async", fake_sync)

    async def scenario():
        async with device_scan_lock():
            task = asyncio.create_task(devices.scan_devices(db=_DB(rows=[[]]), _=None))
            await asyncio.sleep(0.05)
            events.append("monitor-commit")
        await task

    asyncio.run(scenario())
    assert events == ["monitor-commit", "endpoint-scan", "endpoint-sync"]


def test_scan_devices_holds_the_scan_lock_until_its_commit(monkeypatch):
    # 只锁 adb 调用不够：后到的扫描若在本次提交前开始写库，会用旧结果覆盖本次结果。
    events = []

    class _RecordingDB(_DB):
        async def commit(self):
            events.append("endpoint-commit")
            await super().commit()

    async def scenario():
        scanning = asyncio.Event()
        release_scan = asyncio.Event()

        async def fake_scan():
            events.append("endpoint-scan")
            scanning.set()
            await release_scan.wait()
            return []

        async def fake_sync(_db, _scanned):
            # 真实写库一定会让出事件循环；替身不让出时，锁提前释放也测不出来。
            await asyncio.sleep(0)
            events.append("endpoint-sync")

        async def contender():
            async with device_scan_lock():
                events.append("contender")

        monkeypatch.setattr(devices, "async_scan_devices", fake_scan)
        monkeypatch.setattr(devices, "sync_devices_to_db_async", fake_sync)
        endpoint = asyncio.create_task(devices.scan_devices(db=_RecordingDB(rows=[[]]), _=None))
        await scanning.wait()
        other = asyncio.create_task(contender())
        await asyncio.sleep(0.01)
        release_scan.set()
        await asyncio.gather(endpoint, other)

    asyncio.run(scenario())
    assert events == ["endpoint-scan", "endpoint-sync", "endpoint-commit", "contender"]


def test_scan_devices_dispatches_to_worker_queue(monkeypatch):
    latest = _device(3)
    db = _DB(rows=[[latest]])
    calls = {}

    monkeypatch.setattr(devices.settings, "ADB_SCAN_MODE", "worker")
    monkeypatch.setattr(devices.settings, "ANDROID_MULTI_NODE_ENABLED", False)
    monkeypatch.setitem(
        sys.modules,
        "app.worker.tasks_device",
        SimpleNamespace(
            scan_adb_devices=SimpleNamespace(
                apply_async=lambda **kwargs: (
                    calls.update(kwargs) or SimpleNamespace(id="550e8400-e29b-41d4-a716-446655440000")
                ),
            )
        ),
    )

    result = asyncio.run(devices.scan_devices(db=db, _=None))

    assert result.status == "queued"
    assert result.scan_id == "550e8400-e29b-41d4-a716-446655440000"
    assert [device.id for device in result.devices] == [latest.id]
    assert calls == {"queue": "android", "ignore_result": False}
    assert db.commits == 0


def test_get_scan_status_reports_queued_worker_task(monkeypatch):
    latest = _device(4)

    class PendingResult:
        state = "PENDING"
        result = None

    monkeypatch.setattr(devices, "_scan_result", lambda _scan_id: PendingResult())
    result = asyncio.run(
        devices.get_scan_status(
            scan_id="550e8400-e29b-41d4-a716-446655440000",
            db=_DB(rows=[[latest]]),
            _=None,
        )
    )

    assert result.status == "queued"
    assert [device.id for device in result.devices] == [latest.id]


def test_get_scan_status_returns_completed_devices(monkeypatch):
    latest = _device(5)

    class CompletedResult:
        state = "SUCCESS"
        result = {"status": "completed", "count": 1}

    monkeypatch.setattr(devices, "_scan_result", lambda _scan_id: CompletedResult())
    result = asyncio.run(
        devices.get_scan_status(
            scan_id="550e8400-e29b-41d4-a716-446655440000",
            db=_DB(rows=[[latest]]),
            _=None,
        )
    )

    assert result.status == "completed"
    assert [device.id for device in result.devices] == [latest.id]


def test_get_scan_status_rejects_non_uuid_task_id():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.get_scan_status(scan_id="not-a-scan", db=_DB(), _=None))

    assert exc.value.status_code == 404


def test_list_android_worker_status_returns_registered_workers(monkeypatch):
    async def fake_list():
        return [
            {
                "worker_id": "win-a",
                "status": "online",
                "queues": ["android", "mobile_special"],
                "capabilities": ["adb", "android"],
                "hostname": "WIN-A",
                "pid": 123,
                "updated_at": 1.0,
                "expires_at": 46.0,
            }
        ]

    monkeypatch.setattr(devices, "list_android_workers", fake_list)
    result = asyncio.run(devices.list_android_worker_status(_=None))

    assert result[0]["worker_id"] == "win-a"
    assert result[0]["status"] == "online"


def test_remote_adb_server_socket_reports_direct_worker_status(monkeypatch):
    monkeypatch.setattr(devices.settings, "ADB_SERVER_SOCKET", "tcp:172.16.102.195:5037")
    monkeypatch.setattr(
        devices,
        "list_android_workers",
        lambda: (_ for _ in ()).throw(AssertionError("registry must not be queried")),
    )
    result = asyncio.run(devices.list_android_worker_status(_=None))
    assert len(result) == 1
    assert "Direct-ADB (tcp:172.16.102.195:5037)" in result[0]["worker_id"]
    assert result[0]["status"] == "online"


def test_list_android_worker_status_returns_503_when_registry_is_unavailable(monkeypatch):
    async def broken_list():
        raise devices.AndroidWorkerRegistryError("redis down")

    monkeypatch.setattr(devices, "list_android_workers", broken_list)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.list_android_worker_status(_=None))

    assert exc.value.status_code == 503


def test_get_device_404_for_missing_device():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.get_device(device_id=404, db=_DB(), _=None))

    assert exc.value.status_code == 404


def test_update_device_applies_patch_and_refreshes():
    dev = _device()
    db = _DB(objects={("Device", 1): dev})

    result = asyncio.run(
        devices.update_device(
            device_id=1,
            body=DeviceUpdate(name="Lab phone", description="reserved", port=None),
            db=db,
            _=None,
        )
    )

    assert result is dev
    assert dev.name == "Lab phone"
    assert dev.description == "reserved"
    assert dev.port == 5555
    assert db.commits == 1 and db.refreshes == 1


def test_update_device_404_for_missing_device():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.update_device(device_id=404, body=DeviceUpdate(name="x"), db=_DB(), _=None))

    assert exc.value.status_code == 404


def test_delete_device_removes_existing_device():
    dev = _device()
    db = _DB(objects={("Device", 1): dev})

    asyncio.run(devices.delete_device(device_id=1, db=db, _=None))

    assert db.deleted == [dev]
    assert db.commits == 1


def test_delete_device_404_for_missing_device():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.delete_device(device_id=404, db=_DB(), _=None))

    assert exc.value.status_code == 404


def test_delete_device_busy_forbidden():
    dev = _device(status=DeviceStatus.busy)
    db = _DB(objects={("Device", 1): dev})

    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.delete_device(device_id=1, db=db, _=None))

    assert exc.value.status_code == 400
    assert "无法删除" in exc.value.detail
    assert db.deleted == []


def test_purge_offline_devices_success():
    db = _DB(rows=[[SimpleNamespace(id=1), SimpleNamespace(id=2)]])
    res = asyncio.run(devices.purge_offline_devices(db=db, _=None))

    assert res == {"deleted_count": 2}
    assert db.commits == 1


def _lease(token="lease-token-1234567890"):
    now = datetime(2026, 7, 11, tzinfo=timezone.utc)
    return SimpleNamespace(
        device_id=1,
        owner_id=9,
        owner_label="manual",
        acquired_at=now,
        heartbeat_at=now,
        expires_at=datetime(2026, 7, 11, 0, 15, tzinfo=timezone.utc),
        lease_token=token,
    )


def test_acquire_lease_returns_token_for_owner(monkeypatch):
    lease = _lease()
    calls = {}

    async def fake_acquire(db, device_id, **kwargs):
        calls.update(db=db, device_id=device_id, kwargs=kwargs)
        return lease

    monkeypatch.setattr(devices, "acquire_device_lease", fake_acquire)
    db = _DB()
    result = asyncio.run(
        devices.acquire_lease(
            device_id=1,
            body=DeviceLeaseAcquireIn(ttl_seconds=600, owner_label="manual"),
            db=db,
            current_user=SimpleNamespace(id=9),
        )
    )

    assert result.lease_token == lease.lease_token
    assert calls == {
        "db": db,
        "device_id": 1,
        "kwargs": {"owner_id": 9, "owner_label": "manual", "ttl_seconds": 600, "takeover_own": False},
    }
    assert db.commits == 1 and db.refreshes == 1


def test_heartbeat_lease_does_not_return_secret_token(monkeypatch):
    lease = _lease()
    seen: dict[str, int] = {}

    async def fake_heartbeat(_db, _device_id, _token, *, ttl_seconds=900):
        seen["ttl"] = ttl_seconds
        return lease

    monkeypatch.setattr(devices, "heartbeat_device_lease", fake_heartbeat)

    result = asyncio.run(
        devices.heartbeat_lease(
            device_id=1,
            body=DeviceLeaseTokenIn(lease_token=lease.lease_token, ttl_seconds=90),
            db=_DB(),
            _=None,
        )
    )

    assert result.lease_token is None
    assert seen["ttl"] == 90


def test_acquire_lease_returns_conflict_for_busy_device(monkeypatch):
    async def fake_acquire(*_args, **_kwargs):
        raise devices.DeviceLeaseConflict("busy")

    monkeypatch.setattr(devices, "acquire_device_lease", fake_acquire)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            devices.acquire_lease(
                device_id=1,
                body=DeviceLeaseAcquireIn(),
                db=_DB(),
                current_user=SimpleNamespace(id=9),
            )
        )

    assert exc.value.status_code == 409


def test_acquire_lease_forwards_takeover_flag(monkeypatch):
    lease = _lease()
    seen: dict[str, object] = {}

    async def fake_acquire(_db, _device_id, **kwargs):
        seen.update(kwargs)
        return lease

    monkeypatch.setattr(devices, "acquire_device_lease", fake_acquire)

    asyncio.run(
        devices.acquire_lease(
            device_id=1,
            body=DeviceLeaseAcquireIn(owner_label="投屏控制", ttl_seconds=90, takeover_own=True),
            db=_DB(),
            current_user=SimpleNamespace(id=9),
        )
    )

    assert seen["owner_id"] == 9
    assert seen["ttl_seconds"] == 90
    assert seen["takeover_own"] is True


def test_force_takeover_lease_writes_audit_log_and_returns_token(monkeypatch):
    lease = _lease()
    audited: list[dict[str, object]] = []

    async def fake_force_takeover(_db, _device_id, **kwargs):
        assert kwargs == {"owner_id": 1, "owner_label": "应急运维", "ttl_seconds": 120}
        return lease

    async def fake_write_audit_log(_db, **kwargs):
        audited.append(kwargs)

    monkeypatch.setattr(devices, "force_takeover_device_lease", fake_force_takeover)
    monkeypatch.setattr(devices, "write_audit_log", fake_write_audit_log)

    db = _DB()
    result = asyncio.run(
        devices.force_takeover_lease(
            device_id=1,
            body=DeviceLeaseForceTakeoverIn(owner_label="应急运维", ttl_seconds=120, reason="镜像卡死"),
            request=SimpleNamespace(client=SimpleNamespace(host="127.0.0.1")),
            db=db,
            current_user=SimpleNamespace(id=1, username="admin"),
        )
    )

    assert result.lease_token == lease.lease_token
    assert db.commits == 1
    assert len(audited) == 1
    assert audited[0]["action"] == "device_lease_force_takeover"
    assert audited[0]["resource_type"] == "device"
    assert audited[0]["resource_id"] == 1
    assert audited[0]["user_id"] == 1
    assert audited[0]["username"] == "admin"
    assert audited[0]["ip_address"] == "127.0.0.1"
    detail = str(audited[0]["detail"])
    assert "owner_label=应急运维" in detail
    assert "reason=镜像卡死" in detail


def test_force_takeover_lease_maps_missing_device_to_404(monkeypatch):
    async def fake_force_takeover(_db, _device_id, **_kwargs):
        raise LookupError("设备不存在")

    monkeypatch.setattr(devices, "force_takeover_device_lease", fake_force_takeover)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            devices.force_takeover_lease(
                device_id=404,
                body=DeviceLeaseForceTakeoverIn(),
                request=SimpleNamespace(client=None),
                db=_DB(),
                current_user=SimpleNamespace(id=1, username="admin"),
            )
        )

    assert exc.value.status_code == 404


def test_force_takeover_lease_maps_offline_conflict_to_409(monkeypatch):
    async def fake_force_takeover(_db, _device_id, **_kwargs):
        raise devices.DeviceLeaseConflict("设备当前离线，无法占用")

    monkeypatch.setattr(devices, "force_takeover_device_lease", fake_force_takeover)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            devices.force_takeover_lease(
                device_id=1,
                body=DeviceLeaseForceTakeoverIn(),
                request=SimpleNamespace(client=None),
                db=_DB(),
                current_user=SimpleNamespace(id=1, username="admin"),
            )
        )

    assert exc.value.status_code == 409


def test_scan_devices_rejects_worker_queue_mismatch_immediately(monkeypatch):
    monkeypatch.setattr(devices.settings, "ADB_SCAN_MODE", "worker")
    monkeypatch.setattr(devices.settings, "ANDROID_MULTI_NODE_ENABLED", True)

    async def fake_worker(_worker_id):
        return {
            "worker_id": "worker-local",
            "status": "online",
            "queues": ["android", "mobile_special"],
            "instance_generation": 100,
        }

    dispatched = []
    monkeypatch.setattr(devices, "get_android_worker", fake_worker)
    monkeypatch.setitem(
        sys.modules,
        "app.worker.tasks_device",
        SimpleNamespace(
            scan_adb_devices=SimpleNamespace(apply_async=lambda **kwargs: dispatched.append(kwargs)),
        ),
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(devices.scan_devices(worker_id="worker-local", db=_DB(), _=None))

    assert exc.value.status_code == 503
    assert "worker_queue_mismatch" in str(exc.value.detail)
    assert "android.worker-local" in str(exc.value.detail)
    assert dispatched == []


def test_scan_devices_aggregate_marks_queue_mismatch_without_hanging(monkeypatch):
    latest = _device(9)
    monkeypatch.setattr(devices.settings, "ADB_SCAN_MODE", "worker")
    monkeypatch.setattr(devices.settings, "ANDROID_MULTI_NODE_ENABLED", True)

    async def fake_list_mismatched():
        return [
            {
                "worker_id": "worker-local",
                "status": "online",
                "queues": ["android", "mobile_special"],
                "instance_generation": 100,
            }
        ]

    monkeypatch.setattr(devices, "list_android_workers", fake_list_mismatched)
    monkeypatch.setitem(
        sys.modules,
        "app.worker.tasks_device",
        SimpleNamespace(scan_adb_devices=SimpleNamespace(apply_async=lambda **_kw: None)),
    )

    failed_res = asyncio.run(devices.scan_devices(db=_DB(rows=[[latest]]), _=None))
    assert failed_res.status == "failed"
    assert "worker_queue_mismatch" in (failed_res.error or "")
    assert failed_res.failed_workers == 1

    # Mixed scenario: win-bad mismatched, win-ok aligned
    async def fake_list_mixed():
        return [
            {"worker_id": "win-bad", "queues": ["android", "mobile_special"], "instance_generation": 1},
            {"worker_id": "win-ok", "queues": ["android.win-ok", "mobile_special.win-ok"], "instance_generation": 2},
        ]

    saved: list[tuple] = []
    dispatched: list[str] = []

    async def fake_save_agg(parent_id, items):
        saved.append((parent_id, items))

    monkeypatch.setattr(devices, "list_android_workers", fake_list_mixed)
    monkeypatch.setattr(devices, "_save_aggregate_scan", fake_save_agg)
    monkeypatch.setitem(
        sys.modules,
        "app.worker.tasks_device",
        SimpleNamespace(
            scan_adb_devices=SimpleNamespace(
                apply_async=lambda **kwargs: (
                    dispatched.append(kwargs["queue"]) or SimpleNamespace(id="550e8400-e29b-41d4-a716-446655440001")
                )
            )
        ),
    )

    queued_res = asyncio.run(devices.scan_devices(db=_DB(rows=[[latest]]), _=None))
    assert queued_res.status == "queued"
    assert dispatched == ["android.win-ok"]
    assert len(saved) == 1

    async def fake_load_agg(_scan_id):
        return {"items": saved[0][1], "created_at": 9999999999.0}

    monkeypatch.setattr(devices, "_load_aggregate_scan", fake_load_agg)
    monkeypatch.setattr(
        devices,
        "_read_scan_result",
        lambda _sub_id: ("SUCCESS", {"status": "completed", "count": 1}),
    )

    status_res = asyncio.run(devices.get_scan_status(scan_id=queued_res.scan_id, db=_DB(rows=[[latest]]), _=None))
    assert status_res.status == "partial_failed"
    assert status_res.completed_workers == 1
    assert status_res.failed_workers == 1


def test_match_image_preview_enforces_project_access_for_object_template(monkeypatch):
    import base64
    import io

    from PIL import Image

    async def deny(_db, _user, project_id, _role):
        raise HTTPException(status_code=403, detail=f"no access to project {project_id}")

    monkeypatch.setattr(devices, "assert_project_access", deny)
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(255, 255, 255)).save(buf, format="PNG")
    screenshot = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            devices.match_image_preview_endpoint(
                device_id=7,
                body=devices.MatchImagePreviewIn(
                    project_id=1,
                    image_object_name="visuals/template.png",
                    screenshot_base64=screenshot,
                ),
                db=_DB(),
                current_user=SimpleNamespace(id=1),
            )
        )

    assert exc.value.status_code == 403


def test_match_image_preview_routes_screenshot_via_device_mirror_worker(monkeypatch):
    import io
    from PIL import Image
    from app.api.v1 import device_mirror

    buf = io.BytesIO()
    Image.new("RGB", (60, 60), color=(255, 255, 255)).save(buf, format="PNG")
    png = buf.getvalue()

    captured = {}
    dev = _device(7)
    dev.worker_id = "win-w7"
    monkeypatch.setattr(devices.settings, "ANDROID_MULTI_NODE_ENABLED", True)

    async def fake_online(device_id, _db):
        captured["online_id"] = device_id
        return dev

    async def fake_shot(serial, *, worker_id=None):
        captured["shot"] = (serial, worker_id)
        return png

    monkeypatch.setattr(device_mirror, "_get_online_device", fake_online)
    monkeypatch.setattr(device_mirror, "_screenshot", fake_shot)

    res = asyncio.run(
        devices.match_image_preview_endpoint(
            device_id=7,
            body=devices.MatchImagePreviewIn(
                project_id=1,
                template_base64=f"data:image/png;base64,{__import__('base64').b64encode(png).decode('ascii')}",
            ),
            db=_DB(),
            current_user=SimpleNamespace(id=1),
        )
    )
    assert captured["online_id"] == 7
    assert captured["shot"] == ("serial-7", "win-w7")
    assert "status" in res


def test_reboot_device_releases_lease_and_marks_offline_after_success(monkeypatch):
    dev = _device(12, status=DeviceStatus.online)
    dev.worker_id = "win-w1"
    events = []

    class _RebootDB(_DB):
        async def get(self, model, pk, **_kwargs):
            return await super().get(model, pk)

    db = _RebootDB(objects={("Device", 12): dev})
    monkeypatch.setattr(
        devices,
        "acquire_device_lease",
        lambda *_a, **_kw: asyncio.sleep(0, result=SimpleNamespace(lease_token="tok-reboot")),
    )
    monkeypatch.setattr(
        devices,
        "_maintenance_operation",
        lambda *_a, **_kw: asyncio.sleep(0, result={"ok": True}),
    )

    async def fake_release(_db, device_id, token):
        events.append(("release", device_id, token))
        return True

    async def fake_audit(_db, **kwargs):
        events.append(("audit", kwargs["detail"], kwargs["raise_on_error"]))

    monkeypatch.setattr(devices, "release_device_lease", fake_release)
    monkeypatch.setattr(devices, "write_audit_log", fake_audit)

    res = asyncio.run(
        devices.reboot_device(
            device_id=12,
            db=db,
            current_user=SimpleNamespace(id=1, username="admin"),
        )
    )

    assert res == {"device_id": 12, "status": "reboot_requested"}
    assert events[0] == ("release", 12, "tok-reboot")
    assert events[1][0] == "audit"
    assert "result=ok" in events[1][1]
    assert events[1][2] is True
    assert len(db.executed) == 1  # conditional UPDATE devices SET status = offline
    assert db.commits == 3  # acquire + release/offline + audit log in independent tx


def test_reboot_device_commits_lease_and_offline_before_audit_failure(monkeypatch):
    dev = _device(14, status=DeviceStatus.online)
    dev.worker_id = "win-w1"

    class _RebootDB(_DB):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.rollbacks = 0

        async def get(self, model, pk, **_kwargs):
            return await super().get(model, pk)

        async def rollback(self):
            self.rollbacks += 1

    db = _RebootDB(objects={("Device", 14): dev})
    monkeypatch.setattr(
        devices,
        "acquire_device_lease",
        lambda *_a, **_kw: asyncio.sleep(0, result=SimpleNamespace(lease_token="tok-audit-fail")),
    )
    monkeypatch.setattr(
        devices,
        "_maintenance_operation",
        lambda *_a, **_kw: asyncio.sleep(0, result={"ok": True}),
    )
    monkeypatch.setattr(devices, "release_device_lease", lambda *_a, **_kw: asyncio.sleep(0, result=True))

    async def fail_audit(*_a, **_kw):
        raise RuntimeError("audit db down")

    monkeypatch.setattr(devices, "write_audit_log", fail_audit)

    with pytest.raises(RuntimeError, match="audit db down"):
        asyncio.run(
            devices.reboot_device(
                device_id=14,
                db=db,
                current_user=SimpleNamespace(id=1, username="admin"),
            )
        )

    assert len(db.executed) == 1
    assert db.commits == 2  # acquire + release/offline committed before audit failure
    assert db.rollbacks == 1


def test_reboot_device_preserves_primary_error_and_skips_offline_update_on_failure(monkeypatch):
    dev = _device(13, status=DeviceStatus.online)
    dev.worker_id = "local"
    audits = []

    class _RebootDB(_DB):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.rollbacks = 0

        async def get(self, model, pk, **_kwargs):
            return await super().get(model, pk)

        async def rollback(self):
            self.rollbacks += 1

    db = _RebootDB(objects={("Device", 13): dev})
    monkeypatch.setattr(
        devices,
        "acquire_device_lease",
        lambda *_a, **_kw: asyncio.sleep(0, result=SimpleNamespace(lease_token="tok-fail")),
    )

    async def fail_reboot(*_a, **_kw):
        raise HTTPException(status_code=503, detail="adb reboot failed")

    async def fail_release(*_a, **_kw):
        raise RuntimeError("lease cleanup boom")

    async def fake_audit(_db, **kwargs):
        audits.append(kwargs)

    monkeypatch.setattr(devices, "_maintenance_operation", fail_reboot)
    monkeypatch.setattr(devices, "release_device_lease", fail_release)
    monkeypatch.setattr(devices, "write_audit_log", fake_audit)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            devices.reboot_device(
                device_id=13,
                db=db,
                current_user=SimpleNamespace(id=1, username="admin"),
            )
        )

    assert exc.value.status_code == 503
    assert db.executed == []  # must NOT mark device offline when reboot failed
    assert db.rollbacks == 1
    assert audits == []  # release failed before audit, primary error preserved
