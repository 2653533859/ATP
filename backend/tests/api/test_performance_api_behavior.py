import asyncio
import json
import sys
import types
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


async def _noop_async(*_args, **_kwargs):
    return None


def _noop_dependency(*_args, **_kwargs):
    return None


sys.modules["app.core.database"] = types.SimpleNamespace(get_db=lambda: None)
sys.modules["app.api.deps"] = types.SimpleNamespace(
    assert_project_access=_noop_async,
    get_current_user=lambda: None,
    require_engineer=lambda: None,
    require_project_access=lambda *_a, **_kw: _noop_dependency,
)


class _DelayRecorder:
    def __init__(self):
        self.calls: list[int] = []

    def delay(self, run_id: int):
        self.calls.append(run_id)


_delay_recorder = _DelayRecorder()
sys.modules["app.worker.tasks_performance"] = types.SimpleNamespace(
    run_performance_test=_delay_recorder,
)

from app.api.v1 import performance
from app.models.bootstrap import load_all_models
from app.models.performance import PerformanceMetricSample, PerformanceRun, PerformanceRunStatus, PerformanceTest
from app.models.performance_node import PerformanceNode
from app.schemas.performance import (
    PerformanceBaselineUpdate,
    PerformanceRunOut,
    PerformanceRunTrigger,
    PerformanceTrendOut,
    PerformanceScheduleUpdate,
    PerformanceTestCreate,
)
from app.services.performance_options import ENVIRONMENT_SNAPSHOT_KEY
from app.schemas.performance_node import PerformanceNodeCreate, PerformanceNodeUpdate

load_all_models()


@pytest.fixture(autouse=True)
def _bind_task_recorder(monkeypatch):
    """整套运行时 app.api.v1.performance 可能已被更早收集的文件以真实 Celery 任务导入，
    上面的 sys.modules 桩对已缓存模块无效；这里按属性替换，保证触发接口始终落到记录器而非真实 broker。"""
    monkeypatch.setattr(performance, "run_performance_test", _delay_recorder)


_uploaded_objects: list[tuple[str, bytes, str]] = []
performance.minio_client.ensure_bucket = lambda: None
performance.minio_client.upload_bytes = (
    lambda object_name, data, content_type="application/octet-stream": _uploaded_objects.append(
        (object_name, data, content_type)
    )
    or object_name
)
performance.minio_client.presigned_url = (
    lambda object_name, expires_seconds=3600: f"http://minio.test/{object_name}?exp={expires_seconds}"
)


class _User:
    id = 7
    username = "alice"


class _FakeDB:
    def __init__(self, objects=None, fail_commit: bool = False):
        self.objects = objects or {}
        self.fail_commit = fail_commit
        self.added = []
        self.commits = 0
        self.rollbacks = 0
        self.locked_gets = []

    async def get(self, model, pk, **kwargs):
        if kwargs.get("with_for_update"):
            self.locked_gets.append((model.__name__, pk))
        return self.objects.get(model.__name__, {}).get(pk)

    def add(self, obj):
        obj.id = 100 + len(self.added)
        now = datetime(2026, 5, 29, tzinfo=timezone.utc)
        obj.created_at = now
        obj.updated_at = now
        self.added.append(obj)

    async def commit(self):
        self.commits += 1
        if self.fail_commit:
            raise RuntimeError("duplicate")

    async def flush(self):
        return None

    async def rollback(self):
        self.rollbacks += 1

    async def refresh(self, obj):
        if getattr(obj, "created_at", None) is None:
            obj.created_at = datetime(2026, 5, 29, tzinfo=timezone.utc)
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = datetime(2026, 5, 29, tzinfo=timezone.utc)


class _IdempotencyResult:
    def __init__(self, value=None):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _IdempotencyDB(_FakeDB):
    def __init__(self, test, responses):
        super().__init__({"PerformanceTest": {test.id: test}})
        self.responses = list(responses)

    async def execute(self, _statement):
        value = self.responses.pop(0) if self.responses else None
        return _IdempotencyResult(value)


class _IdempotencyRaceDB(_IdempotencyDB):
    async def commit(self):
        self.commits += 1
        if self.commits == 1:
            from sqlalchemy.exc import IntegrityError

            raise IntegrityError("insert", {}, RuntimeError("duplicate idempotency key"))


class _DeleteNodeResult:
    def __init__(self, value=None):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _DeleteNodeDB(_FakeDB):
    def __init__(self, node, *, active_run_id=None, scheduled_test_id=None):
        super().__init__({"PerformanceNode": {node.id: node}})
        self.active_run_id = active_run_id
        self.scheduled_test_id = scheduled_test_id
        self.deleted = None
        self.executed = 0

    async def execute(self, _statement):
        self.executed += 1
        value = self.active_run_id if self.executed == 1 else self.scheduled_test_id
        return _DeleteNodeResult(value)

    async def delete(self, item):
        self.deleted = item


def _performance_test(test_id: int = 3):
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    return PerformanceTest(
        id=test_id,
        project_id=2,
        name="smoke",
        description=None,
        executor="k6",
        script_object_name="performance/scripts/smoke.js",
        default_options={"env": {"BASE_URL": "https://example.test"}, "vus": 5},
        creator_id=7,
        baseline_run_id=None,
        schedule_enabled=False,
        schedule_timezone="Asia/Shanghai",
        schedule_options={},
        created_at=now,
        updated_at=now,
    )


class _Upload:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content

    async def read(self, _size: int = -1):
        return self._content


def test_create_performance_test_persists_definition():
    db = _FakeDB()
    body = PerformanceTestCreate(
        project_id=2,
        name="homepage",
        script_object_name="performance/scripts/homepage.js",
        default_options={"vus": 3},
    )

    result = asyncio.run(performance.create_performance_test(body=body, db=db, user=_User()))

    assert result.id == 100
    assert result.project_id == 2
    assert result.creator_id == 7
    assert result.executor == "k6"
    assert db.commits == 1
    assert db.added == [result]


def test_create_performance_test_supports_locust_scripts():
    db = _FakeDB()
    body = PerformanceTestCreate(
        project_id=2,
        name="locust-homepage",
        executor="locust",
        script_object_name="performance/scripts/homepage.py",
        default_options={"users": 4, "run_time": "10s"},
    )

    result = asyncio.run(performance.create_performance_test(body=body, db=db, user=_User()))

    assert result.executor == "locust"
    assert result.script_object_name.endswith(".py")


def test_create_performance_test_supports_grpc_proto_and_validates_options():
    db = _FakeDB()
    body = PerformanceTestCreate(
        project_id=2,
        name="grpc-greeter",
        executor="grpc",
        script_object_name="performance/scripts/greeter.proto",
        default_options={
            "target": "api.example.test:50051",
            "service": "demo.v1.Greeter",
            "method": "SayHello",
            "request": {"name": "ATP"},
            "concurrency": 2,
            "iterations": 4,
        },
    )

    result = asyncio.run(performance.create_performance_test(body=body, db=db, user=_User()))

    assert result.executor == "grpc"
    assert result.script_object_name.endswith(".proto")


def test_list_performance_executors_exposes_ready_locust_and_grpc():
    result = asyncio.run(performance.list_performance_executors(_=None))
    by_name = {item.name: item for item in result}

    assert by_name["k6"].ready is True
    assert by_name["locust"].ready is True
    assert by_name["grpc"].ready is True
    assert by_name["jmeter"].ready is True


def test_upload_performance_script_supports_locust_extension():
    _uploaded_objects.clear()
    file = _Upload("locustfile.py", b"from locust import HttpUser")

    result = asyncio.run(
        performance.upload_performance_script(
            project_id=2,
            file=file,
            executor="locust",
            db=_FakeDB(),
            user=_User(),
        )
    )

    assert result.filename == "locustfile.py"
    assert result.script_object_name.endswith("-locustfile.py")
    assert _uploaded_objects[-1][2] == "text/x-python"


def test_upload_performance_script_supports_grpc_proto_extension():
    _uploaded_objects.clear()
    file = _Upload("greeter.proto", b'syntax = "proto3";')

    result = asyncio.run(
        performance.upload_performance_script(
            project_id=2,
            file=file,
            executor="grpc",
            db=_FakeDB(),
            user=_User(),
        )
    )

    assert result.filename == "greeter.proto"
    assert result.script_object_name.endswith("-greeter.proto")
    assert _uploaded_objects[-1][2] == "text/plain"


def test_upload_performance_script_supports_jmeter_extension():
    _uploaded_objects.clear()
    file = _Upload("smoke.jmx", b"<jmeterTestPlan />")

    result = asyncio.run(
        performance.upload_performance_script(
            project_id=2,
            file=file,
            executor="jmeter",
            db=_FakeDB(),
            user=_User(),
        )
    )

    assert result.filename == "smoke.jmx"
    assert _uploaded_objects[-1][2] == "application/xml"


def test_upload_performance_script_stores_project_scoped_object():
    _uploaded_objects.clear()
    db = _FakeDB()
    file = _Upload("homepage smoke.js", b"export default function () {}")

    result = asyncio.run(performance.upload_performance_script(project_id=2, file=file, db=db, user=_User()))

    assert result.filename == "homepage-smoke.js"
    assert result.size == len(b"export default function () {}")
    assert result.script_object_name.startswith("performance/scripts/2/")
    assert result.script_object_name.endswith("-homepage-smoke.js")
    assert _uploaded_objects == [
        (result.script_object_name, b"export default function () {}", "application/javascript")
    ]


def test_upload_performance_script_rejects_non_k6_extension():
    db = _FakeDB()
    file = _Upload("payload.txt", b"not js")

    try:
        asyncio.run(performance.upload_performance_script(project_id=2, file=file, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
    else:
        raise AssertionError("应拒绝非 js 脚本")


def test_create_performance_test_returns_409_on_duplicate_name():
    db = _FakeDB(fail_commit=True)
    body = PerformanceTestCreate(
        project_id=2,
        name="homepage",
        script_object_name="performance/scripts/homepage.js",
    )

    try:
        asyncio.run(performance.create_performance_test(body=body, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 409
        assert db.rollbacks == 1
    else:
        raise AssertionError("应返回 409")


def test_trigger_performance_run_merges_options_and_enqueues_task():
    _delay_recorder.calls.clear()
    test = _performance_test()
    db = _FakeDB({"PerformanceTest": {test.id: test}})
    body = PerformanceRunTrigger(
        environment_id=None,
        options={"env": {"TENANT": "acme"}, "duration": "30s"},
    )

    result = asyncio.run(performance.trigger_performance_run(test_id=test.id, body=body, db=db, user=_User()))

    assert isinstance(result, PerformanceRun)
    assert result.status == PerformanceRunStatus.pending.value
    assert result.project_id == 2
    assert result.environment_id is None
    assert result.triggered_by == 7
    assert result.options_snapshot == {
        "env": {"BASE_URL": "https://example.test", "TENANT": "acme"},
        "vus": 5,
        "duration": "30s",
    }
    assert _delay_recorder.calls == [result.id]


def test_trigger_performance_run_replays_same_idempotency_key_without_new_run():
    _delay_recorder.calls.clear()
    test = _performance_test()
    existing = types.SimpleNamespace(id=88, status=PerformanceRunStatus.running.value)
    db = _IdempotencyDB(test, [existing])

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(idempotency_key="ci-build-42"),
            db=db,
            user=_User(),
        )
    )

    assert result is existing
    assert db.added == []
    assert db.commits == 0


def test_trigger_performance_run_rejects_reused_key_with_different_request():
    from app.services.performance_idempotency import build_idempotency_fingerprint

    test = _performance_test()
    existing = types.SimpleNamespace(
        id=90,
        status=PerformanceRunStatus.running.value,
        idempotency_fingerprint=build_idempotency_fingerprint(
            source="manual",
            environment_id=None,
            performance_node_id=None,
            performance_node_ids=[],
            options={"vus": 1},
        ),
    )
    db = _IdempotencyDB(test, [existing])

    with pytest.raises(Exception) as caught:
        asyncio.run(
            performance.trigger_performance_run(
                test_id=test.id,
                body=PerformanceRunTrigger(idempotency_key="ci-build-conflict", options={"vus": 2}),
                db=db,
                user=_User(),
            )
        )

    assert caught.value.status_code == 409
    assert db.added == []


def test_trigger_performance_run_recovers_from_idempotency_insert_race():
    _delay_recorder.calls.clear()
    test = _performance_test()
    existing = types.SimpleNamespace(id=89, status=PerformanceRunStatus.pending.value)
    db = _IdempotencyRaceDB(test, [None, existing])

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(idempotency_key="ci-build-race"),
            db=db,
            user=_User(),
        )
    )

    assert result is existing
    assert db.rollbacks == 1
    assert _delay_recorder.calls == []


def test_trigger_performance_run_injects_environment_and_hides_secret_snapshot(monkeypatch):
    _delay_recorder.calls.clear()
    test = _performance_test()
    test.default_options = {"vus": 5}

    from app.models.environment import Environment, EnvVariable

    environment = Environment(id=9, project_id=2, name="测试环境")
    variables = [
        EnvVariable(env_id=9, key="TARGET_URL", value="https://api.example.test", is_secret=False),
        EnvVariable(env_id=9, key="API_TOKEN", value="encrypted", is_secret=True),
    ]

    class _EnvironmentDB(_FakeDB):
        async def execute(self, _statement):
            return _ListResult(variables)

    monkeypatch.setattr(
        performance.validation,
        "decrypt_env_vars",
        lambda _variables: {"TARGET_URL": "https://api.example.test", "API_TOKEN": "secret"},
    )
    db = _EnvironmentDB(
        {"PerformanceTest": {test.id: test}, "Environment": {environment.id: environment}},
    )

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(environment_id=9, options={"duration": "30s"}),
            db=db,
            user=_User(),
        )
    )

    assert result.environment_id == 9
    assert result.options_snapshot["vus"] == 5
    assert result.options_snapshot["duration"] == "30s"
    assert ENVIRONMENT_SNAPSHOT_KEY in result.options_snapshot
    assert "secret" not in str(result.options_snapshot)
    public = PerformanceRunOut.model_validate(result)
    assert public.model_dump()["options_snapshot"] == {"vus": 5, "duration": "30s"}
    assert _delay_recorder.calls == [result.id]


def test_trigger_performance_run_rejects_sensitive_direct_environment_overrides():
    test = _performance_test()
    db = _FakeDB({"PerformanceTest": {test.id: test}})
    body = PerformanceRunTrigger(options={"env": {"API_TOKEN": "secret"}})

    try:
        asyncio.run(performance.trigger_performance_run(test_id=test.id, body=body, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
        assert "敏感变量" in exc.detail  # type: ignore[attr-defined]
    else:
        raise AssertionError("敏感变量不应直接写入压测参数")


def test_trigger_performance_run_rejects_vus_over_limit(monkeypatch):
    monkeypatch.setattr(performance.settings, "PERFORMANCE_MAX_VUS", 10)
    test = _performance_test()
    db = _FakeDB({"PerformanceTest": {test.id: test}})
    body = PerformanceRunTrigger(options={"vus": 11})

    try:
        asyncio.run(performance.trigger_performance_run(test_id=test.id, body=body, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
        assert "VUs" in exc.detail  # type: ignore[attr-defined]
    else:
        raise AssertionError("应拒绝超限 VUs")


def test_trigger_performance_run_rejects_duration_over_limit(monkeypatch):
    monkeypatch.setattr(performance.settings, "PERFORMANCE_MAX_DURATION_SECONDS", 60)
    test = _performance_test()
    db = _FakeDB({"PerformanceTest": {test.id: test}})
    body = PerformanceRunTrigger(options={"duration": "2m"})

    try:
        asyncio.run(performance.trigger_performance_run(test_id=test.id, body=body, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
        assert "duration" in exc.detail  # type: ignore[attr-defined]
    else:
        raise AssertionError("应拒绝超限 duration")


def test_trigger_performance_run_rejects_target_outside_allowlist(monkeypatch):
    monkeypatch.setattr(performance.settings, "PERFORMANCE_TARGET_ALLOWLIST", "example.test")
    test = _performance_test()
    db = _FakeDB({"PerformanceTest": {test.id: test}})
    body = PerformanceRunTrigger(options={"env": {"TARGET_URL": "https://evil.test/api"}})

    try:
        asyncio.run(performance.trigger_performance_run(test_id=test.id, body=body, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
        assert "allowlist" in exc.detail  # type: ignore[attr-defined]
    else:
        raise AssertionError("应拒绝非 allowlist 目标")


def test_trigger_performance_run_allows_allowlisted_subdomain(monkeypatch):
    _delay_recorder.calls.clear()
    monkeypatch.setattr(performance.settings, "PERFORMANCE_TARGET_ALLOWLIST", "example.test")
    test = _performance_test()
    test.default_options = {"env": {"BASE_URL": "https://api.example.test"}, "vus": 1}
    db = _FakeDB({"PerformanceTest": {test.id: test}})

    result = asyncio.run(
        performance.trigger_performance_run(test_id=test.id, body=PerformanceRunTrigger(), db=db, user=_User())
    )

    assert result.options_snapshot["env"]["BASE_URL"] == "https://api.example.test"
    assert _delay_recorder.calls == [result.id]


def test_trigger_performance_run_404_when_definition_missing():
    db = _FakeDB({"PerformanceTest": {}})
    body = PerformanceRunTrigger()

    try:
        asyncio.run(performance.trigger_performance_run(test_id=404, body=body, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 404
    else:
        raise AssertionError("应返回 404")


def test_stop_performance_run_marks_running_run_as_cancelling(monkeypatch):
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    run = PerformanceRun(
        id=6,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.running.value,
        options_snapshot={"duration": "30s"},
        summary={},
        created_at=now,
        updated_at=now,
    )
    db = _FakeDB({"PerformanceRun": {run.id: run}})
    requested: list[int] = []
    monkeypatch.setattr(performance, "request_cancel", requested.append)

    result = asyncio.run(performance.stop_performance_run(run_id=run.id, db=db, user=_User()))

    assert result is run
    assert requested == [run.id]
    assert run.status == PerformanceRunStatus.cancelling.value
    assert run.error_message == "正在停止压测"
    assert run.finished_at is None
    assert db.commits == 1
    assert db.locked_gets == [("PerformanceRun", run.id)]


def test_stop_performance_run_finishes_pending_run_as_cancelled(monkeypatch):
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    run = PerformanceRun(
        id=7,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.pending.value,
        options_snapshot={},
        summary={},
        created_at=now,
        updated_at=now,
    )
    db = _FakeDB({"PerformanceRun": {run.id: run}})
    monkeypatch.setattr(performance, "request_cancel", lambda _run_id: None)

    asyncio.run(performance.stop_performance_run(run_id=run.id, db=db, user=_User()))

    assert run.status == PerformanceRunStatus.cancelled.value
    assert run.finished_at is not None
    assert db.locked_gets == [("PerformanceRun", run.id)]


def test_stop_performance_run_cascades_to_shards(monkeypatch):
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    parent = PerformanceRun(
        id=20,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.running.value,
        options_snapshot={},
        summary={"shard_ids": [21, 22]},
        created_at=now,
        updated_at=now,
    )
    running = PerformanceRun(
        id=21,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.running.value,
        options_snapshot={},
        summary={"shard_index": 0},
        parent_run_id=20,
    )
    pending = PerformanceRun(
        id=22,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.pending.value,
        options_snapshot={},
        summary={"shard_index": 1},
        parent_run_id=20,
    )
    db = _FakeDB({"PerformanceRun": {20: parent, 21: running, 22: pending}})
    requested: list[int] = []
    monkeypatch.setattr(performance, "request_cancel", requested.append)

    result = asyncio.run(performance.stop_performance_run(run_id=20, db=db, user=_User()))

    assert result is parent
    assert requested == [21]
    assert parent.status == PerformanceRunStatus.cancelling.value
    assert running.status == PerformanceRunStatus.cancelling.value
    assert pending.status == PerformanceRunStatus.cancelled.value
    assert pending.finished_at is not None
    assert db.locked_gets == [("PerformanceRun", 20), ("PerformanceRun", 21), ("PerformanceRun", 22)]


@pytest.mark.parametrize(
    "run_status",
    [
        PerformanceRunStatus.success.value,
        PerformanceRunStatus.failed.value,
        PerformanceRunStatus.cancelled.value,
        PerformanceRunStatus.cancelling.value,
    ],
)
def test_stop_performance_run_rejects_non_stoppable_run(monkeypatch, run_status):
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    run = PerformanceRun(
        id=8,
        performance_test_id=3,
        project_id=2,
        status=run_status,
        options_snapshot={},
        summary={},
        created_at=now,
        updated_at=now,
    )
    db = _FakeDB({"PerformanceRun": {run.id: run}})
    monkeypatch.setattr(performance, "request_cancel", lambda _run_id: pytest.fail("stop must not be requested"))

    with pytest.raises(Exception) as caught:
        asyncio.run(performance.stop_performance_run(run_id=run.id, db=db, user=_User()))
    assert caught.value.status_code == 409
    assert caught.value.detail == f"performance 任务当前状态为 {run_status}：当前状态不支持停止"
    assert db.commits == 0


def _performance_run_for_export(run_id: int = 10):
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    return PerformanceRun(
        id=run_id,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.failed.value,
        options_snapshot={
            "vus": 5,
            "env": {"TARGET_URL": "https://example.test", "API_TOKEN": "secret"},
            ENVIRONMENT_SNAPSHOT_KEY: {"API_TOKEN": "ciphertext"},
        },
        summary={
            "rps": 12.5,
            "p95_ms": 620,
            "p99_ms": 900,
            "error_rate": 0.02,
            "thresholds": {
                "http_req_duration": {"p(95)<500": {"ok": False}},
                "http_req_failed": {"rate<0.01": {"ok": True}},
            },
        },
        error_message="threshold failed",
        created_at=now,
        updated_at=now,
        started_at=now,
        finished_at=now,
        duration_ms=30000,
    )


@pytest.mark.parametrize(
    ("executor_options", "expected_seconds"),
    [({"run_time": "30s"}, 30), ({"duration_seconds": 45}, 45)],
)
def test_performance_progress_estimate_supports_non_k6_duration_options(executor_options, expected_seconds):
    from app.schemas.performance import _expected_duration_seconds

    run = _performance_run_for_export()
    run.status = PerformanceRunStatus.running.value
    run.options_snapshot = executor_options
    run.started_at = datetime.now(timezone.utc) - timedelta(seconds=expected_seconds / 2)

    result = PerformanceRunOut.model_validate(run)

    assert _expected_duration_seconds(executor_options) == expected_seconds
    assert 40 <= result.progress_percent <= 60


def test_export_performance_run_json_is_safe_and_contains_gate():
    run = _performance_run_for_export()
    db = _FakeDB({"PerformanceRun": {run.id: run}})

    response = asyncio.run(performance.export_performance_run_json(run_id=run.id, db=db, user=_User()))
    payload = json.loads(response.body)

    assert response.media_type == "application/json"
    assert payload["threshold_gate"] == {"status": "failed", "total": 2, "passed": 1, "failed": 1}
    assert payload["performance_gate"]["status"] == "failed"
    assert payload["thresholds"] == [
        {"metric": "http_req_duration", "rule": "p(95)<500", "ok": False},
        {"metric": "http_req_failed", "rule": "rate<0.01", "ok": True},
    ]
    exported_snapshot = payload["run"]["options_snapshot"]
    assert ENVIRONMENT_SNAPSHOT_KEY not in exported_snapshot
    assert "API_TOKEN" not in exported_snapshot["env"]


def test_export_performance_run_csv_contains_summary_and_threshold_rows():
    run = _performance_run_for_export(11)
    db = _FakeDB({"PerformanceRun": {run.id: run}})

    response = asyncio.run(performance.export_performance_run_csv(run_id=run.id, db=db, user=_User()))
    content = response.body.decode("utf-8-sig")

    assert response.media_type == "text/csv"
    assert "run_id,performance_test_id,status" in content
    assert "11,3,failed" in content
    assert "http_req_duration,p(95)<500,False" in content
    assert "http_req_failed,rate<0.01,True" in content


def test_get_performance_run_raw_result_returns_presigned_url():
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    run = PerformanceRun(
        id=8,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={},
        raw_result_object_name="performance/runs/8/summary.json",
        created_at=now,
        updated_at=now,
    )
    db = _FakeDB({"PerformanceRun": {run.id: run}})

    result = asyncio.run(performance.get_performance_run_raw_result(run_id=run.id, db=db, user=_User()))

    assert result.filename == "performance-run-8-summary.json"
    assert result.object_name == "performance/runs/8/summary.json"
    assert result.url == "http://minio.test/performance/runs/8/summary.json?exp=3600"


def test_get_performance_run_raw_result_404_when_missing_object():
    now = datetime(2026, 5, 29, tzinfo=timezone.utc)
    run = PerformanceRun(
        id=9,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.failed.value,
        options_snapshot={},
        summary={},
        created_at=now,
        updated_at=now,
    )
    db = _FakeDB({"PerformanceRun": {run.id: run}})

    try:
        asyncio.run(performance.get_performance_run_raw_result(run_id=run.id, db=db, user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 404
    else:
        raise AssertionError("应返回 404")


# ── Q15-05：补齐 options 解析 helper 与 GET/PATCH/LIST 路由 ──────────
# 上面的用例集中在创建、上传与触发；options 的时长/VUs 解析、域名 allowlist 判定
# 以及读取类路由此前一行没跑过。这些 helper 决定"这次压测允不允许打出去"，
# 解析错一个单位就等于把 30 分钟的压测当成 30 秒放行。


class _ListResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _QueryDB(_FakeDB):
    def __init__(self, rows, objects=None):
        super().__init__(objects=objects)
        self._rows = rows
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return _ListResult(self._rows)


def test_safe_script_filename_sanitizes_and_defaults():
    assert performance._safe_script_filename(None) == "script.js"
    assert performance._safe_script_filename("../../etc/passwd.js") == "passwd.js"
    assert performance._safe_script_filename("我的 脚本!.MJS") == "script.mjs"
    assert performance._safe_script_filename("load test.js") == "load-test.js"
    # 去掉目录后缀名仍需保留，避免绕过 .js/.mjs 白名单
    assert performance._safe_script_filename("evil.js.sh").endswith(".sh")


def test_parse_duration_seconds_handles_every_unit():
    assert performance._parse_duration_seconds(None) is None
    assert performance._parse_duration_seconds(30) == 30.0
    assert performance._parse_duration_seconds(1.5) == 1.5
    assert performance._parse_duration_seconds(["30s"]) is None
    assert performance._parse_duration_seconds("500ms") == 0.5
    assert performance._parse_duration_seconds("45") == 45.0
    assert performance._parse_duration_seconds("45s") == 45.0
    assert performance._parse_duration_seconds("2m") == 120.0
    assert performance._parse_duration_seconds("1h") == 3600.0
    assert performance._parse_duration_seconds("  10M  ") == 600.0
    assert performance._parse_duration_seconds("soon") is None
    assert performance._parse_duration_seconds(True) is None
    assert performance._parse_duration_seconds(-1) is None
    assert performance._parse_duration_seconds(float("nan")) is None
    assert performance._parse_duration_seconds(float("inf")) is None


def test_validate_duration_fields_rejects_non_finite_and_negative_values():
    with pytest.raises(HTTPException, match="非负有限时长"):
        performance._validate_duration_fields({"duration_seconds": float("nan")})
    with pytest.raises(HTTPException, match="非负有限时长"):
        performance._validate_duration_fields({"duration": -1})
    with pytest.raises(HTTPException, match=r"stages\[0\]"):
        performance._validate_duration_fields({"stages": [{"duration": float("inf")}]})


def test_max_vus_reads_both_vus_and_stage_targets():
    assert performance._max_vus_from_options({}) == 0
    assert performance._max_vus_from_options({"vus": "12"}) == 12
    assert performance._max_vus_from_options({"vus": "abc"}) == 0
    assert performance._max_vus_from_options({"stages": [{"target": 5}, {"target": 50}]}) == 50
    # 非法 stage 被跳过而不是让整个请求 500
    assert performance._max_vus_from_options({"stages": ["oops", {"target": None}, {"target": 3}]}) == 3


def test_max_duration_sums_stages_but_takes_the_max_otherwise():
    assert performance._max_duration_from_options({}) == 0.0
    assert performance._max_duration_from_options({"duration": "90s"}) == 90.0
    # 分阶段是串行执行，总时长应为累加
    assert performance._max_duration_from_options({"stages": [{"duration": "30s"}, {"duration": "1m"}]}) == 90.0
    assert performance._max_duration_from_options({"stages": ["bad", {"duration": "oops"}]}) == 0.0


def test_target_hosts_only_reads_the_known_env_keys():
    options = {
        "env": {
            "TARGET_URL": "https://a.example.test/path",
            "base_url": "http://b.example.test",
            "OTHER": "https://ignored.test",
            "URL": 123,
        }
    }

    assert performance._target_hosts_from_options(options) == {"a.example.test", "b.example.test"}
    assert performance._target_hosts_from_options({"env": "not-a-dict"}) == set()
    assert performance._target_hosts_from_options({}) == set()


def test_host_allowed_matches_exact_and_subdomains():
    assert performance._host_allowed("anything.test", set()) is True, "allowlist 为空表示不限制"
    assert performance._host_allowed("example.test", {"example.test"}) is True
    assert performance._host_allowed("api.example.test", {"example.test"}) is True
    assert performance._host_allowed("notexample.test", {"example.test"}) is False


def test_validate_options_rejects_a_non_dict():
    try:
        performance._validate_performance_options(["vus", 1])
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
    else:
        raise AssertionError("options 非对象必须 400")


def test_merge_options_merges_env_without_dropping_defaults():
    merged = performance._merge_options(
        {"vus": 5, "env": {"BASE_URL": "https://a.test", "TOKEN": "x"}},
        {"vus": 10, "env": {"BASE_URL": "https://b.test"}},
    )

    assert merged["vus"] == 10
    assert merged["env"] == {"BASE_URL": "https://b.test", "TOKEN": "x"}
    assert performance._merge_options(None, None) == {}


def test_list_performance_tests_filters_by_project():
    rows = [_performance_test(3)]
    db = _QueryDB(rows)

    result = asyncio.run(performance.list_performance_tests(project_id=2, db=db, _=None))

    assert result == rows
    assert "performance_tests" in str(db.statements[0])


def test_get_performance_test_returns_the_definition():
    item = _performance_test(3)
    db = _FakeDB({"PerformanceTest": {3: item}})

    assert asyncio.run(performance.get_performance_test(test_id=3, db=db, user=_User())) is item


def test_get_performance_test_404():
    try:
        asyncio.run(performance.get_performance_test(test_id=99, db=_FakeDB(), user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 404
    else:
        raise AssertionError("应返回 404")


def test_update_performance_test_applies_only_supplied_fields():
    from app.schemas.performance import PerformanceTestUpdate

    item = _performance_test(3)
    db = _FakeDB({"PerformanceTest": {3: item}})

    asyncio.run(
        performance.update_performance_test(
            test_id=3,
            body=PerformanceTestUpdate(name="renamed"),
            db=db,
            user=_User(),
        )
    )

    assert item.name == "renamed"
    assert item.script_object_name == "performance/scripts/smoke.js", "未提交字段保持原值"
    assert db.commits == 1


def test_update_performance_test_validates_new_default_options(monkeypatch):
    from app.schemas.performance import PerformanceTestUpdate

    monkeypatch.setattr(performance.settings, "PERFORMANCE_MAX_VUS", 10)
    item = _performance_test(3)
    db = _FakeDB({"PerformanceTest": {3: item}})

    try:
        asyncio.run(
            performance.update_performance_test(
                test_id=3,
                body=PerformanceTestUpdate(default_options={"vus": 500}),
                db=db,
                user=_User(),
            )
        )
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
    else:
        raise AssertionError("超限 options 必须 400")

    assert db.commits == 0, "校验失败不得落库"


def test_update_performance_test_accepts_description_and_script():
    from app.schemas.performance import PerformanceTestUpdate

    item = _performance_test(3)
    db = _FakeDB({"PerformanceTest": {3: item}})

    asyncio.run(
        performance.update_performance_test(
            test_id=3,
            body=PerformanceTestUpdate(description="说明", script_object_name="performance/scripts/new.js"),
            db=db,
            user=_User(),
        )
    )

    assert item.description == "说明"
    assert item.script_object_name == "performance/scripts/new.js"


def test_update_performance_test_404():
    from app.schemas.performance import PerformanceTestUpdate

    try:
        asyncio.run(
            performance.update_performance_test(
                test_id=99, body=PerformanceTestUpdate(name="x"), db=_FakeDB(), user=_User()
            )
        )
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 404
    else:
        raise AssertionError("应返回 404")


def test_set_performance_baseline_accepts_only_a_successful_run():
    item = _performance_test(3)
    run = PerformanceRun(
        id=21,
        performance_test_id=item.id,
        project_id=item.project_id,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={"p95_ms": 120},
    )
    db = _FakeDB({"PerformanceTest": {item.id: item}, "PerformanceRun": {run.id: run}})

    result = asyncio.run(
        performance.set_performance_baseline(
            test_id=item.id,
            body=PerformanceBaselineUpdate(run_id=run.id),
            db=db,
            user=_User(),
        )
    )

    assert result is item
    assert item.baseline_run_id == run.id


def test_set_performance_baseline_rejects_a_run_from_another_test():
    item = _performance_test(3)
    run = PerformanceRun(
        id=22,
        performance_test_id=99,
        project_id=item.project_id,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={},
    )
    db = _FakeDB({"PerformanceTest": {item.id: item}, "PerformanceRun": {run.id: run}})

    with pytest.raises(Exception) as caught:
        asyncio.run(
            performance.set_performance_baseline(
                test_id=item.id,
                body=PerformanceBaselineUpdate(run_id=run.id),
                db=db,
                user=_User(),
            )
        )
    assert caught.value.status_code == 400


def test_update_performance_schedule_calculates_next_run_and_persists_options():
    item = _performance_test(3)
    db = _FakeDB({"PerformanceTest": {item.id: item}})

    asyncio.run(
        performance.update_performance_schedule(
            test_id=item.id,
            body=PerformanceScheduleUpdate(
                enabled=True,
                cron_expression="*/15 * * * *",
                timezone="Asia/Shanghai",
                options={"duration": "30s"},
            ),
            db=db,
            user=_User(),
        )
    )

    assert item.schedule_enabled is True
    assert item.cron_expression == "*/15 * * * *"
    assert item.schedule_options == {"duration": "30s"}
    assert item.next_run_at is not None


def test_update_performance_schedule_requires_cron_when_enabled():
    item = _performance_test(3)
    with pytest.raises(Exception) as caught:
        asyncio.run(
            performance.update_performance_schedule(
                test_id=item.id,
                body=PerformanceScheduleUpdate(enabled=True),
                db=_FakeDB({"PerformanceTest": {item.id: item}}),
                user=_User(),
            )
        )
    assert caught.value.status_code == 400


def test_baseline_comparison_and_gate_are_project_scoped_contracts():
    item = _performance_test(3)
    baseline = PerformanceRun(
        id=31,
        performance_test_id=item.id,
        project_id=item.project_id,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={"rps": 10, "p95_ms": 100, "p99_ms": 180, "error_rate": 0.01},
    )
    current = PerformanceRun(
        id=32,
        performance_test_id=item.id,
        project_id=item.project_id,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={"rps": 12, "p95_ms": 120, "p99_ms": 160, "error_rate": 0.02},
    )
    item.baseline_run_id = baseline.id
    db = _FakeDB(
        {
            "PerformanceTest": {item.id: item},
            "PerformanceRun": {baseline.id: baseline, current.id: current},
        }
    )

    comparison = asyncio.run(performance.get_performance_baseline_comparison(run_id=current.id, db=db, user=_User()))
    gate = asyncio.run(performance.get_performance_run_gate(run_id=current.id, db=db, user=_User()))
    regression_gate = asyncio.run(
        performance.get_performance_run_gate(
            run_id=current.id,
            fail_on_baseline_regression=True,
            db=db,
            user=_User(),
        )
    )

    assert comparison["baseline_run_id"] == baseline.id
    assert {row["metric"]: row["direction"] for row in comparison["metrics"]} == {
        "rps": "improvement",
        "p95_ms": "regression",
        "p99_ms": "improvement",
        "error_rate": "regression",
    }
    assert gate == {
        "status": "not_configured",
        "ready": True,
        "run_status": "success",
        "total": 0,
        "passed": 0,
        "failed": 0,
    }
    assert regression_gate["status"] == "failed"


def test_list_performance_runs_is_scoped_and_capped():
    run = PerformanceRun(
        id=1,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.pending.value,
        options_snapshot={},
        summary={},
        triggered_by=7,
        created_at=datetime(2026, 5, 29, tzinfo=timezone.utc),
        updated_at=datetime(2026, 5, 29, tzinfo=timezone.utc),
    )
    db = _QueryDB([run])

    result = asyncio.run(performance.list_performance_runs(project_id=2, db=db, user=_User()))

    assert result == [run]
    assert "LIMIT" in str(db.statements[0]).upper(), "列表必须封顶，避免一次拉回全部历史"


def test_performance_trend_is_project_scoped_and_returns_daily_points():
    now = datetime.now(timezone.utc)
    run = PerformanceRun(
        id=12,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={"rps": 12, "p95_ms": 80, "error_rate": 0.0},
        created_at=now,
        updated_at=now,
    )
    db = _QueryDB([run])

    result = asyncio.run(performance.get_performance_trend(project_id=2, days=7, db=db, user=_User()))

    assert result["project_id"] == 2
    assert result["days"] == 7
    assert len(result["points"]) == 7
    assert result["run_count"] == 1
    assert result["points"][-1]["success_count"] == 1
    assert "performance_runs" in str(db.statements[0])
    assert "created_at" in str(db.statements[0])
    assert PerformanceTrendOut.model_validate(result).points[-1].success_count == 1


def test_get_performance_run_returns_the_run():
    run = PerformanceRun(
        id=5,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={},
        triggered_by=7,
        created_at=datetime(2026, 5, 29, tzinfo=timezone.utc),
        updated_at=datetime(2026, 5, 29, tzinfo=timezone.utc),
    )
    db = _FakeDB({"PerformanceRun": {5: run}})

    assert asyncio.run(performance.get_performance_run(run_id=5, db=db, user=_User())) is run


def test_list_performance_run_metrics_returns_time_ordered_samples():
    run = PerformanceRun(
        id=55,
        performance_test_id=3,
        project_id=2,
        status=PerformanceRunStatus.success.value,
        options_snapshot={},
        summary={},
        created_at=datetime(2026, 5, 29, tzinfo=timezone.utc),
        updated_at=datetime(2026, 5, 29, tzinfo=timezone.utc),
    )
    sample = PerformanceMetricSample(
        id=1,
        run_id=run.id,
        captured_at=datetime(2026, 5, 29, 1, 0, tzinfo=timezone.utc),
        node_id="worker-1",
        source="performance-worker",
        metrics={"cpu_percent": 42.0},
        errors=[],
    )
    db = _QueryDB([sample], {"PerformanceRun": {run.id: run}})

    result = asyncio.run(performance.list_performance_run_metrics(run_id=run.id, db=db, user=_User()))

    assert result == [sample]
    assert "performance_metric_samples" in str(db.statements[0])


def test_get_performance_run_404():
    try:
        asyncio.run(performance.get_performance_run(run_id=5, db=_FakeDB(), user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 404
    else:
        raise AssertionError("应返回 404")


def test_upload_performance_script_rejects_an_empty_file():
    class _EmptyUpload:
        filename = "load.js"

        async def read(self, _size: int = -1):
            return b""

    try:
        asyncio.run(
            performance.upload_performance_script(project_id=2, file=_EmptyUpload(), db=_FakeDB(), user=_User())
        )
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
    else:
        raise AssertionError("空脚本必须 400")


def test_upload_performance_script_enforces_the_two_megabyte_limit():
    class _BigUpload:
        filename = "load.js"

        async def read(self, _size: int = -1):
            return b"a" * (2 * 1024 * 1024 + 1)

    try:
        asyncio.run(performance.upload_performance_script(project_id=2, file=_BigUpload(), db=_FakeDB(), user=_User()))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 413
    else:
        raise AssertionError("超限脚本必须 413")


def _performance_node(node_id: int = 17, *, status: str = "online", max_vus: int | None = None):
    now = datetime.now(timezone.utc)
    return PerformanceNode(
        id=node_id,
        node_id=f"worker-{node_id}",
        name=f"worker-{node_id}",
        queue_name="performance",
        status=status,
        enabled=True,
        labels={},
        capabilities={"executor": "k6"},
        max_vus=max_vus,
        max_concurrency=None,
        egress_allowlist=[],
        last_heartbeat_at=now,
        created_at=now,
        updated_at=now,
    )


def test_create_performance_node_starts_offline_until_worker_heartbeat():
    db = _FakeDB()
    body = PerformanceNodeCreate(
        node_id="worker-a",
        name="Worker A",
        queue_name="performance.worker-a",
        max_vus=20,
        egress_allowlist=["api.example.test", "API.EXAMPLE.TEST"],
    )

    result = asyncio.run(performance.create_performance_node(body=body, db=db, _=None))

    assert result.status == "offline"
    assert result.labels["managed_by"] == "ui"
    assert result.egress_allowlist == ["api.example.test"]
    assert result.max_vus == 20
    assert db.commits == 1


def test_update_performance_node_disabling_it_sets_disabled_status():
    node = _performance_node()
    db = _FakeDB({"PerformanceNode": {node.id: node}})

    result = asyncio.run(
        performance.update_performance_node(node_id=node.id, body=PerformanceNodeUpdate(enabled=False), db=db, _=None)
    )

    assert result is node
    assert node.enabled is False
    assert node.status == "disabled"


def test_delete_performance_node_rejects_active_runs_before_detaching_node():
    node = _performance_node()
    db = _DeleteNodeDB(node, active_run_id=55)

    with pytest.raises(Exception) as caught:
        asyncio.run(performance.delete_performance_node(node_id=node.id, db=db, _=None))

    assert caught.value.status_code == 409
    assert db.deleted is None
    assert db.commits == 0
    assert db.executed == 1
    assert db.locked_gets == [("PerformanceNode", node.id)]


def test_delete_performance_node_rejects_enabled_schedules_before_detaching_node():
    node = _performance_node()
    db = _DeleteNodeDB(node, scheduled_test_id=88)

    with pytest.raises(Exception) as caught:
        asyncio.run(performance.delete_performance_node(node_id=node.id, db=db, _=None))

    assert caught.value.status_code == 409
    assert db.deleted is None
    assert db.commits == 0
    assert db.executed == 2


def test_delete_performance_node_allows_delete_without_active_references():
    node = _performance_node()
    db = _DeleteNodeDB(node)

    asyncio.run(performance.delete_performance_node(node_id=node.id, db=db, _=None))

    assert db.deleted is node
    assert db.commits == 1
    assert db.executed == 2
    assert db.locked_gets == [("PerformanceNode", node.id)]


def test_trigger_performance_run_records_selected_node():
    _delay_recorder.calls.clear()
    test = _performance_test()
    node = _performance_node(max_vus=10)
    db = _FakeDB({"PerformanceTest": {test.id: test}, "PerformanceNode": {node.id: node}})

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(performance_node_id=node.id, options={"vus": 10}),
            db=db,
            user=_User(),
        )
    )

    assert result.performance_node_id == node.id
    assert _delay_recorder.calls == [result.id]
    assert db.locked_gets == [("PerformanceNode", node.id)]


def test_trigger_performance_run_creates_multi_node_shards():
    _delay_recorder.calls.clear()
    test = _performance_test()
    first = _performance_node(17)
    second = _performance_node(18)
    db = _FakeDB(
        {
            "PerformanceTest": {test.id: test},
            "PerformanceNode": {first.id: first, second.id: second},
        }
    )

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(performance_node_ids=[first.id, second.id], options={"vus": 10}),
            db=db,
            user=_User(),
        )
    )

    children = [item for item in db.added if isinstance(item, PerformanceRun) and item is not result]
    assert result.summary["sharded"] is True
    assert len(children) == 2
    assert [child.options_snapshot["vus"] for child in children] == [5, 5]
    assert all(child.parent_run_id == result.id for child in children)
    assert _delay_recorder.calls == [child.id for child in children]


def test_trigger_performance_run_validates_node_limits_after_sharding():
    _delay_recorder.calls.clear()
    test = _performance_test()
    first = _performance_node(17, max_vus=6)
    second = _performance_node(18, max_vus=6)
    db = _FakeDB(
        {
            "PerformanceTest": {test.id: test},
            "PerformanceNode": {first.id: first, second.id: second},
        }
    )

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(performance_node_ids=[first.id, second.id], options={"vus": 10}),
            db=db,
            user=_User(),
        )
    )

    children = [item for item in db.added if isinstance(item, PerformanceRun) and item is not result]
    assert [child.options_snapshot["vus"] for child in children] == [5, 5]


def test_trigger_performance_run_rejects_shard_over_node_limit():
    test = _performance_test()
    first = _performance_node(17, max_vus=4)
    second = _performance_node(18, max_vus=4)
    db = _FakeDB(
        {
            "PerformanceTest": {test.id: test},
            "PerformanceNode": {first.id: first, second.id: second},
        }
    )

    with pytest.raises(Exception) as caught:
        asyncio.run(
            performance.trigger_performance_run(
                test_id=test.id,
                body=PerformanceRunTrigger(performance_node_ids=[first.id, second.id], options={"vus": 10}),
                db=db,
                user=_User(),
            )
        )

    assert caught.value.status_code == 400
    assert "节点" in caught.value.detail
    assert db.added == []


def test_trigger_performance_run_rejects_an_offline_selected_node():
    test = _performance_test()
    node = _performance_node(status="offline")
    node.last_heartbeat_at = None
    db = _FakeDB({"PerformanceTest": {test.id: test}, "PerformanceNode": {node.id: node}})

    with pytest.raises(Exception) as caught:
        asyncio.run(
            performance.trigger_performance_run(
                test_id=test.id,
                body=PerformanceRunTrigger(performance_node_id=node.id),
                db=db,
                user=_User(),
            )
        )

    assert caught.value.status_code == 409
    assert db.added == []


def test_update_performance_schedule_records_selected_node():
    test = _performance_test()
    node = _performance_node(max_vus=20)
    db = _FakeDB({"PerformanceTest": {test.id: test}, "PerformanceNode": {node.id: node}})

    asyncio.run(
        performance.update_performance_schedule(
            test_id=test.id,
            body=PerformanceScheduleUpdate(
                enabled=True,
                cron_expression="*/15 * * * *",
                timezone="Asia/Shanghai",
                performance_node_id=node.id,
                options={"vus": 10},
            ),
            db=db,
            user=_User(),
        )
    )

    assert test.schedule_node_id == node.id


class _ScalarOnlyResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _DatasetBindingDB(_FakeDB):
    def __init__(self, objects=None, version=1):
        super().__init__(objects=objects)
        self.version = version
        self.execute_calls = 0

    async def execute(self, _statement):
        self.execute_calls += 1
        if self.execute_calls == 1:
            return _ScalarOnlyResult(self.version)
        return _ScalarOnlyResult(SimpleNamespace(rows=[{"account": "alice"}]))


def test_create_performance_test_binds_a_project_dataset_version():
    from types import SimpleNamespace

    dataset = SimpleNamespace(project_id=2)
    db = _DatasetBindingDB({"TestDataset": {9: dataset}}, version=3)
    body = PerformanceTestCreate(
        project_id=2,
        name="dataset-load",
        script_object_name="performance/scripts/dataset.js",
        dataset_id=9,
    )

    result = asyncio.run(performance.create_performance_test(body=body, db=db, user=_User()))

    assert result.dataset_id == 9


def test_trigger_performance_run_pins_the_current_dataset_version():
    _delay_recorder.calls.clear()
    from types import SimpleNamespace

    test = _performance_test()
    test.dataset_id = 9
    dataset = SimpleNamespace(project_id=2)
    db = _DatasetBindingDB(
        {"PerformanceTest": {test.id: test}, "TestDataset": {9: dataset}},
        version=4,
    )

    result = asyncio.run(
        performance.trigger_performance_run(
            test_id=test.id,
            body=PerformanceRunTrigger(),
            db=db,
            user=_User(),
        )
    )

    assert result.dataset_id == 9
    assert result.dataset_version == 4
    assert _delay_recorder.calls == [result.id]


def test_trigger_sharded_run_persists_shard_ids_across_real_sqlalchemy_commit(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models.base import Base
    from app.models.bootstrap import load_all_models
    from app.models.performance import PerformanceRun, PerformanceTest
    from app.models.performance_node import PerformanceNode
    from app.models.project import Project
    from app.models.user import User, UserRole

    load_all_models()
    _delay_recorder.calls.clear()

    async def _run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'shard_ids.db'}")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            now = datetime.now(timezone.utc)
            async with factory() as db:
                user = User(
                    username="perf_admin",
                    email="perf_admin@example.com",
                    hashed_password="x",
                    role=UserRole.admin,
                    is_active=True,
                )
                db.add(user)
                await db.flush()
                project = Project(name="Perf Shard Proj", owner_id=user.id)
                db.add(project)
                await db.flush()
                n1 = PerformanceNode(
                    node_id="node-a",
                    name="Node A",
                    queue_name="performance.node-a",
                    status="online",
                    capabilities={"executors": ["k6"]},
                    max_concurrency=4,
                    max_vus=100,
                    last_heartbeat_at=now,
                )
                n2 = PerformanceNode(
                    node_id="node-b",
                    name="Node B",
                    queue_name="performance.node-b",
                    status="online",
                    capabilities={"executors": ["k6"]},
                    max_concurrency=4,
                    max_vus=100,
                    last_heartbeat_at=now,
                )
                test = PerformanceTest(
                    project_id=project.id,
                    name="sharded-test",
                    executor="k6",
                    script_object_name="performance/scripts/sharded.js",
                    default_options={"vus": 20, "duration": "30s"},
                )
                db.add_all([n1, n2, test])
                await db.commit()
                for obj in (user, n1, n2, test):
                    await db.refresh(obj)

                parent = await performance.trigger_performance_run(
                    test_id=test.id,
                    body=PerformanceRunTrigger(performance_node_ids=[n1.id, n2.id]),
                    db=db,
                    user=user,
                )
                parent_id = parent.id

            # Verify from a brand-new SQLAlchemy session that shard_ids actually flushed to DB
            async with factory() as verify_db:
                reloaded = await verify_db.get(PerformanceRun, parent_id)
                assert reloaded is not None
                assert isinstance(reloaded.summary.get("shard_ids"), list)
                assert len(reloaded.summary["shard_ids"]) == 2
        finally:
            await engine.dispose()

    asyncio.run(_run())


@pytest.mark.parametrize("mode", ["ha", "kubernetes"])
def test_distributed_dispatch_from_manual_trigger_and_live_parent_metrics(tmp_path, monkeypatch, mode):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.models.base import Base
    from app.services.performance_dispatch import plan_dispatch

    recorder = _DelayRecorder()
    monkeypatch.setattr(
        sys.modules["app.worker.tasks_performance"], "reconcile_performance_dispatch", recorder, raising=False
    )
    monkeypatch.setattr(performance.settings, "PERFORMANCE_K8S_ENABLED", True)
    monkeypatch.setattr(performance.settings, "PERFORMANCE_K8S_IMAGE", "worker:test")
    monkeypatch.setattr(performance.settings, "PERFORMANCE_K8S_ENV_SECRET", "env-test")
    monkeypatch.setattr(performance.settings, "PERFORMANCE_METRICS_INTERVAL_SECONDS", 5)
    monkeypatch.setattr(performance, "assert_project_access", _noop_async)

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'live.db'}")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                nodes = [
                    PerformanceNode(
                        node_id=str(i),
                        name=str(i),
                        queue_name=f"perf.{i}",
                        status="online",
                        last_heartbeat_at=datetime.now(timezone.utc),
                    )
                    for i in range(3)
                ]
                db.add_all([_performance_test(), *nodes])
                await db.commit()
                routing = (
                    {"kubernetes_shards": 2}
                    if mode == "kubernetes"
                    else {
                        "performance_node_ids": [n.id for n in nodes],
                        "ha_shards": 2,
                    }
                )
                parent = await performance.trigger_performance_run(
                    3, PerformanceRunTrigger(circuit_breaker=True, **routing), db, _User()
                )
                assert recorder.calls == [parent.id]
                assert parent.summary["dispatch"] == mode
                nodes[0].status = "offline"
                await db.commit()
                entries = await plan_dispatch(db, parent.id)
                assert len(entries) == 2
                if mode == "ha":
                    assert [item["queue"] for item in entries] == ["perf.2", "perf.1"]
                    assert parent.summary["standby_node_ids"] == []
                else:
                    for entry in entries:
                        container = entry["job"]["spec"]["template"]["spec"]["containers"][0]
                        assert container["command"] == ["python", "-m", "app.worker.performance_job", str(entry["id"])]
                        assert "BASE_URL" not in json.dumps(entry["job"])
                for i, entry in enumerate(entries):
                    child = await db.get(PerformanceRun, entry["id"])
                    assert child.summary["shard_circuit_breaker"]
                    db.add(
                        PerformanceMetricSample(
                            run_id=child.id,
                            source="k6",
                            node_id=str(i),
                            captured_at=datetime(2026, 1, 1, 0, 0, i, tzinfo=timezone.utc),
                            metrics={"rps": 10 + i, "p95_ms": 12 + i},
                        )
                    )
                await db.commit()
                samples = await performance.list_performance_run_metrics(parent.id, 20, db, _User())
                assert len(samples) == 1
                assert samples[0]["metrics"] == {"rps": 21, "p95_ms": 13, "shard_count": 2}
        finally:
            await engine.dispose()

    asyncio.run(run())


@pytest.mark.parametrize("invalid", [False, True])
def test_manual_and_webhook_share_ramp_snapshot_and_default_validation(monkeypatch, invalid):
    from app.api.v1 import webhook

    test = _performance_test()
    if invalid:
        test.default_options = {"env": {"API_TOKEN": "private"}}
    db = _FakeDB({"PerformanceTest": {test.id: test}})
    options = {"auto_ramp": {"start_vus": 1, "step_vus": 1, "max_vus": 3, "hold_duration": "10s"}}
    monkeypatch.setitem(
        sys.modules, "app.worker.tasks_performance", types.SimpleNamespace(run_performance_test=_delay_recorder)
    )
    manual = performance.trigger_performance_run(test.id, PerformanceRunTrigger(options=options), db, _User())
    automated = webhook.webhook_trigger(
        request=webhook.Request({"type": "http", "method": "POST", "path": "/webhook/trigger", "headers": []}),
        body=webhook.WebhookTriggerBody(target_type="performance_test", target_id=test.id, options=options),
        db=db,
        _api_key="ok",
    )
    if invalid:
        errors = []
        for coro in [manual, automated]:
            with pytest.raises(HTTPException) as exc:
                asyncio.run(coro)
            errors.append((exc.value.status_code, exc.value.detail))
        assert errors[0] == errors[1] and errors[0][0] == 400
        assert "API_TOKEN" in errors[0][1] and not db.added
    else:
        asyncio.run(manual)
        asyncio.run(automated)
        first, second = db.added
        assert first.options_snapshot == second.options_snapshot
        assert [s["target"] for s in first.options_snapshot["stages"]] == [1, 2, 3]
