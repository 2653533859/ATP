import asyncio
import importlib
import sys
import types
import pytest

_REAL_BOOTSTRAP = importlib.import_module("app.models.bootstrap")
_REAL_TRACING = importlib.import_module("app.core.tracing")
_REAL_CASE_MODELS = importlib.import_module("app.models.case")
_REAL_SUITE_MODELS = importlib.import_module("app.models.suite")
_REAL_CASE_DISPATCH = importlib.import_module("app.worker.case_dispatch")
_REAL_ENCRYPTION = importlib.import_module("app.core.encryption")


class FakeCeleryApp:
    def task(self, *args, **kwargs):
        def decorator(func):
            return func

        return decorator


sys.modules["app.worker.celery_app"] = types.SimpleNamespace(celery_app=FakeCeleryApp())
sys.modules["app.worker.case_dispatch"] = types.SimpleNamespace(dispatch_case=None)
sys.modules["app.models.bootstrap"] = types.SimpleNamespace(load_all_models=lambda: None)
sys.modules["app.core.redis_client"] = types.SimpleNamespace(
    publish_run_event=None,
    delete_json_cache_pattern=None,
    get_json_cache=lambda *args, **kwargs: None,
    set_json_cache=lambda *args, **kwargs: None,
    delete_json_cache=lambda *args, **kwargs: None,
)
sys.modules["app.core.encryption"] = types.SimpleNamespace(decrypt_env_vars=lambda values: values)
sys.modules["app.core.tracing"] = types.SimpleNamespace(
    get_trace_id=lambda: None,
    generate_trace_id=lambda: "trace-suite",
    set_trace_id=lambda value: value,
    reset_trace_id=lambda _token: None,
    attach_app_trace_id_to_current_span=lambda *args, **kwargs: None,
)
sys.modules.pop("app.worker.tasks", None)

from app.worker import tasks

sys.modules["app.models.bootstrap"] = _REAL_BOOTSTRAP
sys.modules["app.core.tracing"] = _REAL_TRACING
sys.modules["app.worker.case_dispatch"] = _REAL_CASE_DISPATCH
sys.modules["app.core.encryption"] = _REAL_ENCRYPTION


class _FakeRunStatusValue:
    def __init__(self, value: str):
        self.value = value


class _FakeRunStatus:
    pending = _FakeRunStatusValue("pending")
    running = _FakeRunStatusValue("running")
    passed = _FakeRunStatusValue("passed")
    failed = _FakeRunStatusValue("failed")
    error = _FakeRunStatusValue("error")


class _FakeSuiteRunStatus:
    passed = "passed"
    failed = "failed"


class _FakeCase:
    def __init__(self, case_id: int, name: str, case_type=None):
        self.id = case_id
        self.name = name
        self.case_type = case_type
        self.status = "active"
        self.review_status = "approved"
        self.automation_status = "auto"


class _FakeDB:
    def __init__(self, cases: dict[int, _FakeCase]):
        self.cases = cases

    async def get(self, model, pk):
        if getattr(model, "__name__", "") == "TestCase":
            return self.cases.get(pk)
        return None


class _AsyncSessionContext:
    def __init__(self, db):
        self.db = db

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *_args):
        return False


class _FakeSuiteRun:
    def __init__(self):
        self.id = 31
        self.identity_token = "suite-config-test"
        self.status = None
        self.case_run_ids = []
        self.result_summary = {}
        self.trace_id = "trace-suite"
        self.triggered_by = 7
        self.environment = None


@pytest.fixture(autouse=True)
def _active_group(monkeypatch):
    # These tests isolate execution configuration. Identity/cancel persistence
    # is exercised against a real database in test_group_execution_recovery.
    monkeypatch.setattr(tasks, "is_group_cancelled", lambda *_args: False)


class _FakeSuite:
    def __init__(self, case_ids, config):
        self.case_ids = case_ids
        self.config = config


def test_normalize_suite_config_falls_back_to_safe_defaults():
    result = tasks._normalize_suite_config(
        {
            "execution_mode": "invalid",
            "max_workers": "x",
            "fail_strategy": "unknown",
            "min_pass_rate": "oops",
        }
    )

    assert result == {
        "execution_mode": "sequential",
        "max_workers": 5,
        "fail_strategy": "continue",
        "min_pass_rate": 0.8,
    }


def test_suite_fixtures_share_setup_variables_and_record_teardown(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )
    received = []

    async def fake_execute(_db, _suite_run, case, extra_vars, **_kwargs):
        received.append(dict(extra_vars))
        return {"case_id": case.id, "run_id": case.id + 100, "status": "passed"}

    async def no_flaky(*_args):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", no_flaky)
    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        [{"case_id": 1, "sort": 0}],
        {
            "shared_variables": {"tenant": "demo"},
            "fixtures": {
                "setup": [{"action": "set_variable", "variable": "token", "value": "{{tenant}}-token"}],
                "teardown": [{"action": "delete_variable", "variable": "token"}],
            },
        },
    )

    asyncio.run(tasks._execute_suite_cases(_FakeDB({1: _FakeCase(1, "Case-1")}), suite_run, suite, {}))

    assert received == [{"tenant": "demo", "token": "demo-token"}]
    assert suite_run.result_summary["fixtures"]["status"] == "passed"
    assert suite_run.result_summary["fixtures"]["setup"] == [{"action": "set_variable", "variable": "token"}]


def test_suite_run_should_stop_for_fast_fail():
    should_stop = tasks._suite_run_should_stop(
        {"total": 1, "passed": 0, "failed": 1, "error": 0, "skipped": 0},
        3,
        "fast-fail",
        0.8,
    )

    assert should_stop is True


def test_suite_run_should_stop_for_minimum_pass_rate():
    should_stop = tasks._suite_run_should_stop(
        {"total": 2, "passed": 0, "failed": 2, "error": 0, "skipped": 0},
        3,
        "require-minimum-pass-rate",
        0.5,
    )

    assert should_stop is True


def test_execute_suite_cases_marks_remaining_cases_skipped_on_fast_fail(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )

    results = {
        1: {"case_id": 1, "case_name": "Case-1", "run_id": 101, "status": "failed"},
        2: {"case_id": 2, "case_name": "Case-2", "run_id": 102, "status": "passed"},
        3: {"case_id": 3, "case_name": "Case-3", "run_id": 103, "status": "passed"},
    }

    async def fake_execute_case_run(_db, _suite_run, case, _extra_vars):
        return results[case.id]

    async def fake_mark_flaky_case_results(_db, _case_run_results):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute_case_run)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", fake_mark_flaky_case_results)

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[
            {"case_id": 1, "sort": 0},
            {"case_id": 2, "sort": 1},
            {"case_id": 3, "sort": 2},
        ],
        config={"execution_mode": "sequential", "fail_strategy": "fast-fail"},
    )
    db = _FakeDB(
        {
            1: _FakeCase(1, "Case-1"),
            2: _FakeCase(2, "Case-2"),
            3: _FakeCase(3, "Case-3"),
        }
    )

    asyncio.run(tasks._execute_suite_cases(db, suite_run, suite, {}))

    assert suite_run.status == "failed"
    assert suite_run.result_summary["failed"] == 1
    assert suite_run.result_summary["skipped"] == 2
    assert suite_run.case_run_ids[1]["status"] == "skipped"
    assert suite_run.case_run_ids[2]["status"] == "skipped"


def test_execute_suite_cases_uses_parallel_batches_and_collects_results(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )

    started: list[int] = []

    async def fake_execute_case_run(_db, _suite_run, case, _extra_vars):
        started.append(case.id)
        await asyncio.sleep(0)
        return {"case_id": case.id, "case_name": case.name, "run_id": 100 + case.id, "status": "passed"}

    async def fake_mark_flaky_case_results(_db, _case_run_results):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute_case_run)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", fake_mark_flaky_case_results)

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[
            {"case_id": 1, "sort": 0},
            {"case_id": 2, "sort": 1},
            {"case_id": 3, "sort": 2},
        ],
        config={"execution_mode": "parallel", "max_workers": 2, "fail_strategy": "continue"},
    )
    db = _FakeDB(
        {
            1: _FakeCase(1, "Case-1"),
            2: _FakeCase(2, "Case-2"),
            3: _FakeCase(3, "Case-3"),
        }
    )

    asyncio.run(tasks._execute_suite_cases(db, suite_run, suite, {}))

    assert started == [1, 2, 3]
    assert suite_run.status == "passed"
    assert suite_run.result_summary["passed"] == 3
    assert suite_run.result_summary["execution_mode"] == "parallel"
    assert suite_run.result_summary["max_workers"] == 2


def test_parallel_suite_uses_an_isolated_database_session_per_case(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )

    class _RealSessionLikeDB(_FakeDB):
        async def run_sync(self, *_args, **_kwargs):
            return None

    parent_db = _RealSessionLikeDB(
        {
            1: _FakeCase(1, "Case-1"),
            2: _FakeCase(2, "Case-2"),
        }
    )
    child_dbs = [
        _FakeDB({1: _FakeCase(1, "Case-1"), 2: _FakeCase(2, "Case-2")}),
        _FakeDB({1: _FakeCase(1, "Case-1"), 2: _FakeCase(2, "Case-2")}),
    ]
    opened: list[object] = []
    seen: list[object] = []

    def new_session():
        child_db = child_dbs[len(opened)]
        opened.append(child_db)
        return _AsyncSessionContext(child_db)

    async def fake_execute_case_run(case_db, _suite_run, case, _extra_vars):
        seen.append(case_db)
        return {"case_id": case.id, "case_name": case.name, "run_id": 100 + case.id, "status": "passed"}

    async def fake_mark_flaky_case_results(_db, _case_run_results):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute_case_run)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", fake_mark_flaky_case_results)

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[{"case_id": 1, "sort": 0}, {"case_id": 2, "sort": 1}],
        config={"execution_mode": "parallel", "max_workers": 2, "fail_strategy": "continue"},
    )
    # The implementation resolves the factory through this seam so the test
    # does not open a real PostgreSQL connection.
    monkeypatch.setattr(tasks, "_new_parallel_session", new_session)
    asyncio.run(tasks._execute_suite_cases(parent_db, suite_run, suite, {}))

    assert len(opened) == 2
    assert len({id(item) for item in seen}) == 2
    assert suite_run.status == "passed"


@pytest.mark.parametrize(
    ("queues", "parent_queue", "mode", "remote_ids"),
    [
        ("default,maintenance, web.single ,protocol.single", "default", "sequential", set()),
        ("default,web.single,protocol.single", "default", "parallel", set()),
        ("default,protocol.single,web.single", "protocol.single", "sequential", set()),
        ("default,web.single", "default", "sequential", {1}),
        ("default,protocol.single", "default", "sequential", {2}),
        ("default,web.other,protocol.other", "default", "sequential", {1, 2}),
    ],
)
def test_mixed_suite_only_enqueues_children_on_other_workers(monkeypatch, queues, parent_queue, mode, remote_ids):
    from app.models.case import CaseType
    from app.services.execution_routing import settings

    monkeypatch.setattr(settings, "WEB_EXECUTION_QUEUE", "web.single")
    monkeypatch.setattr(settings, "PROTOCOL_EXECUTION_QUEUE", "protocol.single")
    monkeypatch.setattr(settings, "CELERY_QUEUES", queues)
    db = _FakeDB({1: _FakeCase(1, "API", CaseType.api), 2: _FakeCase(2, "Web", CaseType.web)})
    suite_run = _FakeSuiteRun()
    suite = _FakeSuite([{"case_id": 1}, {"case_id": 2}], {"execution_mode": mode, "max_workers": 2})
    routed = {}

    async def execute(_db, _suite_run, case, _extra_vars, **kwargs):
        routed[case.id] = bool(kwargs.get("route_to_worker"))
        return {"case_id": case.id, "run_id": 100 + case.id, "status": "passed"}

    async def no_flaky_check(*_args):
        pass

    asyncio.run(
        tasks._execute_suite_cases(
            db,
            suite_run,
            suite,
            {},
            execution_queue=parent_queue,
            execute_case_fn=execute,
            mark_flaky_fn=no_flaky_check,
            new_parallel_session_fn=lambda: _AsyncSessionContext(db),
        )
    )
    assert routed == {1: 1 in remote_ids, 2: 2 in remote_ids}
    assert suite_run.result_summary["passed"] == 2


def test_mixed_suite_routes_device_children_to_their_worker(monkeypatch):
    from app.models.case import CaseType

    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )

    routed: list[bool] = []

    async def fake_execute_case_run(_db, _suite_run, case, _extra_vars, **kwargs):
        routed.append(bool(kwargs.get("route_to_worker")))
        return {"case_id": case.id, "case_name": case.name, "run_id": 100 + case.id, "status": "passed"}

    async def fake_mark_flaky_case_results(_db, _case_run_results):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute_case_run)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", fake_mark_flaky_case_results)

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[{"case_id": 1, "sort": 0}, {"case_id": 2, "sort": 1}],
        config={"execution_mode": "sequential", "fail_strategy": "continue"},
    )
    db = _FakeDB(
        {
            1: _FakeCase(1, "API case", CaseType.api),
            2: _FakeCase(2, "Android case", CaseType.android),
        }
    )

    asyncio.run(tasks._execute_suite_cases(db, suite_run, suite, {}))

    assert routed == [False, True]
    assert suite_run.status == "passed"


def test_device_suite_inside_mixed_plan_routes_when_parent_is_default(monkeypatch):
    from app.models.case import CaseType

    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )

    routed: list[bool] = []

    async def fake_execute_case_run(_db, _suite_run, case, _extra_vars, **kwargs):
        routed.append(bool(kwargs.get("route_to_worker")))
        return {"case_id": case.id, "case_name": case.name, "run_id": 100 + case.id, "status": "passed"}

    async def fake_mark_flaky_case_results(_db, _case_run_results):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute_case_run)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", fake_mark_flaky_case_results)

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[{"case_id": 1, "sort": 0}, {"case_id": 2, "sort": 1}],
        config={"execution_mode": "sequential", "fail_strategy": "continue"},
    )
    db = _FakeDB(
        {
            1: _FakeCase(1, "Android case 1", CaseType.android),
            2: _FakeCase(2, "Android case 2", CaseType.android),
        }
    )

    asyncio.run(tasks._execute_suite_cases(db, suite_run, suite, {}, execution_queue="default"))

    assert routed == [True, True]
    assert suite_run.status == "passed"


def test_device_suite_stays_inline_on_matching_parent_queue(monkeypatch):
    from app.models.case import CaseType

    monkeypatch.setitem(
        sys.modules,
        "app.models.case",
        types.SimpleNamespace(TestCase=type("TestCase", (), {}), CaseType=_REAL_CASE_MODELS.CaseType),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.models.suite",
        types.SimpleNamespace(SuiteRunStatus=_FakeSuiteRunStatus, TestSuite=_REAL_SUITE_MODELS.TestSuite),
    )

    routed: list[bool] = []

    async def fake_execute_case_run(_db, _suite_run, case, _extra_vars, **kwargs):
        routed.append(bool(kwargs.get("route_to_worker")))
        return {"case_id": case.id, "case_name": case.name, "run_id": 100 + case.id, "status": "passed"}

    async def fake_mark_flaky_case_results(_db, _case_run_results):
        return None

    monkeypatch.setattr(tasks, "_execute_case_run", fake_execute_case_run)
    monkeypatch.setattr(tasks, "_mark_flaky_case_results", fake_mark_flaky_case_results)

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[{"case_id": 1, "sort": 0}],
        config={"execution_mode": "sequential", "fail_strategy": "continue"},
    )
    db = _FakeDB({1: _FakeCase(1, "Android case", CaseType.android)})

    asyncio.run(tasks._execute_suite_cases(db, suite_run, suite, {}, execution_queue="android"))

    assert routed == [False]
    assert suite_run.status == "passed"


def test_suite_orchestrator_propagates_child_case_failure_reason_to_suite_run():
    from app.services import suite_orchestrator

    class _FakeStatus:
        def __init__(self, value: str):
            self.value = value

    suite_run = _FakeSuiteRun()
    suite = _FakeSuite(
        case_ids=[{"case_id": 1, "sort": 0}],
        config={"execution_mode": "sequential", "fail_strategy": "continue"},
    )
    db = _FakeDB({1: _FakeCase(1, "登录接口", "api")})

    async def fake_execute_case(_db, _suite_run, case, _extra_vars, **_kwargs):
        return {
            "case_id": case.id,
            "case_name": case.name,
            "run_id": 234,
            "status": "failed",
            "error": "URL 缺少变量配置",
        }

    async def fake_mark_flaky(_db, _results):
        return None

    asyncio.run(
        suite_orchestrator.execute_suite_cases(
            db,
            suite_run,
            suite,
            {},
            execute_case_fn=fake_execute_case,
            mark_flaky_fn=fake_mark_flaky,
            is_cancelled_fn=lambda *_a, **_kw: False,
        )
    )

    assert suite_run.error_message == "登录接口: URL 缺少变量配置"
    assert suite_run.case_run_ids[0]["error"] == "URL 缺少变量配置"


@pytest.mark.parametrize(
    "field,value", [("status", "deprecated"), ("review_status", "rejected"), ("automation_status", "manual")]
)
def test_suite_checks_current_case_eligibility(field, value):
    from app.services.suite_orchestrator import execute_suite_cases
    from unittest.mock import AsyncMock

    case = _FakeCase(1, "case", "api")
    setattr(case, field, value)
    run = _FakeSuiteRun()
    execute = AsyncMock()
    asyncio.run(
        execute_suite_cases(
            _FakeDB({1: case}),
            run,
            _FakeSuite([{"case_id": 1}], {}),
            {},
            execute_case_fn=execute,
            mark_flaky_fn=AsyncMock(),
            is_cancelled_fn=lambda *args: False,
        )
    )
    execute.assert_not_awaited()
    assert run.status == "failed"
    assert run.case_run_ids[0]["status"] == "error" and run.case_run_ids[0]["run_id"] is None


@pytest.mark.parametrize("items", [[], [{"case_id": 1}]])
def test_suite_never_passes_without_executed_cases(items):
    from app.services.suite_orchestrator import execute_suite_cases
    from unittest.mock import AsyncMock

    run = _FakeSuiteRun()
    asyncio.run(
        execute_suite_cases(
            _FakeDB({1: _FakeCase(1, "case")}),
            run,
            _FakeSuite(items, {}),
            {},
            execute_case_fn=AsyncMock(return_value={"case_id": 1, "status": "skipped"}),
            mark_flaky_fn=AsyncMock(),
            is_cancelled_fn=lambda *args: False,
        )
    )
    assert run.status == "error" and run.error_message
