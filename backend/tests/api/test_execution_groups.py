"""执行恢复面板通过实际 HTTP 路由读取状态和提交取消。"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import execution_groups
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.execution_dispatch import ExecutionDispatch
from app.models.execution_run_lease import ExecutionRunLease
from app.models.group_run_child import GroupRunChild
from app.models.plan import PlanRun, TestPlan
from app.models.project import Project
from app.models.suite import SuiteRun, TestSuite
from app.models.user import UserRole
from app.models.user_project import ProjectRole, UserProject


@pytest_asyncio.fixture
async def groups(monkeypatch):
    # 根 conftest 为其他测试提供空权限桩，本组通过真实成员关系验证读写边界。
    path = Path(__file__).resolve().parents[2] / "app" / "api" / "deps.py"
    spec = importlib.util.spec_from_file_location("_group_access_deps", path)
    assert spec and spec.loader
    deps = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(deps)
    monkeypatch.setattr(deps, "write_access_denied_audit", AsyncMock())
    monkeypatch.setattr(execution_groups, "assert_project_access", deps.assert_project_access)
    monkeypatch.setattr(execution_groups, "get_project_role", deps.get_project_role)
    load_all_models()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tables = (
        Project,
        UserProject,
        TestSuite,
        SuiteRun,
        TestPlan,
        PlanRun,
        ExecutionDispatch,
        ExecutionRunLease,
        GroupRunChild,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[model.__table__ for model in tables])
    async with sessions.begin() as db:
        db.add_all(
            [
                Project(id=1, name="Test", owner_id=1),
                UserProject(user_id=1, project_id=1, role=ProjectRole.editor),
                UserProject(user_id=2, project_id=1, role=ProjectRole.viewer),
                TestSuite(id=2, name="Suite", project_id=1, creator_id=1),
                TestPlan(id=3, name="Plan", project_id=1, creator_id=1),
                SuiteRun(id=5, suite_id=2, triggered_by=1, status="running"),
                PlanRun(id=5, plan_id=3, triggered_by=1, status="pending"),
            ]
        )
    actor = SimpleNamespace(id=1, username="editor", role=UserRole.engineer)
    app = FastAPI()
    app.include_router(execution_groups.router, prefix="/api/v1")

    async def get_db():
        async with sessions() as db:
            yield db

    app.dependency_overrides[execution_groups.get_db] = get_db
    app.dependency_overrides[execution_groups.get_current_user] = lambda: actor
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1/execution-groups/"
        ) as api:
            yield api, actor, sessions
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["suite", "plan"])
async def test_cancel_tracks_only_the_selected_group_and_rejects_stale_revisions(groups, kind):
    api, _, _sessions = groups
    path = f"{kind}/5"
    state = (await api.get(path)).json()
    assert state["kind"] == kind and state["can_cancel"]
    assert "identity_token" not in state
    other = "plan/5" if kind == "suite" else "suite/5"
    other_state = (await api.get(other)).json()
    assert (await api.post(f"{path}/cancel", json={"expected_revision": other_state["revision"]})).status_code == 409
    assert (await api.get(path)).json()["cancel_requested_at"] is None
    result = await api.post(f"{path}/cancel", json={"expected_revision": state["revision"]})
    assert result.status_code == 200
    assert result.json() == {"requested": True, "pending": kind == "plan"}
    after = (await api.get(path)).json()
    assert after["cancel_requested_at"] and not after["can_cancel"]
    assert after["reason"] == ("cancelled" if kind == "plan" else "cancelling")
    assert (await api.get(other)).json()["cancel_requested_at"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("actor_id,role", [(2, UserRole.engineer), (1, UserRole.viewer), (99, UserRole.engineer)])
async def test_only_editors_can_cancel_and_nonmembers_cannot_read(groups, actor_id, role):
    api, actor, _sessions = groups
    revision = (await api.get("suite/5")).json()["revision"]
    actor.id, actor.role = actor_id, role
    response = await api.get("suite/5")
    if actor_id == 99:
        assert response.status_code == 403
    else:
        assert response.status_code == 200 and not response.json()["can_cancel"]
    assert (await api.post("suite/5/cancel", json={"expected_revision": revision})).status_code == 403


@pytest.mark.asyncio
async def test_archived_missing_terminal_and_invalid_run_requests(groups):
    api, _, sessions = groups
    assert (await api.get("suite/6")).status_code == 404
    assert (await api.get("case/5")).status_code == 422
    assert (await api.get("plan/5?limit=1001")).status_code == 422
    assert (await api.post("suite/5/cancel", json={})).status_code == 422
    async with sessions.begin() as db:
        (await db.get(SuiteRun, 5)).status = "passed"
    terminal = (await api.get("suite/5")).json()
    assert not terminal["can_cancel"]
    assert (await api.post("suite/5/cancel", json={"expected_revision": terminal["revision"]})).status_code == 409
    async with sessions.begin() as db:
        (await db.get(Project, 1)).status = "archived"
    archived = (await api.get("plan/5")).json()
    assert not archived["can_cancel"]
    assert (await api.post("plan/5/cancel", json={"expected_revision": archived["revision"]})).status_code == 409
