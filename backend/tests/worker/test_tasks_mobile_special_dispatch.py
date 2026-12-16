"""tasks_mobile_special Celery 任务体单元缝测试（此前 26%）。

沿用 test_tasks_execution_chain 的约定：导入前 stub celery/redis/tracing 等基础设施，
run_async 换成真正 asyncio.run；AsyncSessionLocal 用 FakeDB 工厂替换；
executor 路由与 .delay 边界按测试注入；config 合并/设备解析/调度重排走真实现。
"""

import asyncio
from contextlib import nullcontext
import importlib
import sys
import types
from unittest.mock import AsyncMock, Mock

import pytest


_REAL_BOOTSTRAP = importlib.import_module("app.models.bootstrap")


class _FakeCeleryApp:
    def task(self, *args, **kwargs):
        def decorator(func):
            func.delay = lambda *a, **kw: None
            return func

        return decorator


sys.modules["app.worker.celery_app"] = types.SimpleNamespace(celery_app=_FakeCeleryApp())
sys.modules["app.models.bootstrap"] = types.SimpleNamespace(load_all_models=lambda: None)
sys.modules["app.core.redis_client"] = types.SimpleNamespace(publish_run_event=None)
sys.modules["app.worker.async_runner"] = types.SimpleNamespace(run_async=lambda coro: asyncio.run(coro))
sys.modules.pop("app.worker.tasks_mobile_special", None)

tms = importlib.import_module("app.worker.tasks_mobile_special")

sys.modules["app.models.bootstrap"] = _REAL_BOOTSTRAP
_REAL_BOOTSTRAP.load_all_models()

from app.core.config import settings  # noqa: E402
from app.models.mobile_special import RunStatus, TaskType, TriggerType  # noqa: E402


class _Obj(types.SimpleNamespace):
    def __getattr__(self, name):
        return None


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeControlClient:
    def get(self, _key):
        return None

    def delete(self, _key):
        return 1

    def close(self):
        return None


class _FakeDB:
    def __init__(self, objects=None, execute_rows=None):
        self.objects = dict(objects or {})
        self.execute_rows = list(execute_rows or [])
        self.added = []
        self.executed = []
        self.commits = 0
        self.claim_count = 1
        self._next_id = 800

    async def get(self, model, pk):
        return self.objects.get((model.__name__, pk))

    def add(self, obj):
        if not getattr(obj, "id", None):
            obj.id = self._next_id
            self._next_id += 1
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def flush(self):
        return None

    async def refresh(self, obj, **kwargs):
        return None

    async def scalar(self, query):
        if not query.is_update:
            return 0
        self.executed.append(query)
        run = next((obj for (model, _), obj in self.objects.items() if model == "MobileSpecialRun"), None)
        if run is None or run.status != RunStatus.pending:
            return None
        run.status = RunStatus.running
        return run

    async def execute(self, query):
        self.executed.append(query)
        if query.is_update:
            return _Obj(rowcount=self.claim_count)
        rows = self.execute_rows.pop(0) if self.execute_rows else []
        return _FakeResult(rows)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def _install_session(monkeypatch, db):
    monkeypatch.setattr(sys.modules["app.core.database"], "AsyncSessionLocal", lambda: db, raising=False)


@pytest.fixture(autouse=True)
def _force_local_mobile_special_mode(monkeypatch):
    """仓库 .env 默认开启多节点；本文件按本地设备/租约/调度分支断言。"""
    monkeypatch.setattr(settings, "ANDROID_MULTI_NODE_ENABLED", False)


def _events(monkeypatch):
    recorded = []

    async def publish(run_id, payload, **_kwargs):
        recorded.append(payload)

    monkeypatch.setattr(tms, "publish_run_event", publish)
    return recorded


@pytest.fixture(autouse=True)
def _stub_device_lease(monkeypatch):
    """任务路由测试只验证执行分发，设备租约由独立服务测试覆盖。"""

    async def acquire(_db, _device_id, **_kwargs):
        return _Obj(lease_token="test-device-lease-token")

    async def release(_db, _device_id, _lease_token):
        return True

    monkeypatch.setattr(tms, "acquire_device_lease", acquire)
    monkeypatch.setattr(tms, "release_device_lease", release)


@pytest.fixture(autouse=True)
def _stub_control_client(monkeypatch):
    """任务路由测试不得连接开发机上的真实 Redis。"""

    monkeypatch.setattr(tms, "create_control_client", lambda: _FakeControlClient())


@pytest.fixture(autouse=True)
def _stub_execution_run_lease(monkeypatch):
    """租约本身由 service 单测覆盖；这里隔离任务体的异步数据库缝。"""

    monkeypatch.setattr(tms, "execution_run_lease", lambda *_args, **_kwargs: nullcontext())


# ── 纯 helper ───────────────────────────────────────────────


def test_merge_run_config_overlays_run_over_task():
    assert tms._merge_run_config({"a": 1, "b": 2}, {"b": 9, "c": 3}) == {"a": 1, "b": 9, "c": 3}
    assert tms._merge_run_config(None, None) == {}


def test_resolve_run_device_id_precedence():
    # config.device_id (int) 优先
    assert tms._resolve_run_device_id(_Obj(config_snapshot={"device_id": 5}, device_id=7), _Obj(device_id=9)) == 5
    # 其次 run.device_id
    assert tms._resolve_run_device_id(_Obj(config_snapshot={}, device_id=7), _Obj(device_id=9)) == 7
    # 最后 task.device_id
    assert tms._resolve_run_device_id(_Obj(config_snapshot={}, device_id=None), _Obj(device_id=9)) == 9


def test_resolve_run_app_package_precedence():
    assert (
        tms._resolve_run_app_package(_Obj(config_snapshot={"app_package": "a"}, app_package="b"), _Obj(app_package="c"))
        == "a"
    )
    assert tms._resolve_run_app_package(_Obj(config_snapshot={}, app_package="b"), _Obj(app_package="c")) == "b"
    assert tms._resolve_run_app_package(_Obj(config_snapshot={}, app_package=None), _Obj(app_package="c")) == "c"


def test_get_device_serial(monkeypatch):
    from app.models.device import Device

    db = _FakeDB({("Device", 3): _Obj(id=3, serial="emu-5554")})
    assert asyncio.run(tms._get_device_serial(db, 3)) == "emu-5554"
    assert asyncio.run(tms._get_device_serial(db, None)) is None
    assert asyncio.run(tms._get_device_serial(_FakeDB(), 404)) is None
    assert Device  # 真模型可导入


def test_safe_publish_swallows_failure(monkeypatch):
    async def broken(_run_id, _payload):
        raise RuntimeError("redis down")

    monkeypatch.setattr(tms, "publish_run_event", broken)
    asyncio.run(tms._safe_publish_run_event(1, {"type": "run_status"}))


# ── run_mobile_special_task ─────────────────────────────────


def _run(run_id=10, task_id=1, **overrides):
    values = dict(
        id=run_id,
        task_id=task_id,
        status=RunStatus.pending,
        config_snapshot={},
        device_id=None,
        app_package=None,
        device_serial=None,
    )
    values.update(overrides)
    return _Obj(**values)


def _task(task_id=1, task_type=TaskType.performance, **overrides):
    values = dict(
        id=task_id, task_type=task_type, config_json={"interval_seconds": 5}, device_id=77, app_package="com.acme"
    )
    values.update(overrides)
    return _Obj(**values)


def test_run_task_returns_when_run_missing(monkeypatch):
    db = _FakeDB()
    _install_session(monkeypatch, db)

    tms.run_mobile_special_task(None, 404)

    assert db.commits == 0


@pytest.mark.parametrize("status", [RunStatus.running, RunStatus.completed, RunStatus.failed, RunStatus.stopped])
def test_duplicate_delivery_leaves_existing_run_and_cancel_signal_alone(monkeypatch, status):
    run = _run(status=status, summary_json={"original": True})
    db = _FakeDB({("MobileSpecialRun", 10): run})
    _install_session(monkeypatch, db)
    clear = Mock()
    monkeypatch.setattr(tms, "clear_cancel_request", clear)
    monkeypatch.setattr(tms, "is_cancel_requested", lambda *args, **kwargs: True)

    tms.run_mobile_special_task(None, 10)

    assert run.status == status and run.summary_json == {"original": True}
    assert not db.added and not db.commits
    clear.assert_not_called()


def test_execution_lease_conflict_keeps_cancel_signal_for_owner(monkeypatch):
    client = Mock()
    monkeypatch.setattr(tms, "create_control_client", lambda: client)
    monkeypatch.setattr(tms, "execution_run_lease", Mock(side_effect=tms.ExecutionLeaseConflict("busy")))
    db = _FakeDB({("MobileSpecialRun", 10): _run()})
    _install_session(monkeypatch, db)

    tms.run_mobile_special_task(None, 10)

    assert not db.executed and not db.commits
    client.delete.assert_not_called()
    client.close.assert_called_once()


def test_concurrent_deliveries_claim_pending_run_once(monkeypatch, tmp_path):
    """绕过执行租约，直接验证数据库的状态竞争和终态重投。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.models.mobile_special import DeviceScopeType, MobileRunEvent, MobileSpecialRun, MobileSpecialTask
    from app.services import mobile_special_artifacts
    from app.services.mobile_special import preflight

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'runs.db'}", poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(sys.modules["app.core.database"], "AsyncSessionLocal", sessions)
    _events(monkeypatch)
    monkeypatch.setattr(tms, "clear_cancel_request", Mock())
    monkeypatch.setattr(preflight, "run_android_preflight", AsyncMock(return_value={}))
    monkeypatch.setattr(mobile_special_artifacts, "capture_mobile_run_artifacts", AsyncMock())

    async def setup():
        async with engine.begin() as conn:
            for model in (MobileSpecialTask, MobileSpecialRun, MobileRunEvent):
                await conn.run_sync(model.__table__.create)
        async with sessions() as db:
            db.add(
                MobileSpecialTask(
                    id=1,
                    name="once",
                    project_id=1,
                    task_type=TaskType.performance,
                    device_scope_type=DeviceScopeType.single_device,
                )
            )
            db.add(
                MobileSpecialRun(
                    id=10, task_id=1, task_type=TaskType.performance, config_snapshot={"_schedule_identity": "current"}
                )
            )
            await db.commit()

    async def execute(db, run, **kwargs):
        assert run.status == RunStatus.running
        run.status = RunStatus.completed
        await db.commit()

    executor = AsyncMock(side_effect=execute)
    monkeypatch.setitem(sys.modules, "app.worker.executors", types.SimpleNamespace(run_mobile_special_perf=executor))
    ready = Barrier(2, timeout=10)

    def deliver():
        ready.wait()
        tms.run_mobile_special_task(_Obj(request=_Obj(headers={"atp_run_identity": "current"})), 10)

    try:
        asyncio.run(setup())
        tms.run_mobile_special_task(_Obj(request=_Obj(headers={"atp_run_identity": "obsolete"})), 10)
        executor.assert_not_awaited()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(deliver) for _ in range(2)]
            for future in futures:
                future.result()
        tms.run_mobile_special_task(None, 10)
        preflight.run_android_preflight.assert_awaited_once()
        executor.assert_awaited_once()
        tms.clear_cancel_request.assert_called_once()
    finally:
        asyncio.run(engine.dispose())


@pytest.mark.parametrize("cancel_during_lease", [False, True])
def test_cancel_before_preflight_skips_device_io_and_releases_lease(monkeypatch, cancel_during_lease):
    from app.services import mobile_special_artifacts
    from app.services.mobile_special import preflight

    run = _run(device_id=77, device_serial="USB")
    db = _FakeDB({("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): _task()})
    _install_session(monkeypatch, db)
    cancelled = not cancel_during_lease

    async def acquire(*args, **kwargs):
        nonlocal cancelled
        cancelled = True
        return _Obj(lease_token="test")

    monkeypatch.setattr(tms, "is_cancel_requested", lambda *args, **kwargs: cancelled)
    monkeypatch.setattr(tms, "acquire_device_lease", acquire)
    monkeypatch.setattr(tms, "release_device_lease", AsyncMock())
    monkeypatch.setattr(tms, "clear_cancel_request", Mock())
    monkeypatch.setattr(preflight, "run_android_preflight", AsyncMock())
    monkeypatch.setattr(preflight, "run_android_postflight", AsyncMock())
    monkeypatch.setattr(mobile_special_artifacts, "capture_mobile_run_artifacts", AsyncMock())

    tms.run_mobile_special_task(None, 10)

    assert run.status == RunStatus.stopped and run.finished_at is not None
    assert tms.release_device_lease.await_count == int(cancel_during_lease)
    preflight.run_android_preflight.assert_not_awaited()
    preflight.run_android_postflight.assert_not_awaited()
    mobile_special_artifacts.capture_mobile_run_artifacts.assert_not_awaited()
    tms.clear_cancel_request.assert_called_once()


@pytest.mark.parametrize("raises", [False, True])
def test_stop_during_preflight_prevents_executor_and_preserves_stop(monkeypatch, raises):
    from app.services import mobile_special_artifacts
    from app.services.mobile_special import preflight

    run = _run(device_id=77, device_serial="USB")
    db = _FakeDB({("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): _task()})
    _install_session(monkeypatch, db)
    _events(monkeypatch)
    executor = AsyncMock()
    monkeypatch.setitem(sys.modules, "app.worker.executors", types.SimpleNamespace(run_mobile_special_perf=executor))

    async def stop(**kwargs):
        run.status = RunStatus.stopped
        if raises:
            raise RuntimeError("preflight interrupted")
        return {}

    monkeypatch.setattr(preflight, "run_android_preflight", stop)
    monkeypatch.setattr(preflight, "run_android_postflight", AsyncMock())
    monkeypatch.setattr(mobile_special_artifacts, "capture_mobile_run_artifacts", AsyncMock())
    monkeypatch.setattr(tms, "release_device_lease", AsyncMock())

    tms.run_mobile_special_task(None, 10)

    executor.assert_not_awaited()
    tms.release_device_lease.assert_awaited_once()
    assert run.status == RunStatus.stopped


def test_run_task_records_device_lease_conflict_in_timeline(monkeypatch):
    run = _run(device_id=77)
    task = _task()
    db = _FakeDB({("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): task})
    _install_session(monkeypatch, db)
    events = _events(monkeypatch)

    async def conflict(*_args, **_kwargs):
        raise tms.DeviceLeaseConflict("设备已被其他任务占用")

    monkeypatch.setattr(tms, "acquire_device_lease", conflict)
    tms.run_mobile_special_task(None, 10)

    assert run.status is RunStatus.failed
    lease_events = [item for item in db.added if item.__class__.__name__ == "MobileRunEvent"]
    assert any(item.event_type == "device_lease" and item.level == "error" for item in lease_events)
    assert events[-1]["type"] == "completed" and events[-1]["status"] == "failed"


def test_run_task_fails_when_task_missing(monkeypatch):
    run = _run()
    db = _FakeDB({("MobileSpecialRun", 10): run})
    _install_session(monkeypatch, db)

    tms.run_mobile_special_task(None, 10)

    assert run.status is RunStatus.failed
    assert run.summary_json["error_message"] == "Task not found"


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, 900),
        ({"device_lease_ttl_seconds": 1200}, 1200),
        ({"duration_seconds": 60}, 900),
        ({"duration_seconds": 3600}, 3600 + tms.MOBILE_SPECIAL_LEASE_MARGIN_SECONDS),
        ({"duration_seconds": 3600, "device_lease_ttl_seconds": 7200}, 7200),
        ({"duration_seconds": "bad", "device_lease_ttl_seconds": None}, 900),
    ],
)
def test_mobile_special_lease_ttl_covers_the_planned_duration(config, expected):
    assert tms._mobile_special_lease_ttl(config) == expected


def test_run_task_leases_the_device_for_the_planned_duration(monkeypatch):
    # 专项运行期间不续租：租约不覆盖计划时长时会中途被回收，设备显示空闲、可再次触发。
    run = _run(device_id=77)
    task = _task(config_json={"interval_seconds": 5, "duration_seconds": 3600})
    db = _FakeDB({("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): task})
    _install_session(monkeypatch, db)
    _events(monkeypatch)
    captured = {}

    async def acquire(*_args, **kwargs):
        captured.update(kwargs)
        raise tms.DeviceLeaseConflict("stop right after the lease request")

    monkeypatch.setattr(tms, "acquire_device_lease", acquire)
    tms.run_mobile_special_task(None, 10)

    assert captured["ttl_seconds"] == 3600 + tms.MOBILE_SPECIAL_LEASE_MARGIN_SECONDS


@pytest.mark.parametrize(
    ("task_type", "executor_name"),
    [
        (TaskType.performance, "run_mobile_special_perf"),
        (TaskType.stability, "run_mobile_special_stability"),
        (TaskType.fluency, "run_mobile_special_fluency"),
    ],
)
def test_run_task_routes_to_executor_by_type(monkeypatch, task_type, executor_name):
    run = _run()
    task = _task(task_type=task_type)
    db = _FakeDB({("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): task})
    _install_session(monkeypatch, db)
    events = _events(monkeypatch)
    dispatched = []
    cancel_checks = []
    recorders = []

    async def fake_executor(_db, run_obj, **kwargs):
        dispatched.append(run_obj.id)
        cancel_checks.append(kwargs.get("cancel_check"))
        recorders.append(kwargs.get("recorder"))

    monkeypatch.setitem(
        sys.modules,
        "app.worker.executors",
        types.SimpleNamespace(**{executor_name: fake_executor}),
    )

    tms.run_mobile_special_task(None, 10)

    assert dispatched == [10]
    assert callable(cancel_checks[0])
    assert isinstance(recorders[0], tms.MobileRunEventRecorder)
    # config 合并 + 设备解析落到 run 上
    assert run.config_snapshot["interval_seconds"] == 5
    assert run.device_id == 77 and run.app_package == "com.acme"
    assert events[0]["type"] == "run_status"


def test_run_task_marks_failed_on_executor_exception(monkeypatch):
    run = _run()
    db = _FakeDB({("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): _task()})
    _install_session(monkeypatch, db)
    events = _events(monkeypatch)

    async def broken(_db, _run, **_kwargs):
        raise RuntimeError("device exploded")

    monkeypatch.setitem(sys.modules, "app.worker.executors", types.SimpleNamespace(run_mobile_special_perf=broken))

    tms.run_mobile_special_task(None, 10)

    assert run.status is RunStatus.failed
    assert "device exploded" in run.summary_json["error_message"]
    assert events[-1]["type"] == "completed" and events[-1]["status"] == "failed"


def test_run_task_resolves_device_serial_from_device(monkeypatch):
    run = _run(device_id=77)
    task = _task()
    db = _FakeDB(
        {("MobileSpecialRun", 10): run, ("MobileSpecialTask", 1): task, ("Device", 77): _Obj(id=77, serial="emu-9")}
    )
    _install_session(monkeypatch, db)
    _events(monkeypatch)

    async def fake_executor(_db, _run, **_kwargs):
        return None

    monkeypatch.setitem(
        sys.modules, "app.worker.executors", types.SimpleNamespace(run_mobile_special_perf=fake_executor)
    )

    tms.run_mobile_special_task(None, 10)

    assert run.device_serial == "emu-9"
    assert run.config_snapshot["device_serial"] == "emu-9"


# ── check_mobile_special_schedules ──────────────────────────


def test_check_schedules_triggers_due_task_and_advances(monkeypatch):
    task = _task(project_id=17, cron_expression="*/5 * * * *", next_run_at=None, schedule_enabled=True)
    db = _FakeDB(execute_rows=[[task]])
    _install_session(monkeypatch, db)
    publish = Mock()
    monkeypatch.setattr(tms.run_mobile_special_task, "delay", publish, raising=False)

    tms.check_mobile_special_schedules()

    publish.assert_not_called()
    created, intent = db.added
    assert intent.project_id == 17 and intent.run_id == created.id
    assert intent.task_name == "run_mobile_special_task" and intent.queue == "mobile_special"
    assert intent.run_identity == created.config_snapshot["_schedule_identity"]
    assert created.trigger_type is TriggerType.schedule
    assert db.executed[1].compile().params["next_run_at"] > task.last_run_at
    assert db.commits == 1


def test_check_schedules_disables_task_on_invalid_cron(monkeypatch):
    task = _task(cron_expression="not a cron", schedule_enabled=True)
    db = _FakeDB(execute_rows=[[task]])
    _install_session(monkeypatch, db)
    monkeypatch.setattr(tms.run_mobile_special_task, "delay", lambda rid: None, raising=False)

    tms.check_mobile_special_schedules()

    assert db.executed[1].compile().params["schedule_enabled"] is False
    assert not db.added


def test_bound_client_schedule_only_advances_cursor(monkeypatch):
    task = _task(cron_expression="*/5 * * * *", schedule_enabled=True)
    dev = _Obj(id=77, connection_mode="client_owned", client_id="desktop", status="offline")
    db = _FakeDB({("Device", 77): dev}, execute_rows=[[task]])
    _install_session(monkeypatch, db)
    tms.check_mobile_special_schedules()
    assert not db.added and db.commits == 1
    assert db.executed[1].compile().params["next_run_at"] is not None
    assert task.last_run_at is None


def test_competing_mobile_special_scanner_does_not_dispatch(monkeypatch):
    task = _task(cron_expression="*/5 * * * *", schedule_enabled=True)
    db = _FakeDB(execute_rows=[[task]])
    db.claim_count = 0
    _install_session(monkeypatch, db)
    tms.check_mobile_special_schedules()
    assert not db.added and task.last_run_at is None


def test_migrated_device_skips_minute_already_claimed_by_desktop(monkeypatch):
    task = _task(cron_expression="* * * * *", schedule_enabled=True)
    db = _FakeDB(execute_rows=[[task]])
    _install_session(monkeypatch, db)
    claim = AsyncMock(return_value=False)
    monkeypatch.setattr("app.services.desktop_runs.claim_server_schedule", claim)
    tms.check_mobile_special_schedules()
    claim.assert_awaited_once_with(db, task)
    assert not db.added and db.commits == 1


@pytest.mark.parametrize(
    "device_id,cron",
    [(None, "* * * * *"), (77, "* * * * * 15"), (77, "R(0-10) * * * *"), (77, "0 r * * *")],
)
def test_server_dispatch_for_serial_only_or_extended_schedules(monkeypatch, device_id, cron):
    task = _task(device_id=device_id, cron_expression=cron, schedule_enabled=True, config_json={"device_serial": "USB"})
    dev = _Obj(id=77, connection_mode="client_owned", client_id="desktop")
    db = _FakeDB({("Device", 77): dev, ("User", 4): _Obj(id=4)}, execute_rows=[[task]])
    _install_session(monkeypatch, db)
    dispatched = []

    async def target(*args, **kwargs):
        return "client:desktop", {
            "device_id": 77,
            "device_serial": "USB",
            "_target_client_id": "desktop",
            "owner_id": 4,
        }

    async def dispatch(db, **kwargs):
        assert db.commits == 0
        dispatched.append(kwargs["run"])
        await db.commit()

    monkeypatch.setattr("app.services.execution_routing.resolve_client_device_target", target)
    monkeypatch.setattr("app.services.desktop_client_service.enqueue_client_special_dispatch", dispatch)
    tms.check_mobile_special_schedules()
    assert len(dispatched) == 1 and dispatched == db.added
    assert db.commits == 1


def test_missing_schedule_owner_records_failure_without_borrowing_another_user(monkeypatch):
    task = _task(
        device_id=None, cron_expression="* * * * *", schedule_enabled=True, config_json={"device_serial": "USB"}
    )
    db = _FakeDB(execute_rows=[[task], [_Obj(id=999)]])
    _install_session(monkeypatch, db)

    async def target(*args, **kwargs):
        return "client:desktop", {"device_id": 77, "device_serial": "USB", "_target_client_id": "desktop"}

    monkeypatch.setattr("app.services.execution_routing.resolve_client_device_target", target)
    tms.check_mobile_special_schedules()
    assert db.commits == 1
    assert db.added[0].status == RunStatus.failed
    assert "派单用户" in db.added[0].summary_json["error_message"]


# ── cleanup_stale_mobile_special_runs ───────────────────────


def test_cleanup_stale_runs_issues_bulk_update(monkeypatch):
    db = _FakeDB()
    _install_session(monkeypatch, db)

    tms.cleanup_stale_mobile_special_runs()

    assert len(db.executed) == 1 and db.commits == 1
