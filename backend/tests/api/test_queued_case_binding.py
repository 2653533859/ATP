"""排队、领取与回退共用入队时的执行内容，权限和可执行资格以领取时为准。"""

import httpx
import pytest
from sqlalchemy import select

from app.models.case import CaseStatus, RunStatus, TestCase, TestRun
from app.models.dataset import TestDataset
from app.models.desktop_client import ClientDispatchJob
from app.models.execution_dispatch import ExecutionDispatch
from app.models.project import Project
from app.models.user import User
from app.models.user_project import UserProject, ProjectRole
from app.models.web_assets import WebElementAsset
from tests.desktop_case_env import desktop_env_fixture as desktop_env_fixture, queued_env_fixture as queued_env_fixture

CLIENT = "queue-client"
REDACT = "private-case-marker"


def _client(env):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test")


async def _queue(c, env, target):
    if target != "server":
        r = await c.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": CLIENT,
                "machine_name": "TEST",
                "platform": "windows",
                "capabilities": ["web_playwright"],
                "devices": [],
            },
        )
        r.raise_for_status()
    response = await c.post(
        f"/api/v1/cases/{env['web_case'].id}/run", json={"execution_target": target, "client_id": CLIENT}
    )
    assert response.status_code == 202, response.text
    assert REDACT not in response.text and "execution_snapshot" not in response.text
    return response.json()["id"]


async def _claim(c):
    return await c.post("/api/v1/client-dispatch/claim", json={"client_id": CLIENT})


async def _fallback(c, job):
    return await c.post(
        f"/api/v1/client-dispatch/{job['id']}/fallback-server",
        json={
            "client_id": CLIENT,
            "lease_token": job["lease_token"],
            "reason": "browser unavailable",
        },
    )


def _recorder(monkeypatch, tasks):
    seen = []

    async def capture(db, run, case, extra_vars):
        seen.append(case.config)
        run.status = RunStatus.passed
        await db.commit()
        return True

    monkeypatch.setattr(tasks, "dispatch_case", capture)
    return seen


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["server", "fallback", "script"])
async def test_consumer_uses_frozen_config_without_overwriting_edits(queued_env, monkeypatch, path):
    env = queued_env
    seen = _recorder(monkeypatch, env["tasks"])
    original = (
        {**env["web_case"].config, "note": REDACT}
        if path != "script"
        else {"script_path": "scripts/1/old.py", "requirements_path": "scripts/1/old.txt", "note": REDACT}
    )
    replacement = {"steps": [{"action": "goto", "params": {"url": "https://changed.example.test"}}]}
    async with env["sessions"].begin() as db:
        (await db.get(TestCase, env["web_case"].id)).config = original
    async with _client(env) as c:
        rid = await _queue(c, env, "client" if path == "fallback" else "server")
        async with env["sessions"].begin() as db:
            (await db.get(TestCase, env["web_case"].id)).config = replacement
        if path == "fallback":
            accepted = (await _claim(c)).json()
            assert accepted["payload"]["config"]["note"] == REDACT
            assert (await _fallback(c, accepted)).status_code == 200
    await env["consume"](rid)
    assert seen == [original]
    async with env["sessions"]() as db:
        assert (await db.get(TestCase, env["web_case"].id)).config == replacement
        sealed = await db.scalar(select(TestRun.execution_snapshot).where(TestRun.id == rid))
        assert sealed and REDACT not in sealed


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["server", "client", "fallback"])
@pytest.mark.parametrize("change", ["disabled", "review", "user", "archived", "access", "asset"])
async def test_changed_prerequisites_finish_without_executing(queued_env, monkeypatch, path, change):
    env = queued_env
    seen = _recorder(monkeypatch, env["tasks"])
    cid = env["web_case"].id
    if change == "asset":
        async with env["sessions"].begin() as db:
            asset = WebElementAsset(
                project_id=env["project"].id, name="Button", locator={"strategy": "css", "value": "#one"}
            )
            db.add(asset)
            await db.flush()
            (await db.get(TestCase, cid)).config = {
                "steps": [{"action": "click", "params": {"element_asset_id": asset.id}}]
            }
    async with _client(env) as c:
        rid = await _queue(c, env, "server" if path == "server" else "client")
        job = (await _claim(c)).json() if path == "fallback" else None
        async with env["sessions"].begin() as db:
            if change == "review":
                (await db.get(TestCase, cid)).review_status = "rejected"
            elif change == "disabled":
                (await db.get(TestCase, cid)).status = CaseStatus.deprecated
            elif change == "user":
                (await db.get(User, env["owner"].id)).is_active = False
            elif change == "archived":
                (await db.get(Project, env["project"].id)).status = "archived"
            elif change == "access":
                (await db.scalar(select(UserProject))).role = ProjectRole.viewer
            else:
                stored = await db.get(WebElementAsset, asset.id)
                stored.locator = {"strategy": "css", "value": "#different"}
                stored.version += 1
        if path == "client":
            response = await _claim(c)
            assert response.status_code == 204 or response.json() is None
        elif path == "fallback":
            assert (await _fallback(c, job)).status_code == 409
        else:
            await env["consume"](rid)
    assert not seen
    async with env["sessions"]() as db:
        run = await db.get(TestRun, rid)
        assert run.status == RunStatus.error and run.error_message
        if path != "server":
            stored_job = await db.scalar(select(ClientDispatchJob).where(ClientDispatchJob.target_run_id == rid))
            assert stored_job.status == "failed"
            assert await db.scalar(select(ExecutionDispatch.id)) is None


@pytest.mark.asyncio
async def test_modified_unversioned_data_cannot_be_substituted(queued_env, monkeypatch):
    env = queued_env
    seen = _recorder(monkeypatch, env["tasks"])
    async with env["sessions"].begin() as db:
        dataset = TestDataset(
            name="bound", rows=[{"key": "first"}], project_id=env["project"].id, creator_id=env["owner"].id
        )
        db.add(dataset)
        await db.flush()
        (await db.get(TestCase, env["web_case"].id)).dataset_id = dataset.id
    async with _client(env) as c:
        rid = await _queue(c, env, "server")
    async with env["sessions"].begin() as db:
        (await db.get(TestDataset, dataset.id)).rows = [{"key": "NEW"}]
    await env["consume"](rid)
    assert not seen
    async with env["sessions"]() as db:
        run = await db.get(TestRun, rid)
        assert run.status == RunStatus.error and "数据集" in run.error_message


@pytest.mark.asyncio
async def test_a_deferred_snapshot_cannot_be_replaced_on_redelivery(queued_env):
    from app.services.case_execution_binding import bind_case_execution, execution_case

    env = queued_env
    async with _client(env) as c:
        rid = await _queue(c, env, "server")
    async with env["sessions"].begin() as db:
        run = await db.get(TestRun, rid)
        case = await db.get(TestCase, run.case_id)
        case.config = {"steps": [{"action": "goto", "params": {"url": "https://changed.example.test"}}]}
        assert "execution_snapshot" not in run.__dict__
        await bind_case_execution(db, run, case, env["project"].id)
    async with env["sessions"]() as db:
        bound = await execution_case(db, await db.get(TestRun, rid))
        assert bound.config == env["web_case"].config


@pytest.mark.asyncio
async def test_inline_suite_matrix_child_can_recover_the_original_plan(web_dispatch_env):
    from types import SimpleNamespace

    from app.models.case import CaseType
    from app.services.case_execution_binding import execution_case
    from app.services.suite_orchestrator import execute_case_run

    env = web_dispatch_env
    suite = SimpleNamespace(
        id=10, triggered_by=env["owner"].id, environment="default", identity_token="suite-inline", trace_id="suite-10"
    )
    original = {"steps": [{"action": "wait", "params": {"ms": 14}}], "device_matrix": [{"device_id": 123}]}

    async def dispatch(db, parent, case, extra_vars):
        child = TestRun(
            case_id=case.id, parent_run_id=parent.id, triggered_by=parent.triggered_by, status=RunStatus.pending
        )
        db.add(child)
        await db.commit()
        async with env["sessions"].begin() as other:
            (await other.get(TestCase, case.id)).config = {"steps": [{"action": "back"}]}
        async with env["sessions"]() as other:
            bound = await execution_case(other, await other.get(TestRun, child.id))
            assert bound.config == original
        parent.status = RunStatus.passed
        await db.commit()

    async with env["sessions"]() as db:
        case = await db.get(TestCase, env["web_case"].id)
        case.case_type = CaseType.android
        case.config = original
        await db.commit()
        result = await execute_case_run(
            db, suite, case, {}, dispatch_case_fn=dispatch, record_outcome_fn=lambda *_: None
        )
        assert result["status"] == "passed", result


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["android", "web"])
async def test_new_session_matrix_checks_revocation_before_device_or_browser(queued_env, monkeypatch, platform):
    from unittest.mock import AsyncMock

    from app.models.case import CaseType
    from app.services.case_execution_binding import bind_case_execution
    from app.worker.executors import android_lowcode_executor as android, web_lowcode_executor as web

    env = queued_env
    config = {"steps": [{"action": "wait", "params": {"ms": 1}}]}
    async with env["sessions"].begin() as db:
        case = await db.get(TestCase, env["web_case"].id)
        case.case_type = CaseType(platform)
        case.config = config
        parent = TestRun(case_id=case.id, triggered_by=env["owner"].id, status=RunStatus.running)
        await bind_case_execution(db, parent, case, env["project"].id)
        db.add(parent)
        await db.flush()
        child = TestRun(
            case_id=case.id, triggered_by=parent.triggered_by, parent_run_id=parent.id, status=RunStatus.pending
        )
        db.add(child)
    async with env["sessions"].begin() as db:
        (await db.get(TestCase, case.id)).review_status = "pending"

    blocked = AsyncMock(side_effect=AssertionError("revoked before device or browser access"))
    opts = dict(
        child_id=child.id,
        case_id=case.id,
        module_id=case.module_id,
        base_config=config,
        extra_vars={},
        index=0,
        variant={"device_id": 1, "serial": "test", "browser": "chromium"},
    )
    if platform == "web":
        monkeypatch.setattr(web, "run_web_lowcode", blocked)
        result = await web._run_web_matrix_variant(**opts)
    else:
        monkeypatch.setattr(android, "acquire_device_lease", blocked)
        result = await android._run_android_device_matrix_variant(**opts, owner_id=env["owner"].id)
    blocked.assert_not_awaited()
    assert result["status"] == "error"
    async with env["sessions"]() as db:
        after = await db.get(TestRun, child.id)
        assert after.status == RunStatus.error and after.error_message
