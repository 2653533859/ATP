"""Unit tests for ATP Model Context Protocol (MCP) Server (P1.1).

Tests:
1. JSON-RPC 2.0 initialize negotiation and protocol version
2. tools/list schema validation
3. tools/call dispatching for test case listing, details, and defect creation
4. Error handling for unknown tools and methods
5. FastAPI /api/v1/mcp endpoints
"""

from __future__ import annotations

import asyncio
import json
import types
from typing import Any

import pytest

from app.mcp import TOOLS_MANIFEST
from app.mcp.server import METHOD_NOT_FOUND, MCPServer
from app.models.bootstrap import load_all_models
from app.models.case import CaseStatus, CaseType, RunStatus, TestCase, TestRun
from app.models.project import Module
from app.models.user import User, UserRole

load_all_models()


class _FakeDB:
    def __init__(self, entities: dict[type, dict[int, Any]] | None = None):
        self.entities = entities or {}
        self.added = []
        self.commits = 0
        self._next_id = 9000

    async def get(self, model: type, pk: int) -> Any | None:
        return self.entities.get(model, {}).get(pk)

    async def execute(self, statement):
        # Lightweight statement evaluation for mock
        class _Result:
            def __init__(self, items):
                self._items = items

            def scalars(self):
                return self

            def all(self):
                return self._items

            def scalar_one_or_none(self):
                return self._items[0] if self._items else None

            def scalar(self):
                return len(self._items)

        # Default fallback
        return _Result([])

    def add(self, item):
        if not getattr(item, "id", None):
            item.id = self._next_id
            self._next_id += 1
        self.added.append(item)

    async def commit(self):
        self.commits += 1

    async def refresh(self, _item):
        pass


def _admin_user() -> User:
    return User(
        id=1,
        username="admin",
        email="admin@atp.local",
        role=UserRole.admin,
        hashed_password="***",
        is_active=True,
    )


def test_mcp_server_initialize():
    server = MCPServer()
    db = _FakeDB()
    user = _admin_user()

    req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "test-client", "version": "1.0"},
        },
    }

    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    assert resp["jsonrpc"] == "2.0"
    assert resp["id"] == 1
    result = resp["result"]
    assert result["protocolVersion"] == "2024-11-05"
    assert result["serverInfo"]["name"] == "atp-mcp-server"
    assert "tools" in result["capabilities"]


def test_mcp_server_ping():
    server = MCPServer()
    db = _FakeDB()
    user = _admin_user()

    req = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    assert resp["id"] == 2
    assert resp["result"] == {}


def test_mcp_server_tools_list():
    server = MCPServer()
    db = _FakeDB()
    user = _admin_user()

    req = {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}
    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    tools = resp["result"]["tools"]
    tool_names = [t["name"] for t in tools]

    expected = [
        "atp_list_cases",
        "atp_get_case_detail",
        "atp_run_case",
        "atp_get_run_status",
        "atp_diagnose_failure",
        "atp_create_defect",
        "atp_get_project_summary",
    ]
    for exp in expected:
        assert exp in tool_names
    assert len(tools) == len(TOOLS_MANIFEST)


def test_mcp_server_unknown_method():
    server = MCPServer()
    db = _FakeDB()
    user = _admin_user()

    req = {"jsonrpc": "2.0", "id": 4, "method": "non_existent_method"}
    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    assert "error" in resp
    assert resp["error"]["code"] == METHOD_NOT_FOUND


def test_mcp_server_tools_call_unknown_tool():
    server = MCPServer()
    db = _FakeDB()
    user = _admin_user()

    req = {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {
            "name": "unknown_tool_xyz",
            "arguments": {},
        },
    }
    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    result = resp["result"]
    assert result["isError"] is True
    assert "未知工具" in result["content"][0]["text"]


def test_mcp_server_tools_call_get_case_detail(monkeypatch):
    server = MCPServer()
    user = _admin_user()

    mock_case = TestCase(
        id=42,
        name="测试用例42",
        case_type=CaseType.api,
        module_id=1,
        priority="P1",
        status=RunStatus.pending,
        config={"method": "GET", "url": "/api/test"},
    )
    mock_module = Module(id=1, project_id=7, name="基础模块")

    db = _FakeDB({TestCase: {42: mock_case}, Module: {1: mock_module}})

    req = {
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {
            "name": "atp_get_case_detail",
            "arguments": {"case_id": 42},
        },
    }

    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    result = resp["result"]
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["id"] == 42
    assert payload["name"] == "测试用例42"
    assert payload["config"]["method"] == "GET"


def test_mcp_server_tools_call_create_defect(monkeypatch):
    server = MCPServer()
    user = _admin_user()
    db = _FakeDB()

    req = {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {
            "name": "atp_create_defect",
            "arguments": {
                "project_id": 7,
                "title": "登录失败缺陷",
                "description": "用户名密码正确时返回500",
                "severity": "critical",
            },
        },
    }

    resp = asyncio.run(server.handle_request(db, user, req))
    assert resp is not None
    result = resp["result"]
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["title"] == "登录失败缺陷"
    assert payload["project_id"] == 7
    assert payload["status"] == "open"
    assert len(db.added) == 1
    assert db.commits == 1


def test_mcp_api_router_status():
    from app.api.v1.mcp import get_mcp_status, list_mcp_tools

    status_data = get_mcp_status()
    assert status_data["server"] == "atp-mcp-server"
    assert status_data["version"] == "2.5.0"
    assert status_data["tools_count"] == len(TOOLS_MANIFEST)

    tools_data = list_mcp_tools(_=_admin_user())
    assert len(tools_data["tools"]) == len(TOOLS_MANIFEST)


def test_mcp_run_case_rejects_unready_case_and_stages_with_env(monkeypatch):
    from fastapi import HTTPException
    from app.mcp import tools as mcp_tools

    user = _admin_user()
    module = Module(id=1, project_id=7, name="基础模块")

    unready_case = TestCase(
        id=51,
        name="草稿用例",
        case_type=CaseType.api,
        module_id=1,
        priority="P1",
        status=CaseStatus.draft,
        review_status="draft",
        automation_status="manual",
        config={},
    )
    db_unready = _FakeDB({TestCase: {51: unready_case}, Module: {1: module}})
    with pytest.raises(ValueError, match="未就绪"):
        asyncio.run(mcp_tools.handle_run_case(db_unready, user, {"case_id": 51}))

    ready_case = TestCase(
        id=52,
        name="就绪用例",
        case_type=CaseType.api,
        module_id=1,
        priority="P1",
        status=CaseStatus.active,
        review_status="approved",
        automation_status="auto",
        config={},
    )
    db_ready = _FakeDB({TestCase: {52: ready_case}, Module: {1: module}})
    captured: dict[str, Any] = {"staged": [], "woken": 0}

    async def fake_request_ctx(_db, project_id, env_id, extra_vars, *, auto_login=False):
        captured["ctx"] = (project_id, env_id, extra_vars, auto_login)
        return types.SimpleNamespace(variables={"BASE_URL": "https://staging.local"}, environment="staging")

    async def fake_stage_execution(_db, **kwargs):
        run = kwargs["run"]
        run.id = 888
        captured["staged"].append(kwargs)

    monkeypatch.setattr(mcp_tools, "request_execution_context", fake_request_ctx)
    monkeypatch.setattr(mcp_tools, "stage_execution", fake_stage_execution)
    monkeypatch.setattr(mcp_tools, "wake_dispatcher", lambda: captured.__setitem__("woken", captured["woken"] + 1))

    res = asyncio.run(mcp_tools.handle_run_case(db_ready, user, {"case_id": 52, "env_id": 5}))
    assert res["run_id"] == 888
    assert captured["ctx"] == (7, 5, {}, True)
    assert len(captured["staged"]) == 1
    assert captured["staged"][0]["run"].environment == "staging"
    assert captured["staged"][0]["extra_vars"]["BASE_URL"] == "https://staging.local"
    assert captured["woken"] == 1

    # diagnose_failure requires ProjectRole.editor; create_defect rejects cross-project run_id
    run_obj = TestRun(id=601, case_id=52, triggered_by=1, status=RunStatus.failed)

    class _DiagDB(_FakeDB):
        async def execute(self, statement):
            res = await super().execute(statement)
            if self.entities.get(TestRun):
                items = list(self.entities[TestRun].values())
                res._items = items
            return res

    db_cross = _DiagDB({TestRun: {601: run_obj}, TestCase: {52: ready_case}, Module: {1: module}})

    async def fake_deny_viewer(_db, _user, _pid, min_role):
        from app.models.user_project import ProjectRole

        if min_role == ProjectRole.editor:
            raise HTTPException(status_code=403, detail="editor required")

    monkeypatch.setattr(mcp_tools, "assert_project_access", fake_deny_viewer)
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(mcp_tools.handle_diagnose_failure(db_cross, user, {"run_id": 601}))
    assert exc_info.value.status_code == 403

    monkeypatch.setattr(mcp_tools, "assert_project_access", lambda *_a, **_kw: asyncio.sleep(0))
    with pytest.raises(ValueError, match="执行记录不属于目标项目"):
        asyncio.run(mcp_tools.handle_create_defect(db_cross, user, {"project_id": 999, "title": "Bug", "run_id": 601}))
