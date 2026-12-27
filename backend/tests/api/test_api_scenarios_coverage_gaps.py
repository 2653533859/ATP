"""使用临时数据库覆盖场景 CRUD 和权限，工作流、数据流与调试端点使用本地替身。"""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import api_scenarios
from app.models.api_scenario import ApiScenario
from app.models.bootstrap import load_all_models
from app.services import api_scenario_store as store
from tests.scenario_db import scenario_db_fixture as scenario_db_fixture
from app.models.user import UserRole
from app.models.user_project import ProjectRole
from app.services.workflow_dag_engine import WorkflowDagError
from app.services.workflow_dataflow_validator import WorkflowDataflowError
from app.services.workflow_debugger import WorkflowDebuggerError

load_all_models()


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows if rows is not None else []
        self._scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeDB:
    """极简异步会话：execute 走预置队列，其余写操作只记录调用。"""

    def __init__(self, results=None):
        self.results = list(results or [])
        self.execute_calls = 0

    async def execute(self, _statement):
        self.execute_calls += 1
        return self.results.pop(0) if self.results else _Result()


def _user(role=UserRole.engineer, user_id=1):
    return SimpleNamespace(id=user_id, username="amy", role=role)


def _scenario(sid=1, *, project_id=1, module_id=None, name="场景A", updated="2026-11-01T00:00:00+00:00"):
    return ApiScenario(
        id=sid,
        project_id=project_id,
        module_id=module_id,
        name=name,
        updated_at=datetime.fromisoformat(updated),
        steps=[],
    )


def _access_recorder(monkeypatch):
    calls = []

    async def fake_access(_db, _user_obj, project_id, role):
        calls.append((project_id, role))

    monkeypatch.setattr(api_scenarios, "assert_project_access", fake_access)
    return calls


def test_bind_source_cases_returns_input_without_source_ids():
    steps = [{"url": "/a"}, {"sourceCaseId": True}, {"sourceCaseId": "11"}, {"sourceCaseId": 1.5}]
    db = _FakeDB()
    assert asyncio.run(api_scenarios._bind_source_cases(db, 1, steps)) is steps
    assert db.execute_calls == 0


def test_bind_source_cases_does_not_mix_invalid_ids_with_valid_steps():
    db = _FakeDB(results=[_Result(rows=[])])
    steps = [{"sourceCaseId": 1}, {"sourceCaseId": [1]}, {"sourceCaseId": True}]
    bound = asyncio.run(api_scenarios._bind_source_cases(db, 1, steps))
    assert bound == steps
    assert db.execute_calls == 1


def test_bind_source_cases_drops_fingerprint_for_missing_source():
    db = _FakeDB(results=[_Result(rows=[])])
    step = {"sourceCaseId": 5, "sourceCaseFingerprint": "f" * 64, "url": "/a"}
    bound = asyncio.run(api_scenarios._bind_source_cases(db, 1, [step]))
    assert "sourceCaseFingerprint" not in bound[0]
    assert step["sourceCaseFingerprint"] == "f" * 64
    assert db.execute_calls == 1


def test_bind_source_cases_preserve_or_recompute_fingerprint(monkeypatch):
    calls = []

    def fake_fingerprint(case):
        calls.append(case.id)
        return "a" * 64

    monkeypatch.setattr(api_scenarios, "case_request_fingerprint", fake_fingerprint)
    source = SimpleNamespace(id=11, config={})
    db = _FakeDB(results=[_Result(rows=[source])] * 4)

    valid = "b" * 64
    kept = asyncio.run(
        api_scenarios._bind_source_cases(
            db, 7, [{"sourceCaseId": 11, "sourceCaseFingerprint": valid}], preserve_existing=True
        )
    )
    assert kept[0]["sourceCaseFingerprint"] == valid and calls == []

    invalid = asyncio.run(
        api_scenarios._bind_source_cases(
            db, 7, [{"sourceCaseId": 11, "sourceCaseFingerprint": "XYZ"}], preserve_existing=True
        )
    )
    assert invalid[0]["sourceCaseFingerprint"] == "a" * 64 and calls == [11]

    weird = asyncio.run(
        api_scenarios._bind_source_cases(
            db, 7, [{"sourceCaseId": 11, "sourceCaseFingerprint": 123}], preserve_existing=True
        )
    )
    assert weird[0]["sourceCaseFingerprint"] == "a" * 64 and calls == [11, 11]

    recomputed = asyncio.run(
        api_scenarios._bind_source_cases(db, 7, [{"sourceCaseId": 11, "sourceCaseFingerprint": valid}])
    )
    assert recomputed[0]["sourceCaseFingerprint"] == "a" * 64 and calls == [11, 11, 11]


# ── 场景列表/详情/创建 ───────────────────────────────────────


@pytest.mark.asyncio
async def test_list_api_scenarios_admin_returns_all_sorted(scenario_db):
    scenario_db.add_all(
        [
            _scenario(1, updated="2026-11-02T10:00:00+00:00"),
            _scenario(2, updated="2026-11-01T10:00:00+00:00"),
            _scenario(3, updated="2026-10-31T10:00:00+00:00"),
        ]
    )
    await scenario_db.commit()
    result = await api_scenarios.list_api_scenarios(None, None, None, _user(role=UserRole.admin), scenario_db)
    assert [item["id"] for item in result] == [1, 2, 3]


def test_list_api_scenarios_requires_project_for_non_admin():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            api_scenarios.list_api_scenarios(
                project_id=None, module_id=None, keyword=None, current_user=_user(), db=_FakeDB()
            )
        )
    assert exc.value.status_code == 400
    assert exc.value.detail == "project_id is required"


@pytest.mark.asyncio
async def test_list_api_scenarios_filters_project_module_and_keyword(monkeypatch, scenario_db):
    calls = _access_recorder(monkeypatch)
    scenario_db.add_all(
        [
            _scenario(1, project_id=1, module_id=5, name="订单创建", updated="2026-11-02T10:00:00+00:00"),
            _scenario(2, project_id=2, module_id=6, name="支付回归", updated="2026-11-01T10:00:00+00:00"),
        ]
    )
    await scenario_db.commit()
    admin = _user(role=UserRole.admin)
    by_project = await api_scenarios.list_api_scenarios(1, None, None, _user(), scenario_db)
    assert [item["id"] for item in by_project] == [1]
    assert calls == [(1, ProjectRole.viewer)]
    assert await api_scenarios.list_api_scenarios(1, 6, None, admin, scenario_db) == []
    for keyword, expected in [("订单", [1]), ("scn-0002", [2]), ("   ", [1, 2]), ("", [1, 2])]:
        result = await api_scenarios.list_api_scenarios(None, None, keyword, admin, scenario_db)
        assert [item["id"] for item in result] == expected


@pytest.mark.asyncio
async def test_get_api_scenario_access_and_404(monkeypatch, scenario_db):
    calls = _access_recorder(monkeypatch)
    scenario_db.add(_scenario(1, project_id=5))
    await scenario_db.commit()
    found = await api_scenarios.get_api_scenario(1, _user(), scenario_db)
    assert found["id"] == 1 and calls == [(5, ProjectRole.viewer)]
    with pytest.raises(HTTPException) as exc:
        await api_scenarios.get_api_scenario(99, _user(), scenario_db)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_create_api_scenario_binds_steps_and_persists(scenario_db, monkeypatch):
    calls = _access_recorder(monkeypatch)
    body = api_scenarios.ApiScenarioSaveIn(
        project_id=1,
        module_id=5,
        name="  订单场景  ",
        description="  说明  ",
        env_id=3,
        steps=[{"sourceCaseId": 99, "url": "/a"}, {"url": "/b"}],
    )
    record = await api_scenarios.create_api_scenario(body, _user(), scenario_db)
    assert record["id"] == 1 and record["scenario_code"] == "SCN-0001"
    assert record["name"] == "订单场景" and record["description"] == "说明"
    assert record["step_count"] == 2 and record["env_id"] == 3 and record["module_id"] == 5
    assert record["last_run_status"] is None and record["last_run_at"] is None
    assert all("sourceCaseFingerprint" not in step for step in record["steps"])
    assert await store.read_project_scenarios_snapshot(scenario_db, 1) == [record]
    assert calls == [(1, ProjectRole.editor)]
    second = await api_scenarios.create_api_scenario(
        api_scenarios.ApiScenarioSaveIn(project_id=1, name="第二个场景"), _user(), scenario_db
    )
    assert second["id"] == 2 and second["scenario_code"] == "SCN-0002"


@pytest.mark.asyncio
@pytest.mark.parametrize("refs", [{"module_id": 6}, {"env_id": 99}])
async def test_rejects_foreign_module_and_missing_environment(scenario_db, monkeypatch, refs):
    _access_recorder(monkeypatch)
    with pytest.raises(HTTPException) as exc:
        await api_scenarios.create_api_scenario(
            api_scenarios.ApiScenarioSaveIn(project_id=1, name="场景", **refs), _user(), scenario_db
        )
    assert exc.value.status_code == 422
    assert await store.read_project_scenarios_snapshot(scenario_db, 1) == []


@pytest.mark.asyncio
async def test_missing_target_project_is_not_written(scenario_db, monkeypatch):
    _access_recorder(monkeypatch)
    with pytest.raises(HTTPException) as exc:
        await api_scenarios.create_api_scenario(
            api_scenarios.ApiScenarioSaveIn(project_id=9999, name="场景"), _user(), scenario_db
        )
    assert exc.value.status_code == 404
    assert await store.read_project_scenarios_snapshot(scenario_db, None) == []


@pytest.mark.asyncio
async def test_update_api_scenario_cross_project_and_404(scenario_db, monkeypatch):
    calls = _access_recorder(monkeypatch)
    scenario_db.add_all([_scenario(1, project_id=2), _scenario(2, project_id=1)])
    await scenario_db.commit()
    body = api_scenarios.ApiScenarioSaveIn(project_id=1, name="  新名  ")
    updated = await api_scenarios.update_api_scenario(2, body, _user(), scenario_db)
    assert updated["name"] == "新名" and updated["step_count"] == 0
    assert updated["project_id"] == 1 and updated["module_id"] is None
    assert calls == [(1, ProjectRole.editor)]
    migrated = await api_scenarios.update_api_scenario(1, body, _user(), scenario_db)
    assert migrated["project_id"] == 1 and migrated["version"] == 2
    assert calls == [(1, ProjectRole.editor), (1, ProjectRole.editor), (2, ProjectRole.editor)]
    with pytest.raises(HTTPException) as exc:
        await api_scenarios.update_api_scenario(99, body, _user(), scenario_db)
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as conflict:
        await api_scenarios.update_api_scenario(1, body, _user(), scenario_db)
    assert conflict.value.status_code == 409


@pytest.mark.asyncio
async def test_record_api_scenario_run_updates_and_404(scenario_db, monkeypatch):
    calls = _access_recorder(monkeypatch)
    scenario_db.add(_scenario(1, project_id=3, name="A"))
    await scenario_db.commit()
    body = api_scenarios.ApiScenarioRunRecordIn(status="failed", duration_ms=88)
    updated = await api_scenarios.record_api_scenario_run(1, body, _user(), scenario_db)
    assert updated["last_run_status"] == "failed"
    assert updated["last_run_duration_ms"] == 88 and updated["last_run_at"]
    assert calls == [(3, ProjectRole.editor)]
    assert await store.get_scenario(scenario_db, 1) == updated
    default = await api_scenarios.record_api_scenario_run(
        1, api_scenarios.ApiScenarioRunRecordIn(), _user(), scenario_db
    )
    assert default["last_run_status"] == "passed" and default["last_run_duration_ms"] == 0
    assert calls == [(3, ProjectRole.editor), (3, ProjectRole.editor)]
    with pytest.raises(HTTPException) as exc:
        await api_scenarios.record_api_scenario_run(9, body, _user(), scenario_db)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_delete_api_scenario_removes_and_checks_access(scenario_db, monkeypatch):
    calls = _access_recorder(monkeypatch)
    scenario_db.add_all([_scenario(1, project_id=5), _scenario(2, project_id=6)])
    await scenario_db.commit()
    assert await api_scenarios.delete_api_scenario(1, _user(), scenario_db) is None
    assert calls == [(5, ProjectRole.editor)]
    assert [item["id"] for item in await store.read_project_scenarios_snapshot(scenario_db, None)] == [2]
    assert await api_scenarios.delete_api_scenario(2, _user(), scenario_db) is None
    assert calls == [(5, ProjectRole.editor), (6, ProjectRole.editor)]
    assert await store.read_project_scenarios_snapshot(scenario_db, None) == []
    with pytest.raises(HTTPException) as exc:
        await api_scenarios.delete_api_scenario(9, _user(), scenario_db)
    assert exc.value.status_code == 404


# ── 工作流 DAG / 数据流端点 ──────────────────────────────────


def test_validate_workflow_dag_endpoint_success_and_error(monkeypatch):
    captured = []

    def fake_validate(nodes):
        captured.append(nodes)
        return [{"id": "b"}, {"id": 7}]

    monkeypatch.setattr(api_scenarios, "validate_and_toposort_workflow", fake_validate)
    body = api_scenarios.WorkflowDagValidateIn(nodes=[{"id": "a"}])

    result = asyncio.run(api_scenarios.validate_workflow_dag_endpoint(body=body, _user=_user()))

    assert captured == [[{"id": "a"}]]
    assert result == {
        "valid": True,
        "total_nodes": 2,
        "execution_order": ["b", "7"],
        "sorted_nodes": [{"id": "b"}, {"id": 7}],
    }

    def boom(_nodes):
        raise WorkflowDagError("存在环路依赖")

    monkeypatch.setattr(api_scenarios, "validate_and_toposort_workflow", boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(api_scenarios.validate_workflow_dag_endpoint(body=body, _user=_user()))
    assert exc.value.status_code == 400 and exc.value.detail == "存在环路依赖"


def test_execute_workflow_dag_endpoint_forwards_and_maps_error(monkeypatch):
    recorded = {}

    async def fake_execute(payload, *, initial_context, failure_strategy):
        recorded["payload"] = payload
        recorded["initial_context"] = initial_context
        recorded["failure_strategy"] = failure_strategy
        return {"status": "completed", "executed": ["a"]}

    monkeypatch.setattr(api_scenarios, "execute_workflow_dag", fake_execute)
    body = api_scenarios.WorkflowDagExecuteIn(
        nodes=[{"id": "a"}], initial_context={"uid": 3}, failure_strategy="continue"
    )

    result = asyncio.run(api_scenarios.execute_workflow_dag_endpoint(body=body, _user=_user()))

    assert result == {"status": "completed", "executed": ["a"]}
    assert recorded == {
        "payload": {"nodes": [{"id": "a"}]},
        "initial_context": {"uid": 3},
        "failure_strategy": "continue",
    }

    async def boom(*_args, **_kwargs):
        raise WorkflowDagError("节点执行失败")

    monkeypatch.setattr(api_scenarios, "execute_workflow_dag", boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(api_scenarios.execute_workflow_dag_endpoint(body=body, _user=_user()))
    assert exc.value.status_code == 400


def test_validate_workflow_dataflow_endpoint_maps_errors(monkeypatch):
    recorded = {}

    def fake_validate(nodes, *, initial_context, strict):
        recorded["nodes"] = nodes
        recorded["initial_context"] = initial_context
        recorded["strict"] = strict
        return {"valid": True, "issues": []}

    monkeypatch.setattr(api_scenarios, "validate_workflow_dataflow_topology", fake_validate)
    body = api_scenarios.WorkflowDataflowValidateIn(nodes=[{"id": "a"}], initial_context={"uid": 1}, strict=True)

    result = asyncio.run(api_scenarios.validate_workflow_dataflow_endpoint(body=body, _user=_user()))

    assert result == {"valid": True, "issues": []}
    assert recorded == {"nodes": [{"id": "a"}], "initial_context": {"uid": 1}, "strict": True}

    def boom_dataflow(*_args, **_kwargs):
        raise WorkflowDataflowError("未声明变量")

    monkeypatch.setattr(api_scenarios, "validate_workflow_dataflow_topology", boom_dataflow)
    with pytest.raises(HTTPException) as dataflow_exc:
        asyncio.run(api_scenarios.validate_workflow_dataflow_endpoint(body=body, _user=_user()))
    assert dataflow_exc.value.status_code == 400 and dataflow_exc.value.detail == "未声明变量"

    def boom_dag(*_args, **_kwargs):
        raise WorkflowDagError("存在环路依赖")

    monkeypatch.setattr(api_scenarios, "validate_workflow_dataflow_topology", boom_dag)
    with pytest.raises(HTTPException) as dag_exc:
        asyncio.run(api_scenarios.validate_workflow_dataflow_endpoint(body=body, _user=_user()))
    assert dag_exc.value.status_code == 400


# ── 调试会话端点 ──────────────────────────────────────────────


def test_start_workflow_debug_endpoint_success_and_error(monkeypatch):
    recorded = {}

    def fake_create(payload, *, breakpoints, initial_context, watchers, **_kw):
        recorded["payload"] = payload
        recorded["breakpoints"] = breakpoints
        recorded["initial_context"] = initial_context
        recorded["watchers"] = watchers
        return {"session_id": "s1", "status": "paused"}

    monkeypatch.setattr(api_scenarios, "create_debug_session", fake_create)
    body = api_scenarios.WorkflowDebugStartIn(
        nodes=[{"id": "a"}], breakpoints=["a"], initial_context={"uid": 2}, watchers=["ctx.x"]
    )

    result = asyncio.run(api_scenarios.start_workflow_debug_endpoint(body=body, _user=_user()))

    assert result == {"session_id": "s1", "status": "paused"}
    assert recorded == {
        "payload": {"nodes": [{"id": "a"}]},
        "breakpoints": ["a"],
        "initial_context": {"uid": 2},
        "watchers": ["ctx.x"],
    }

    def boom(*_args, **_kwargs):
        raise WorkflowDagError("存在环路依赖")

    monkeypatch.setattr(api_scenarios, "create_debug_session", boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(api_scenarios.start_workflow_debug_endpoint(body=body, _user=_user()))
    assert exc.value.status_code == 400


def test_debug_session_step_resume_get_stop(monkeypatch):
    async def fake_step(session_id, **_kw):
        return {"session_id": session_id, "status": "paused", "cursor": 1}

    monkeypatch.setattr(api_scenarios, "step_debug_session", fake_step)
    stepped = asyncio.run(api_scenarios.step_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert stepped == {"session_id": "s1", "status": "paused", "cursor": 1}

    async def boom_step(_session_id, **_kw):
        raise WorkflowDebuggerError("调试会话不存在")

    monkeypatch.setattr(api_scenarios, "step_debug_session", boom_step)
    with pytest.raises(HTTPException) as step_exc:
        asyncio.run(api_scenarios.step_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert step_exc.value.status_code == 404

    async def fake_resume(session_id, **_kw):
        return {"session_id": session_id, "status": "completed"}

    monkeypatch.setattr(api_scenarios, "resume_debug_session", fake_resume)
    resumed = asyncio.run(api_scenarios.resume_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert resumed["status"] == "completed"

    async def boom_resume(_session_id, **_kw):
        raise WorkflowDebuggerError("调试会话不存在")

    monkeypatch.setattr(api_scenarios, "resume_debug_session", boom_resume)
    with pytest.raises(HTTPException) as resume_exc:
        asyncio.run(api_scenarios.resume_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert resume_exc.value.status_code == 404

    def fake_get(session_id, **_kw):
        return {"session_id": session_id, "status": "paused"}

    monkeypatch.setattr(api_scenarios, "get_debug_session", fake_get)
    fetched = asyncio.run(api_scenarios.get_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert fetched["status"] == "paused"

    def boom_get(_session_id, **_kw):
        raise WorkflowDebuggerError("调试会话不存在")

    monkeypatch.setattr(api_scenarios, "get_debug_session", boom_get)
    with pytest.raises(HTTPException) as get_exc:
        asyncio.run(api_scenarios.get_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert get_exc.value.status_code == 404

    monkeypatch.setattr(api_scenarios, "stop_debug_session", lambda _session_id, **_kw: True)
    assert asyncio.run(api_scenarios.stop_workflow_debug_endpoint(session_id="s1", _user=_user())) is None

    monkeypatch.setattr(api_scenarios, "stop_debug_session", lambda _session_id, **_kw: False)
    with pytest.raises(HTTPException) as stop_exc:
        asyncio.run(api_scenarios.stop_workflow_debug_endpoint(session_id="s1", _user=_user()))
    assert stop_exc.value.status_code == 404
    assert stop_exc.value.detail == "调试会话不存在或已释放"


def test_require_workflow_editor_rejects_viewer_and_accepts_editor():
    class _MembershipDB:
        def __init__(self, membership):
            self._membership = membership

        async def execute(self, _stmt):
            class _R:
                def __init__(self, m):
                    self._m = m

                def scalars(self):
                    return self

                def first(self):
                    return self._m

            return _R(self._membership)

    viewer_only = _user(role=UserRole.tester, user_id=7)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(api_scenarios._require_workflow_editor(current_user=viewer_only, db=_MembershipDB(None)))
    assert exc.value.status_code == 403

    editor_user = asyncio.run(
        api_scenarios._require_workflow_editor(
            current_user=viewer_only,
            db=_MembershipDB(SimpleNamespace(project_id=1, role=ProjectRole.editor)),
        )
    )
    assert editor_user is viewer_only

    admin_user = _user(role=UserRole.admin, user_id=99)
    assert (
        asyncio.run(api_scenarios._require_workflow_editor(current_user=admin_user, db=_MembershipDB(None)))
        is admin_user
    )


def test_debug_session_owner_isolation(monkeypatch):
    started = asyncio.run(
        api_scenarios.start_workflow_debug_endpoint(
            body=api_scenarios.WorkflowDebugStartIn(nodes=[{"id": "n1", "type": "script"}], breakpoints=["n1"]),
            _user=_user(role=UserRole.engineer, user_id=101),
        )
    )
    sid = started["session_id"]
    try:
        with pytest.raises(HTTPException) as get_exc:
            asyncio.run(
                api_scenarios.get_workflow_debug_endpoint(
                    session_id=sid,
                    _user=_user(role=UserRole.engineer, user_id=202),
                )
            )
        assert get_exc.value.status_code == 403

        with pytest.raises(HTTPException) as stop_exc:
            asyncio.run(
                api_scenarios.stop_workflow_debug_endpoint(
                    session_id=sid,
                    _user=_user(role=UserRole.engineer, user_id=202),
                )
            )
        assert stop_exc.value.status_code == 403
    finally:
        asyncio.run(
            api_scenarios.stop_workflow_debug_endpoint(
                session_id=sid,
                _user=_user(role=UserRole.engineer, user_id=101),
            )
        )


@pytest.mark.asyncio
async def test_record_run_editor_403(scenario_db, monkeypatch):
    scenario_db.add(_scenario(1, project_id=3, name="A"))
    await scenario_db.commit()

    async def deny_editor(_db, _u, _pid, _role):
        raise HTTPException(status_code=403, detail="需要项目编辑权限")

    monkeypatch.setattr(api_scenarios, "assert_project_access", deny_editor)
    with pytest.raises(HTTPException) as rec_exc:
        await api_scenarios.record_api_scenario_run(
            scenario_id=1,
            body=api_scenarios.ApiScenarioRunRecordIn(status="passed", duration_ms=10),
            current_user=_user(role=UserRole.tester, user_id=202),
            db=scenario_db,
        )
    assert rec_exc.value.status_code == 403
