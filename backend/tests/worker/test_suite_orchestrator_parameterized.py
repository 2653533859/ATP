import asyncio
from datetime import datetime, timezone
import types

from app.models.case import RunStatus
from app.services import suite_orchestrator


def _load_real_worker_tasks():
    """跨文件桩可能把 sys.modules["app.worker.tasks"] 换成缺少参数化执行函数的命名空间。

    本文件依赖真实的 _execute_parameterized，因此先探测，命中污染桩时按真实路径重新导入。
    """
    import importlib
    import sys

    current = sys.modules.get("app.worker.tasks")
    if current is not None and hasattr(current, "_execute_parameterized"):
        return current
    sys.modules.pop("app.worker.tasks", None)
    return importlib.import_module("app.worker.tasks")


class _FakeScalarResult:
    def __init__(self, values):
        self._values = list(values)

    def scalar_one(self):
        return self._values[0]

    def scalar_one_or_none(self):
        return self._values[0] if self._values else None

    def first(self):
        return self._values[0] if self._values else None

    def all(self):
        return list(self._values)


class _FakeSuiteDB:
    def __init__(self, objects=None, execute_results=None):
        self._objects = dict(objects or {})
        self._execute_results = list(execute_results or [])
        self.added = []
        self.commits = 0
        self._next_id = 100

    async def get(self, model, key):
        return self._objects.get((model.__name__, key))

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            self._next_id += 1
            obj.id = self._next_id
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def flush(self):
        for obj in self.added:
            if type(obj).__name__ == "TestRun" and not obj.identity_token:
                obj.identity_token = f"test-run-{obj.id}"
        return None

    async def scalar(self, _stmt):
        return next(obj for obj in self.added if type(obj).__name__ == "TestRun")

    async def refresh(self, _obj, **_kwargs):
        return None

    async def execute(self, _stmt, _params=None):
        if self._execute_results:
            return self._execute_results.pop(0)
        if getattr(_stmt, "is_update", False):
            child = await self.scalar(None)
            child.suite_cancel_requested = True
            return types.SimpleNamespace(rowcount=1)
        if _params is not None:
            return _FakeScalarResult([datetime.now(timezone.utc)])
        return _FakeScalarResult([])


def test_suite_execute_case_run_runs_parameterized_iterations(monkeypatch):
    import sys

    tasks = _load_real_worker_tasks()
    monkeypatch.setitem(sys.modules, "app.worker.tasks", tasks)

    dataset = types.SimpleNamespace(
        id=36,
        rows=[{"marker": "alpha"}, {"marker": "beta"}],
        schema_fields=[],
        validation_policy="soft",
    )
    case = types.SimpleNamespace(
        id=109,
        name="数据集用例",
        case_type="api",
        dataset_id=36,
        dataset_version=None,
        config={"steps": [{"url": "https://example.test?m={{marker}}"}]},
    )
    suite_run = types.SimpleNamespace(
        id=14,
        environment="default",
        triggered_by=1,
        trace_id="trace-14",
        identity_token="suite-ident-14",
        case_run_ids=[],
    )
    db = _FakeSuiteDB(objects={("TestDataset", 36): dataset})

    seen_vars = []

    async def fake_dispatch(_db, child_run, _case, merged_vars):
        seen_vars.append(dict(merged_vars))
        child_run.status = RunStatus.passed

    monkeypatch.setattr(tasks, "_safe_publish_run_event", lambda *_args, **_kwargs: asyncio.sleep(0))
    monkeypatch.setattr(tasks, "_safe_invalidate_stats_cache", lambda *_args, **_kwargs: asyncio.sleep(0))
    monkeypatch.setattr(tasks, "_record_run_outcome", lambda *_args, **_kwargs: None)
    # 本用例只验证参数展开，避免用模拟的运行编号查询本机 Redis 停止标记。
    monkeypatch.setattr(tasks, "is_cancel_requested", lambda _run_id: False)

    outcome = asyncio.run(
        suite_orchestrator.execute_case_run(
            db,
            suite_run,
            case,
            {"base": "ok"},
            route_to_worker=False,
            dispatch_case_fn=fake_dispatch,
            record_outcome_fn=lambda *_args, **_kwargs: None,
        )
    )

    assert seen_vars == [
        {"base": "ok", "marker": "alpha"},
        {"base": "ok", "marker": "beta"},
    ]
    assert outcome["status"] == "passed"
    child_runs = [
        obj for obj in db.added if obj.__class__.__name__ == "TestRun" and getattr(obj, "parent_run_id", None)
    ]
    assert len(child_runs) == 2


def test_extract_case_run_error_falls_back_to_parameterized_child_run():
    case_run = types.SimpleNamespace(id=50, status=RunStatus.failed, error_message=None)
    db = _FakeSuiteDB(
        execute_results=[
            _FakeScalarResult([]),  # StepResult on parent
            _FakeScalarResult([(51, None)]),  # failed child TestRun
            _FakeScalarResult(["断言失败 [body] 期望 hello-beta"]),  # StepResult on child
        ]
    )

    err = asyncio.run(suite_orchestrator._extract_case_run_error(db, case_run))
    assert err == "断言失败 [body] 期望 hello-beta"


def test_suite_cancellation_notifies_dedicated_worker_child_run_once(monkeypatch):
    from app.services import execution_routing, web_run_control

    cancelled_ids: list[int] = []
    monkeypatch.setattr(web_run_control, "request_cancel", lambda run_id: cancelled_ids.append(run_id))
    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *_a, **_kw: True)
    monkeypatch.setattr(suite_orchestrator, "_record_run_outcome", lambda *_a, **_kwargs: None)
    monkeypatch.setattr(execution_routing, "enqueue_case_run", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        execution_routing,
        "resolve_android_case_dispatch_target",
        lambda *_a, **_kw: asyncio.sleep(0, result=(None, {})),
    )

    case = types.SimpleNamespace(id=10, name="Android Case", case_type="android", dataset_id=None, config={})
    suite_run = types.SimpleNamespace(
        id=88,
        environment="dev",
        triggered_by=1,
        trace_id="trace-cancel-88",
        identity_token="suite-ident-88",
        case_run_ids=[],
    )
    db = _FakeSuiteDB()

    outcome = asyncio.run(
        suite_orchestrator.execute_case_run(
            db,
            suite_run,
            case,
            {},
            route_to_worker=True,
            run_case_task=lambda *_a, **_kw: None,
            record_outcome_fn=lambda *_a, **_kw: None,
        )
    )

    assert len(cancelled_ids) == 1
    assert cancelled_ids[0] == 101
    assert outcome["status"] == "cancelled"
