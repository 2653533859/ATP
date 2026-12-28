"""P3.B MVP-B 参数化执行单测：dataset.rows 按行循环 + parent 聚合。"""

import asyncio
import sys
import types

import pytest


# stub celery_app 防真依赖
class _FakeCelery:
    def task(self, *a, **kw):
        def deco(fn):
            return fn

        return deco

    conf = types.SimpleNamespace(update=lambda **kw: None)


sys.modules.setdefault("app.worker.celery_app", types.SimpleNamespace(celery_app=_FakeCelery()))

# 防 api/* 测试用 SimpleNamespace 覆盖了 app.worker.tasks（sys.modules 级别污染），
# 这里强制清理后再导入真实模块
sys.modules.pop("app.worker.tasks", None)

from app.models.bootstrap import load_all_models
from app.models.case import RunStatus, TestCase, TestRun
from app.models.dataset import TestDataset, TestDatasetVersion
from app.worker import tasks as worker_tasks

load_all_models()


@pytest.fixture(autouse=True)
def _no_external_stop_signal(monkeypatch):
    # 这些单元测试各自控制停止时点，不依赖本机 Redis 和同号任务。
    monkeypatch.setattr(worker_tasks, "is_cancel_requested", lambda _: False)


class _FakeDB:
    def __init__(self, store):
        self.store = store
        self._next_id = 1000
        self.commits = 0
        self.added: list = []

    async def get(self, cls, pk):
        return self.store.get((cls.__name__, pk))

    def add(self, obj):
        if not getattr(obj, "id", None):
            obj.id = self._next_id
            self._next_id += 1
        self.store[(obj.__class__.__name__, obj.id)] = obj
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def refresh(self, _obj):
        return None


class _VersionDB(_FakeDB):
    def __init__(self, store, version):
        super().__init__(store)
        self.version = version

    async def execute(self, _statement):
        return types.SimpleNamespace(scalar_one_or_none=lambda: self.version)


def _setup(rows, case_dataset_id=42):
    case = TestCase(id=5, name="c", module_id=1)
    case.dataset_id = case_dataset_id
    parent = TestRun(id=100, case_id=5, triggered_by=1, status=RunStatus.pending)
    parent.parent_run_id = None
    parent.result_summary = {}
    parent.trace_id = "trace-x"
    parent.environment = None
    ds = TestDataset(
        id=42,
        name="d",
        project_id=10,
        format="json",
        rows=rows,
        schema_fields=[],
        validation_policy="soft",
        creator_id=1,
    )
    store = {
        ("TestCase", 5): case,
        ("TestRun", 100): parent,
        ("TestDataset", 42): ds,
    }
    return case, parent, _FakeDB(store)


@pytest.mark.parametrize("outcome", ["passed", "failed", "error", "cancelled"])
def test_parameterized_parent_records_elapsed_time_before_completion(monkeypatch, outcome):
    case, parent, db = _setup([{"x": 1}, {"x": 2}])
    clock = [50.0]
    completed = []
    monkeypatch.setattr(worker_tasks, "monotonic", lambda: clock[0])
    monkeypatch.setattr(worker_tasks, "is_cancel_requested", lambda _: outcome == "cancelled" and bool(db.added))
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", _async_noop)

    async def dispatch(_db, child, _case, _vars):
        clock[0] += 0.25
        child.status = RunStatus.passed if outcome == "cancelled" else RunStatus(outcome)
        child.duration_ms = 17

    async def capture(_run_id, payload):
        if payload["type"] == "completed":
            completed.append((parent.duration_ms, payload.get("duration_ms"), payload["status"]))

    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", capture)
    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}, dispatch_case_fn=dispatch))
    elapsed = 250 if outcome == "cancelled" else 500
    assert parent.duration_ms == elapsed
    assert completed == [(elapsed, elapsed, outcome)]
    assert all(child.duration_ms == 17 for child in db.added)


def test_parameterized_missing_version_records_duration_without_starting_children(monkeypatch):
    case, parent, db = _setup([{"x": 1}])
    case.dataset_version = 3
    version_db = _VersionDB(db.store, None)
    ticks = iter([10.0, 10.125])
    monkeypatch.setattr(worker_tasks, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", _async_noop)
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", _async_noop)
    asyncio.run(worker_tasks._execute_parameterized(version_db, parent, case, {}))
    assert parent.status == RunStatus.error
    assert parent.duration_ms == 125
    assert not version_db.added


def test_parameterized_storage_error_records_time_without_dispatch(monkeypatch):
    from app.services.dataset_storage import DatasetStorageError

    case, parent, db = _setup([{"x": 1}])
    ticks = iter([10.0, 10.375])

    def unavailable(_source):
        raise DatasetStorageError("object unavailable")

    monkeypatch.setattr("app.services.dataset_storage.rows_from_source", unavailable)
    monkeypatch.setattr(worker_tasks, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", _async_noop)
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", _async_noop)
    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))
    assert parent.status == RunStatus.error
    assert parent.duration_ms == 375
    assert parent.error_message == "object unavailable"
    assert not db.added


def test_parameterized_creates_one_child_per_row(monkeypatch):
    case, parent, db = _setup([{"x": 1}, {"x": 2}, {"x": 3}])

    dispatched_args: list[tuple] = []

    async def fake_dispatch(_db, child, _case, extra_vars):
        dispatched_args.append((child.id, child.iteration_index, dict(extra_vars)))
        child.status = RunStatus.passed
        return True

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)

    async def noop_publish(*_a, **_kw):
        return None

    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", noop_publish)
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", noop_publish)

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {"env": "stg"}))

    # 3 个 child + iteration_data 入 extra_vars
    assert len(dispatched_args) == 3
    indexes = [a[1] for a in dispatched_args]
    assert indexes == [0, 1, 2]
    # 每个 dispatch 收到 row data merge
    assert dispatched_args[0][2] == {"env": "stg", "x": 1}
    assert dispatched_args[2][2] == {"env": "stg", "x": 3}


def test_parameterized_runs_dataset_preparation_once_and_shares_context(monkeypatch):
    case, parent, db = _setup([{"x": 1}, {"x": 2}])
    case.config = {"dataset_prepare_actions": [{"action": "set_variable", "variable": "seed_id"}]}
    dispatched_args: list[dict] = []
    prepare_calls: list[dict] = []
    clock = [10.0]
    monkeypatch.setattr(worker_tasks, "monotonic", lambda: clock[0])

    async def fake_prepare(actions, context):
        clock[0] += 0.25
        prepare_calls.append({"actions": actions, "context": dict(context)})
        context["seed_id"] = "seed-1"
        return [{"action": "set_variable", "variable": "seed_id"}]

    async def fake_dispatch(_db, child, _case, extra_vars):
        dispatched_args.append(dict(extra_vars))
        child.status = RunStatus.passed
        return True

    monkeypatch.setattr("app.services.dataset_preparation.execute_dataset_preparation", fake_prepare)
    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {"env": "stg"}))

    assert prepare_calls == [{"actions": case.config["dataset_prepare_actions"], "context": {"env": "stg"}}]
    assert dispatched_args == [{"env": "stg", "seed_id": "seed-1", "x": 1}, {"env": "stg", "seed_id": "seed-1", "x": 2}]
    assert parent.result_summary["dataset_preparation"]["status"] == "passed"
    assert parent.duration_ms == 250


def test_parameterized_stops_before_children_when_dataset_preparation_fails(monkeypatch):
    case, parent, db = _setup([{"x": 1}])
    case.config = {"dataset_prepare_actions": [{"action": "request"}]}

    async def fake_prepare(*_args):
        from app.services.dataset_preparation import DatasetPreparationError

        raise DatasetPreparationError("seed service unavailable")

    monkeypatch.setattr("app.services.dataset_preparation.execute_dataset_preparation", fake_prepare)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))

    assert not any(isinstance(item, TestRun) and item is not parent for item in db.added)
    assert parent.status == RunStatus.error
    assert parent.result_summary["dataset_preparation"]["status"] == "failed"
    assert "seed service unavailable" in parent.result_summary["dataset_preparation"]["error"]


def test_parameterized_rejects_non_list_dataset_preparation_config(monkeypatch):
    case, parent, db = _setup([{"x": 1}])
    case.config = {"dataset_prepare_actions": {}}
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))

    assert not any(isinstance(item, TestRun) and item is not parent for item in db.added)
    assert parent.status == RunStatus.error
    assert parent.result_summary["dataset_preparation"]["status"] == "failed"


def test_parameterized_uses_case_pinned_dataset_version(monkeypatch):
    case, parent, db = _setup([{"x": "current"}])
    case.dataset_version = 2
    snapshot = TestDatasetVersion(
        id=200,
        dataset_id=42,
        version=2,
        format="json",
        rows=[{"x": "pinned"}, {"x": "pinned-2"}],
        schema_fields=[],
        validation_policy="soft",
        change_type="manual",
        created_by=1,
    )
    db = _VersionDB(db.store, snapshot)
    dispatched_args: list[dict] = []

    async def fake_dispatch(_db, child, _case, extra_vars):
        dispatched_args.append(dict(extra_vars))
        child.status = RunStatus.passed
        return True

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {"env": "stg"}))

    assert dispatched_args == [{"env": "stg", "x": "pinned"}, {"env": "stg", "x": "pinned-2"}]


def test_parameterized_aggregates_passed_when_all_children_pass(monkeypatch):
    case, parent, db = _setup([{"a": 1}, {"a": 2}])

    async def fake_dispatch(_db, child, _case, _vars):
        child.status = RunStatus.passed
        return True

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))
    assert parent.status == RunStatus.passed
    assert parent.result_summary["iteration_passed"] == 2
    assert parent.result_summary["iteration_failed"] == 0


def test_parameterized_aggregates_failed_when_any_child_failed(monkeypatch):
    case, parent, db = _setup([{"a": 1}, {"a": 2}])

    seq = iter([RunStatus.passed, RunStatus.failed])

    async def fake_dispatch(_db, child, _case, _vars):
        child.status = next(seq)
        return True

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))
    assert parent.status == RunStatus.failed
    assert parent.result_summary["iteration_passed"] == 1
    assert parent.result_summary["iteration_failed"] == 1


def test_parameterized_aggregates_error_when_dispatch_raises(monkeypatch):
    case, parent, db = _setup([{"a": 1}])

    async def fake_dispatch(*_a, **_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))
    assert parent.status == RunStatus.error
    assert parent.result_summary["iteration_error"] == 1


def test_parameterized_falls_back_to_single_run_when_dataset_empty(monkeypatch):
    """dataset 存在但 rows 为空 → 当作普通用例跑一次（不创建 child）。"""
    case, parent, db = _setup([])

    dispatched_runs: list = []

    async def fake_dispatch(_db, run, _case, _vars):
        dispatched_runs.append(run.id)
        run.status = RunStatus.passed
        run.duration_ms = 731
        return True

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))

    # 仅 parent 本身被 dispatch，无 child 入库
    assert dispatched_runs == [parent.id]
    assert parent.duration_ms == 731
    assert not any(isinstance(a, TestRun) and a is not parent for a in db.added)


def test_parameterized_strict_schema_blocks_invalid_dataset(monkeypatch):
    case, parent, db = _setup([{"age": "old"}])
    case.config = {"dataset_strict_schema": True}
    dataset = db.store[("TestDataset", 42)]
    dataset.schema_fields = [{"name": "age", "type": "integer", "required": True, "default": None}]

    dispatched = []

    async def fake_dispatch(*_a, **_kw):
        dispatched.append(True)

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))

    assert dispatched == []
    assert parent.status == RunStatus.error
    assert parent.result_summary["dataset_schema_valid"] is False
    assert parent.result_summary["dataset_strict_schema"] is True
    assert parent.result_summary["dataset_schema_issue_count"] == 1


def test_parameterized_hard_policy_enforces_schema_without_case_flag(monkeypatch):
    case, parent, db = _setup([{"age": "old"}])
    dataset = db.store[("TestDataset", 42)]
    dataset.validation_policy = "hard"
    dataset.schema_fields = [{"name": "age", "type": "integer", "required": True, "default": None}]

    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))

    assert parent.status == RunStatus.error
    assert parent.result_summary["dataset_strict_schema"] is True


def test_parameterized_soft_policy_records_schema_issues_but_runs(monkeypatch):
    case, parent, db = _setup([{"age": "old"}])
    dataset = db.store[("TestDataset", 42)]
    dataset.schema_fields = [{"name": "age", "type": "integer", "required": True, "default": None}]

    dispatched = []

    async def fake_dispatch(_db, child, _case, _vars):
        dispatched.append(child.id)
        child.status = RunStatus.passed
        return True

    monkeypatch.setattr(worker_tasks, "dispatch_case", fake_dispatch)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", lambda *a, **kw: _async_noop())
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", lambda *a, **kw: _async_noop())

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}))

    assert len(dispatched) == 1
    assert parent.status == RunStatus.passed
    assert parent.result_summary["dataset_schema_valid"] is False
    assert parent.result_summary["dataset_strict_schema"] is False


async def _async_noop(*_a, **_kw):
    return None


@pytest.mark.parametrize("last", ["passed", "error", "failed", "skipped"])
def test_stop_after_last_child_commit_keeps_real_row_outcome(monkeypatch, last):
    case, parent, db = _setup([{"x": 1}, {"x": 2}])
    stopped = False
    monkeypatch.setattr(worker_tasks, "is_cancel_requested", lambda _: stopped)
    monkeypatch.setattr(worker_tasks, "_safe_publish_run_event", _async_noop)
    monkeypatch.setattr(worker_tasks, "_safe_invalidate_stats_cache", _async_noop)

    async def finish(_db, child, _case, _vars):
        nonlocal stopped
        child.status = RunStatus(last) if child.iteration_index == 1 else RunStatus.passed
        stopped = child.iteration_index == 1

    asyncio.run(worker_tasks._execute_parameterized(db, parent, case, {}, dispatch_case_fn=finish))
    assert parent.status == RunStatus.cancelled
    assert parent.result_summary["iteration_cancelled_count"] == 0
    assert parent.result_summary["iteration_not_started"] == 0
    assert parent.result_summary[f"iteration_{last}"] == (2 if last == "passed" else 1)
