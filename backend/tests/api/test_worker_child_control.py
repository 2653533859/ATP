"""超时、停止和末行取消均通过独立会话验证最终状态。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from app.api.v1.cases import runs
from app.core.config import settings
from app.models.case import CaseType, RunStatus, TestCase, TestRun
from app.models.dataset import TestDataset
from app.services import execution_routing, execution_run_leases, suite_orchestrator, web_run_control
from app.worker import tasks
from tests.desktop_case_env import desktop_env_fixture as desktop_env_fixture, queued_env_fixture as queued_env_fixture


@pytest.mark.asyncio
@pytest.mark.parametrize("signal_error", [False, True])
async def test_suite_timeout_requests_stop_once_before_next_action(web_dispatch_env, monkeypatch, signal_error):
    env = web_dispatch_env
    signals, actions = [], []
    monkeypatch.setattr(settings, "SUITE_CHILD_TASK_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *_: False)

    def stop(rid):
        signals.append(rid)
        if signal_error:
            raise ConnectionError("unavailable")

    async def create_run(db, suite, case_id):
        child = TestRun(case_id=case_id, triggered_by=env["owner"].id, status=RunStatus.pending)
        db.add(child)
        await db.commit()
        return child

    async def claim(rid):
        async with env["sessions"].begin() as other:
            (await other.get(TestRun, rid)).status = RunStatus.running
        actions.append("first")

    consumers = []
    monkeypatch.setattr(web_run_control, "request_cancel", stop)
    monkeypatch.setattr(suite_orchestrator, "create_case_run", create_run)
    monkeypatch.setattr(
        execution_routing, "enqueue_case_run", lambda _, rid, *args: consumers.append(asyncio.create_task(claim(rid)))
    )
    async with env["sessions"]() as db:
        case = await db.get(TestCase, env["web_case"].id)
        result = await suite_orchestrator.execute_case_run(
            db,
            SimpleNamespace(id=9, identity_token="suite", trace_id="trace"),
            case,
            {},
            route_to_worker=True,
            run_case_task=object(),
            record_outcome_fn=lambda *_: None,
        )
        await asyncio.gather(*consumers)
        assert actions == ["first"]
        assert result["status"] == "error" and "超时" in result["error"]
        assert signals == [result["run_id"]]
        assert ("停止信号未送达" if signal_error else "已请求停止") in result["error"]
        await db.refresh(case)
        child = await db.get(TestRun, result["run_id"])
        assert child.status == RunStatus.error
        assert child.result_summary["stop_signal"] == ("undelivered" if signal_error else "requested")


@pytest.mark.asyncio
async def test_worker_rechecks_live_lease_before_next_request(queued_env, monkeypatch):
    from app.worker.case_dispatch import dispatch_case
    from app.worker.executors import api_executor

    env = queued_env
    monkeypatch.setattr(env["tasks"], "dispatch_case", dispatch_case)
    monkeypatch.setattr(env["tasks"], "execution_run_lease", execution_run_leases.execution_run_lease)
    async with env["sessions"].begin() as db:
        case = await db.get(TestCase, env["web_case"].id)
        case.case_type = CaseType.api
        case.config = {
            "steps": [{"url": "https://example.test/first"}, {"url": "https://example.test/next", "method": "POST"}]
        }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as client:
        response = await client.post(f"/api/v1/cases/{case.id}/run", json={"execution_target": "server"})
        response.raise_for_status()
        rid = response.json()["id"]

    calls = []

    async def send(client, method, url, *args):
        calls.append(method)
        async with env["sessions"].begin() as other:
            stored = await other.get(TestRun, rid)
            stored.status = RunStatus.error
            stored.error_message = "编排器已判定超时"
        return httpx.Response(200, json={"ok": True}), None

    monkeypatch.setattr(api_executor, "_send_request", send)
    monkeypatch.setattr(api_executor, "_safe_publish_run_event", AsyncMock())
    monkeypatch.setattr(api_executor, "maybe_enqueue_run_healing", AsyncMock())
    await env["consume"](rid)
    assert calls == ["GET"]
    async with env["sessions"]() as db:
        stored = await db.get(TestRun, rid)
        assert (stored.status, stored.error_message) == (RunStatus.error, "编排器已判定超时")


@pytest.mark.asyncio
@pytest.mark.parametrize(("total", "at"), [(1, 0), (3, 0), (3, 1), (3, 2)])
async def test_stop_during_any_dataset_row_preserves_status_and_counts(web_dispatch_env, monkeypatch, total, at):
    env = web_dispatch_env
    stopped, events = set(), []
    monkeypatch.setattr(runs, "request_cancel", stopped.add)
    monkeypatch.setattr(tasks, "is_cancel_requested", stopped.__contains__)
    monkeypatch.setattr(tasks, "_safe_invalidate_stats_cache", AsyncMock())

    async def capture(rid, event):
        events.append(event)

    monkeypatch.setattr(tasks, "_safe_publish_run_event", capture)
    async with (
        env["sessions"]() as db,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as client,
    ):
        case = await db.get(TestCase, env["web_case"].id)
        dataset = TestDataset(
            name="rows",
            project_id=env["project"].id,
            creator_id=env["owner"].id,
            rows=[{"id": i} for i in range(total)],
        )
        db.add(dataset)
        await db.flush()
        case.dataset_id = dataset.id
        parent = TestRun(case_id=case.id, triggered_by=env["owner"].id, status=RunStatus.running)
        db.add(parent)
        await db.commit()

        async def dispatch(db, child, case, variables):
            if child.iteration_index == at:
                response = await client.post(f"/api/v1/runs/{parent.id}/stop")
                response.raise_for_status()
                assert {parent.id, child.id} <= stopped
                child.status = RunStatus.cancelled
            else:
                child.status = RunStatus.skipped if child.iteration_index == 0 else RunStatus.passed
            await db.commit()

        await tasks._execute_parameterized(db, parent, case, {}, dispatch_case_fn=dispatch)
        await db.refresh(parent)
        summary = parent.result_summary
        assert parent.status == RunStatus.cancelled and summary["iteration_cancelled"] is True
        assert summary["iteration_cancelled_count"] == 1
        assert summary["iteration_error"] == summary["iteration_failed"] == 0
        assert summary["iteration_skipped"] == min(at, 1)
        assert summary["iteration_passed"] == max(0, at - 1)
        assert summary["iteration_not_started"] == total - at - 1
        assert len((await db.scalars(select(TestRun).where(TestRun.parent_run_id == parent.id))).all()) == at + 1
        assert [e["status"] for e in events if e["type"] == "completed"] == ["cancelled"]


@pytest.mark.asyncio
@pytest.mark.parametrize("finished", [False, True])
async def test_matrix_timeout_never_overwrites_winner_or_notifies_twice(web_dispatch_env, monkeypatch, finished):
    from app.services.worker_child_control import timeout_worker_child

    env = web_dispatch_env
    signals = []
    monkeypatch.setattr(web_run_control, "request_cancel", signals.append)
    async with env["sessions"]() as db:
        child = TestRun(case_id=env["web_case"].id, triggered_by=env["owner"].id, status=RunStatus.pending)
        db.add(child)
        await db.commit()
        if finished:
            async with env["sessions"].begin() as remote:
                (await remote.get(TestRun, child.id)).status = RunStatus.passed
        assert await timeout_worker_child(db, child, "矩阵超时") is not finished
        assert not await timeout_worker_child(db, child, "重复通知")
        assert signals == ([] if finished else [child.id])
        assert child.status == (RunStatus.passed if finished else RunStatus.error)
        assert "重复通知" not in (child.error_message or "")


@pytest.mark.asyncio
async def test_mobile_iteration_deadline_does_not_repeat_an_accepted_stop(monkeypatch):
    from app.services import mobile_case_dispatch as mobile

    job = SimpleNamespace(id=21)
    child = SimpleNamespace(id=12, parent_run_id=4, status=RunStatus.pending)
    db = SimpleNamespace(refresh=AsyncMock(), commit=AsyncMock())
    stop = AsyncMock()
    monkeypatch.setattr(settings, "SUITE_CHILD_TASK_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(mobile, "dispatch_mobile_child", AsyncMock(return_value=job))
    monkeypatch.setattr(mobile, "request_cancel_dispatch_job", stop)
    checks = iter([False, True])
    await mobile.execute_mobile_iteration(db, child, SimpleNamespace(), {}, {}, lambda _: next(checks))
    stop.assert_awaited_once_with(db, job.id)
    assert child.status == RunStatus.cancelled


@pytest.mark.asyncio
async def test_timeout_signal_result_is_not_applied_to_a_replaced_run(monkeypatch):
    from app.services.worker_child_control import timeout_worker_child

    child = SimpleNamespace(
        id=13, identity_token="old", status=RunStatus.running, result_summary={}, error_message=None
    )
    db = SimpleNamespace(refresh=AsyncMock(), commit=AsyncMock())

    def replace_during_signal(rid):
        assert rid == child.id
        child.identity_token = "new"
        child.status = RunStatus.running
        child.result_summary = {"new": True}
        child.error_message = None

    monkeypatch.setattr(web_run_control, "request_cancel", replace_during_signal)
    await timeout_worker_child(db, child, "超时")
    assert child.status == RunStatus.running
    assert child.result_summary == {"new": True} and child.error_message is None
