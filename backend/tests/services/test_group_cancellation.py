"""用两个会话复现编排过程中收到取消请求，核对真实任务列表和待办计数。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import workbench
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseStatus, CaseType, RunStatus, StepResult, TestCase as Case, TestRun as Run
from app.models.group_run_child import GroupRunChild
from app.models.plan import PlanRun, PlanRunStatus
from app.models.project import Module, Project
from app.models.suite import SuiteRun, SuiteRunStatus, TestSuite as Suite
from app.models.user import User, UserRole
from app.services import case_execution_binding, execution_routing, suite_orchestrator, web_run_control
from app.services.api_hooks import ApiHookError
from app.services.group_execution import request_cancel
from app.services.plan_orchestrator import execute_plan_suites
from app.services.suite_orchestrator import execute_suite_cases


@pytest_asyncio.fixture
async def group_sessions(tmp_path):
    load_all_models()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'groups.db'}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[
                    m.__table__
                    for m in (User, Project, Module, Suite, SuiteRun, Case, Run, StepResult, PlanRun, GroupRunChild)
                ],
            )
        async with sessions.begin() as db:
            db.add(User(id=1, username="runner", email="runner@example.invalid", hashed_password="unused"))
            db.add(Project(id=124, name="验收", owner_id=1))
            db.add(Module(id=1, name="接口", project_id=124))
            db.add(
                Suite(
                    id=1,
                    project_id=124,
                    creator_id=1,
                    name="停止套件",
                    case_ids=[{"case_id": idx} for idx in range(1, 5)],
                )
            )
            db.add(SuiteRun(id=44, suite_id=1, triggered_by=1, status=SuiteRunStatus.running))
            db.add(SuiteRun(id=45, suite_id=1, triggered_by=1, status=SuiteRunStatus.error, error_message="执行异常"))
            db.add(PlanRun(id=28, plan_id=1, triggered_by=1, status=PlanRunStatus.running))
            for idx in range(1, 5):
                db.add(
                    Case(
                        id=idx,
                        case_code=str(idx),
                        module_id=1,
                        creator_id=1,
                        case_type=CaseType.api,
                        status=CaseStatus.active,
                        review_status="approved",
                        automation_status="auto",
                        name=str(idx),
                        summary="",
                    )
                )
        yield sessions
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("last_status", ["passed", "cancelled", "failed", "error"])
async def test_explicit_stop_is_not_a_failed_todo_but_real_failures_remain(group_sessions, last_status):
    started = []

    async def execute(_db, _run, case, *_args, **_kwargs):
        started.append(case.id)
        if len(started) == 2:
            async with group_sessions.begin() as control:
                assert not await request_cancel(control, "suite", await control.get(SuiteRun, 44))
        status = "passed" if len(started) == 1 else last_status
        return {
            "case_id": case.id,
            "status": status,
            "suite_cancel_requested": status == "cancelled",
            "error": "真实失败" if status in ("failed", "error") else None,
        }

    async with group_sessions.begin() as db:
        run = await db.get(SuiteRun, 44)
        await execute_suite_cases(
            db,
            run,
            await db.get(Suite, 1),
            {},
            execute_case_fn=execute,
            mark_flaky_fn=AsyncMock(),
            is_cancelled_fn=lambda *_: len(started) == 2,
        )
    async with group_sessions() as db:
        run = await db.get(SuiteRun, 44)
        assert started == [1, 2] and run.cancel_requested_at
        assert [item["status"] for item in run.case_run_ids] == ["passed", last_status, "skipped", "skipped"]
        assert run.case_run_ids[-1]["error"] == "用户请求取消"
        cancelled = last_status in {"passed", "cancelled"}
        assert run.status.value == ("cancelled" if cancelled else "failed")
        if cancelled:
            assert run.result_summary["error"] == 0 and run.result_summary["failed"] == 0
        else:
            assert "真实失败" in run.error_message
        user = SimpleNamespace(role=UserRole.admin, id=1)
        expected = [45] if cancelled else [45, 44]
        args = (db, user, 124, workbench._FAILED_STATUSES, "suite")
        tasks, _ = await workbench._collect_tasks(*args, 10)
        assert sorted(task.run_id for task in tasks) == sorted(expected)
        assert await workbench._count_tasks(*args) == len(expected)
        stopped, _ = await workbench._collect_tasks(db, user, 124, "cancelled", "suite", 10)
        assert [task.run_id for task in stopped if task.can_retry] == ([44] if cancelled else [])


@pytest.mark.asyncio
async def test_stopping_a_dedicated_worker_child_keeps_other_case_failures_visible(group_sessions, monkeypatch):
    monkeypatch.setattr(case_execution_binding, "bind_case_execution", AsyncMock())
    monkeypatch.setattr(execution_routing, "enqueue_case_run", lambda *_: None)
    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *_: True)
    notified = []
    monkeypatch.setattr(web_run_control, "request_cancel", notified.append)
    async with group_sessions.begin() as control:
        await request_cancel(control, "suite", await control.get(SuiteRun, 44))
    async with group_sessions() as db:
        child = await suite_orchestrator.execute_case_run(
            db, await db.get(SuiteRun, 44), await db.get(Case, 1), {}, route_to_worker=True, run_case_task=object()
        )
        assert notified == [child["run_id"]]
        assert child["status"] == "cancelled" and child["suite_cancel_requested"]
        independent = Run(case_id=2, triggered_by=1, status=RunStatus.cancelled)
        failed = Run(case_id=3, triggered_by=1, status=RunStatus.failed, suite_cancel_requested=True)
        db.add_all([independent, failed])
        await db.commit()
    async with group_sessions() as db:
        user = SimpleNamespace(role=UserRole.admin, id=1)
        args = (db, user, 124, workbench._FAILED_STATUSES, "case")
        tasks, _ = await workbench._collect_tasks(*args, 10)
        assert {task.run_id for task in tasks} == {independent.id, failed.id}
        assert await workbench._count_tasks(*args) == 2
        cancelled, _ = await workbench._collect_tasks(db, user, 124, "cancelled", "case", 10)
        assert len(cancelled) == 2 and all(task.can_retry for task in cancelled)
        assert [task.run_id for task in cancelled if task.metadata.get("suite_cancel_requested")] == notified


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["worker", "desktop"])
@pytest.mark.parametrize("race", ["suite_replaced", "child_replaced", "finished", "unconfirmed", "deleted"])
async def test_unverified_stop_never_signals_or_overwrites_a_child(group_sessions, monkeypatch, target, race):
    from app.services import desktop_client_service

    async with group_sessions.begin() as setup:
        (await setup.get(Case, 1)).case_type = CaseType.android
        setup.add(Run(id=33, case_id=1, triggered_by=1, status=RunStatus.running))

    notified = []
    cancel_job = AsyncMock()
    queue = "client:device" if target == "desktop" else "android.worker"
    monkeypatch.setattr(case_execution_binding, "bind_case_execution", AsyncMock())
    monkeypatch.setattr(execution_routing, "resolve_android_case_dispatch_target", AsyncMock(return_value=(queue, {})))
    monkeypatch.setattr(execution_routing, "enqueue_case_run", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        desktop_client_service, "enqueue_client_case_dispatch", AsyncMock(return_value=SimpleNamespace(id=7))
    )
    monkeypatch.setattr(desktop_client_service, "request_cancel_dispatch_job", cancel_job)
    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *_: True)
    monkeypatch.setattr(web_run_control, "request_cancel", notified.append)
    async with group_sessions() as db:
        suite = await db.get(SuiteRun, 44)
        old_child = await db.get(Run, 33)
        monkeypatch.setattr(suite_orchestrator, "create_case_run", AsyncMock(return_value=old_child))
        async with group_sessions.begin() as control:
            current = await control.get(SuiteRun, 44)
            child = await control.get(Run, 33)
            if race != "unconfirmed":
                await request_cancel(control, "suite", current)
            if race == "suite_replaced":
                current.identity_token = "replacement-suite"
            elif race == "child_replaced":
                child.identity_token = "replacement-case"
            elif race == "finished":
                child.status = RunStatus.failed
                child.error_message = "断言失败"
            elif race == "deleted":
                await control.delete(child)
        call = suite_orchestrator.execute_case_run(
            db, suite, await db.get(Case, 1), {}, route_to_worker=True, run_case_task=object()
        )
        result = await asyncio.wait_for(call, timeout=2)
        assert not notified
        cancel_job.assert_not_awaited()
        if race == "finished":
            assert result["status"] == "failed" and result["error"] == "断言失败"
        else:
            assert result["status"] == "error" and result["run_id"] is None
    async with group_sessions() as verify:
        saved = await verify.get(Run, 33)
        if race == "deleted":
            assert saved is None
        else:
            assert not saved.suite_cancel_requested
            assert saved.status == (RunStatus.failed if race == "finished" else RunStatus.running)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome", ["cancelled", "failed", "replaced", "replaced_notify_error", "finished_notify_error"]
)
async def test_desktop_stop_tracks_only_the_dispatched_case(group_sessions, monkeypatch, outcome):
    from app.services import desktop_client_service

    async with group_sessions.begin() as setup:
        await request_cancel(setup, "suite", await setup.get(SuiteRun, 44))
        (await setup.get(Case, 1)).case_type = CaseType.android

    async def on_cancel(_db, job_id):
        assert job_id == 7
        async with group_sessions.begin() as device:
            child = await device.get(Run, 1)
            assert child.suite_cancel_requested
            if outcome.startswith("replaced"):
                child.identity_token = "new-case"
                child.suite_cancel_requested = False
                child.status = RunStatus.running
            elif outcome == "cancelled":
                child.status = RunStatus.cancelled
            else:
                child.status = RunStatus.failed
                child.error_message = "设备断言失败"
        if outcome.endswith("notify_error"):
            raise RuntimeError("通知未送达")

    cancel_job = AsyncMock(side_effect=on_cancel)
    monkeypatch.setattr(case_execution_binding, "bind_case_execution", AsyncMock())
    monkeypatch.setattr(
        execution_routing, "resolve_android_case_dispatch_target", AsyncMock(return_value=("client:device", {}))
    )
    monkeypatch.setattr(
        desktop_client_service, "enqueue_client_case_dispatch", AsyncMock(return_value=SimpleNamespace(id=7))
    )
    monkeypatch.setattr(desktop_client_service, "request_cancel_dispatch_job", cancel_job)
    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *_: True)
    async with group_sessions() as db:
        call = suite_orchestrator.execute_case_run(db, await db.get(SuiteRun, 44), await db.get(Case, 1), {})
        result = await asyncio.wait_for(call, timeout=3)
        cancel_job.assert_awaited_once_with(db, 7)
        if outcome.startswith("replaced"):
            assert result["run_id"] is None and result["status"] == "error"
        elif outcome == "cancelled":
            assert result["suite_cancel_requested"] and result["status"] == "cancelled"
        else:
            assert result["status"] == "failed" and result["error"] == "设备断言失败"
    async with group_sessions() as verify:
        saved = await verify.get(Run, 1)
        assert saved.status.value == ("running" if outcome.startswith("replaced") else result["status"])


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", [RunStatus.cancelled, RunStatus.failed])
async def test_running_web_worker_can_commit_its_own_outcome_after_stop(group_sessions, monkeypatch, outcome):
    async with group_sessions.begin() as control:
        await request_cancel(control, "suite", await control.get(SuiteRun, 44))
        (await control.get(Case, 1)).case_type = CaseType.web
        control.add(Run(id=33, case_id=1, triggered_by=1, status=RunStatus.running))

    notified = asyncio.Event()
    loop = asyncio.get_running_loop()
    requests = []

    def notify(run_id):
        requests.append(run_id)
        loop.call_soon_threadsafe(notified.set)

    async def finish_on_worker():
        await notified.wait()
        await asyncio.sleep(0.05)
        async with group_sessions.begin() as worker:
            child = await worker.get(Run, 33)
            assert child.suite_cancel_requested and child.status == RunStatus.running
            child.status = outcome
            child.duration_ms = 490
            child.error_message = "已停止" if outcome == RunStatus.cancelled else "断言失败"

    monkeypatch.setattr(case_execution_binding, "bind_case_execution", AsyncMock())
    monkeypatch.setattr(execution_routing, "enqueue_case_run", lambda *_: None)
    monkeypatch.setattr(suite_orchestrator, "is_group_cancelled", lambda *_: True)
    monkeypatch.setattr(web_run_control, "request_cancel", notify)
    async with group_sessions() as db:
        monkeypatch.setattr(suite_orchestrator, "create_case_run", AsyncMock(return_value=await db.get(Run, 33)))
        call = suite_orchestrator.execute_case_run(
            db, await db.get(SuiteRun, 44), await db.get(Case, 1), {}, route_to_worker=True, run_case_task=object()
        )
        result, _ = await asyncio.wait_for(asyncio.gather(call, finish_on_worker()), timeout=5)
        assert requests == [33] and result["status"] == outcome.value
        assert bool(result.get("suite_cancel_requested")) == (outcome == RunStatus.cancelled)
        assert (await db.get(Run, 33)).duration_ms == 490


@pytest.mark.asyncio
@pytest.mark.parametrize("reused", [True, False])
async def test_old_owner_cannot_overwrite_recovered_or_replaced_suite(group_sessions, reused):
    async with group_sessions() as db:
        stale = await db.get(SuiteRun, 44)
        async with group_sessions.begin() as control:
            current = await control.get(SuiteRun, 44)
            if reused:
                current.identity_token = "new-owner"
            else:
                current.status = SuiteRunStatus.error
                current.error_message = "Worker heartbeat expired"
        assert not await execute_suite_cases(
            db, stale, await db.get(Suite, 1), {}, is_cancelled_fn=lambda *_: True, mark_flaky_fn=AsyncMock()
        )
        await db.commit()
    async with group_sessions() as db:
        saved = await db.get(SuiteRun, 44)
        assert saved.status == (SuiteRunStatus.running if reused else SuiteRunStatus.error)
        assert saved.error_message == (None if reused else "Worker heartbeat expired")
        assert not saved.case_run_ids


@pytest.mark.asyncio
async def test_teardown_failure_takes_priority_over_a_stop(group_sessions, monkeypatch):
    def teardown(*_args):
        raise ApiHookError("清理失败")

    monkeypatch.setattr(suite_orchestrator, "execute_api_hooks", teardown)
    async with group_sessions.begin() as db:
        run = await db.get(SuiteRun, 44)
        await request_cancel(db, "suite", run)
        await execute_suite_cases(
            db, run, await db.get(Suite, 1), {}, is_cancelled_fn=lambda *_: True, mark_flaky_fn=AsyncMock()
        )
        assert run.status == SuiteRunStatus.failed and "清理失败" in run.error_message
        assert run.result_summary["error"] == 1 and run.result_summary["fixtures"]["status"] == "failed"


@pytest.mark.asyncio
async def test_unknown_stop_without_request_is_still_an_error(group_sessions):
    async with group_sessions.begin() as db:
        run = await db.get(SuiteRun, 44)
        await execute_suite_cases(
            db,
            run,
            await db.get(Suite, 1),
            {},
            is_cancelled_fn=lambda *_: True,
            mark_flaky_fn=AsyncMock(),
        )
        assert run.status == SuiteRunStatus.error and "归属" in run.error_message
        assert all("用户" not in item["error"] for item in run.case_run_ids)


@pytest.mark.asyncio
@pytest.mark.parametrize("child_status,expected", [("cancelled", "cancelled"), ("failed", "failed")])
async def test_plan_does_not_convert_cancelled_suite_to_failure_or_success(group_sessions, child_status, expected):
    async with group_sessions.begin() as db:
        run = await db.get(PlanRun, 28)
        plan = SimpleNamespace(config={}, suite_ids=[{"suite_id": 1}], creator_id=1)
        await execute_plan_suites(
            db,
            run,
            plan,
            {},
            is_cancelled_fn=lambda *_: False,
            execute_plan_suite_fn=AsyncMock(return_value={"suite_id": 1, "status": child_status}),
        )
        assert run.status.value == expected
        assert run.result_summary["error"] == 0
