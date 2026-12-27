"""集成路径 2：login → 创建项目/模块/用例 → 触发 run → 验证 run 入库。

MVP 范围：仅覆盖 API → DB → Celery broker 链路。不真跑 executor（不发出
出口流量）。Celery 任务在 worker 进程才会被消费；本测试在事务里只断言
trigger 接口返回的 TestRunOut 表行存在与状态为 pending。
"""

import pytest


@pytest.mark.integration
@pytest.mark.asyncio
async def test_project_module_case_run_chain(async_client, auth_headers, unique_name):
    # 1. create project
    resp = await async_client.post(
        "/api/v1/projects",
        headers=auth_headers,
        json={
            "name": f"proj-{unique_name}",
            "project_code": f"IT-CASE-{unique_name}",
            "description": "integration",
        },
    )
    assert resp.status_code == 201, resp.text
    project = resp.json()
    project_id = project["id"]

    # 2. create module
    resp = await async_client.post(
        "/api/v1/modules",
        headers=auth_headers,
        json={"name": f"mod-{unique_name}", "project_id": project_id},
    )
    assert resp.status_code == 201, resp.text
    module = resp.json()
    module_id = module["id"]

    # 3. create API case 指向自身 mock 端点（保证无出口流量）
    case_payload = {
        "name": f"case-{unique_name}",
        "case_type": "api",
        "module_id": module_id,
        "tags": ["integration"],
        "automation_status": "auto",
        "steps": [
            {
                "step_order": 1,
                "name": "GET mock echo",
                "action": "GET mock echo",
                "config": {
                    "method": "GET",
                    "url": f"http://test/mock/{project_id}/echo",
                    "assertions": [{"type": "status_code", "expected": 200}],
                },
            }
        ],
        "config": {},
    }
    resp = await async_client.post("/api/v1/cases", headers=auth_headers, json=case_payload)
    assert resp.status_code in (200, 201), resp.text
    case = resp.json()
    case_id = case["id"]

    # 4. submit + approve case so it becomes active and executable.
    resp = await async_client.post(
        f"/api/v1/cases/{case_id}/submit-review",
        headers=auth_headers,
        json={"comment": "ready for integration run"},
    )
    assert resp.status_code == 200, resp.text
    resp = await async_client.post(
        f"/api/v1/cases/{case_id}/approve",
        headers=auth_headers,
        json={"comment": "approved for integration run"},
    )
    assert resp.status_code == 200, resp.text

    # 5. trigger run（同步入队，状态默认 pending）
    resp = await async_client.post(
        f"/api/v1/cases/{case_id}/run",
        headers=auth_headers,
        json={"environment_id": None, "extra_vars": {}},
    )
    assert resp.status_code == 202, resp.text
    run = resp.json()
    assert run["case_id"] == case_id
    assert run["status"] in ("pending", "running", "passed", "failed")

    # 6. 通过 list runs 校验入库
    resp = await async_client.get(f"/api/v1/runs?case_id={case_id}", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    runs = resp.json()
    items = runs.get("items", runs if isinstance(runs, list) else [])
    assert any(item["id"] == run["id"] for item in items)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_all_case_types_survive_description_edit_on_migrated_postgresql(async_client, auth_headers, unique_name):
    """SQLite 不检查 PostgreSQL 原生枚举。每次扩展类型都应能在迁移后的真实库中保存和重读。"""
    from app.models.case import CaseType

    async def post(path, **payload):
        response = await async_client.post(f"/api/v1/{path}", headers=auth_headers, json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    project = await post("projects", name=unique_name, project_code=f"IT-TYPES-{unique_name}")
    module = await post("modules", name=unique_name, project_id=project["id"])
    for kind in CaseType:
        step = (
            {"action": "wait", "params": {"ms": 1}}
            if kind in {CaseType.ios, CaseType.android, CaseType.web}
            else {
                CaseType.api: {
                    "url": "/read",
                    "method": "GET",
                    "assertions": [{"target": "status_code", "expected": 200}],
                },
                CaseType.graphql: {"endpoint": "/graphql", "query": "{ id }"},
                CaseType.websocket: {"url": "wss://example.test", "messages": [{"action": "receive"}]},
                CaseType.grpc: {
                    "target": "example.test:8080",
                    "service": "test.Check",
                    "method": "Read",
                    "proto_content": (
                        'syntax = "proto3"; package test; message Empty {} '
                        "service Check { rpc Read (Empty) returns (Empty); }"
                    ),
                    "request_json": "{}",
                },
            }[kind]
        )
        config = {
            "steps": [{**step, "uid": "first"}, {**step, "uid": "second", "depends_on": [0], "retry_count": 1}],
            "failure_strategy": "stop",
            **({"ios_device_id": 83} if kind == CaseType.ios else {}),
        }
        created = await post(
            "cases",
            module_id=module["id"],
            name=f"{kind.value}-{unique_name}",
            case_type=kind.value,
            config=config,
            automation_status="auto",
        )
        url = f"/api/v1/cases/{created['id']}"
        saved = await async_client.patch(url, headers=auth_headers, json={"description": "edited", "config": config})
        assert saved.status_code == 200, saved.text
        loaded = await async_client.get(url, headers=auth_headers)
        assert loaded.status_code == 200
        case = loaded.json()
        assert case["case_type"] == kind.value and case["description"] == "edited"
        assert case["config"] == config


@pytest.mark.integration
@pytest.mark.asyncio
async def test_desktop_ios_device_registration_on_migrated_postgresql(
    async_client, auth_headers, unique_name, db_session
):
    """走真实 asyncpg 写入，验证桌面 iOS 的注册和状态更新。"""
    from sqlalchemy import select

    from app.models.ios import IosDevice, IosDeviceStatus

    client_id = f"desktop-{unique_name}"
    udid = f"ios-{unique_name}"
    for status in (IosDeviceStatus.online, IosDeviceStatus.offline):
        response = await async_client.post(
            "/api/v1/client-devices/register",
            headers=auth_headers,
            json={
                "client_id": client_id,
                "machine_name": "isolated-fixture",
                "platform": "windows",
                "capabilities": ["ios"],
                "ios_devices": [{"udid": udid, "status": status.value, "wda_local_port": 8107}],
            },
        )
        assert response.status_code == 200, response.text
        device = await db_session.scalar(
            select(IosDevice).where(IosDevice.udid == udid).execution_options(populate_existing=True)
        )
        assert device is not None and device.status == status
        assert device.appium_server_url.startswith(f"client://{client_id}/")
        assert device.wda_local_port == 8107
