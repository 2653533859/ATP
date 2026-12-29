"""N1 transaction regressions. SQLite is real; broker transport is simulated.

These tests establish persistence/identity invariants, not live dual-mode acceptance.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.case import TestCase, TestRun
from app.models.project import Project, Module
from app.models.bootstrap import load_all_models
from app.models.execution_dispatch import ExecutionDispatch
from app.models.execution_run_lease import ExecutionRunLease
from app.models.group_run_child import GroupRunChild
from app.models.mobile_special import DeviceScopeType, MobileSpecialRun, MobileSpecialTask, TaskType, TriggerType
from app.models.plan import PlanRun, TestPlan
from app.models.suite import SuiteRun, SuiteRunStatus, TestSuite
from app.services import execution_dispatch as dispatch
from app.services import group_execution as groups
from app.services.execution_run_leases import reconcile_expired_execution_run_leases
from app.services.suite_delivery import SuiteDeliveryRejected, accept_suite_delivery


@pytest.fixture
def store(tmp_path, monkeypatch):
    from app.worker.celery_app import celery_app

    load_all_models()
    path = tmp_path / "acceptance.sqlite3"
    engine = create_engine(f"sqlite:///{path}")
    tables = [
        Project,
        Module,
        TestCase,
        TestRun,
        TestSuite,
        SuiteRun,
        TestPlan,
        PlanRun,
        ExecutionDispatch,
        ExecutionRunLease,
        GroupRunChild,
        MobileSpecialTask,
        MobileSpecialRun,
    ]
    Base.metadata.create_all(engine, tables=[model.__table__ for model in tables])
    sessions = sessionmaker(engine, expire_on_commit=False)
    import app.core.database as database

    sent_tasks: list[tuple] = []
    monkeypatch.setattr(database, "sync_session_factory", sessions, raising=False)
    monkeypatch.setattr(dispatch, "_session", sessions)
    monkeypatch.setattr(celery_app, "send_task", lambda *a, **kw: sent_tasks.append((a, kw)), raising=False)
    with sessions.begin() as db:
        suite = TestSuite(name="Isolated", project_id=1, creator_id=1)
        plan = TestPlan(name="Isolated", project_id=1, creator_id=1)
        db.add_all([suite, plan, Project(id=1, name="Test", owner_id=1)])
        db.flush()
        run = SuiteRun(suite_id=suite.id, triggered_by=1, trace_id="n16-fixture")
        plan_run = PlanRun(plan_id=plan.id, triggered_by=1)
        db.add_all([run, plan_run])
        db.flush()
        dispatch.record_suite_dispatch(db, run=run, project_id=1, extra_vars={}, queue="default")
    yield SimpleNamespace(
        engine=engine, sessions=sessions, path=path, run=run, plan_run=plan_run, sent_tasks=sent_tasks
    )
    engine.dispose()


def intent(store):
    with store.sessions() as db:
        return db.scalar(select(ExecutionDispatch))


def delivery(store):
    row = intent(store)
    return SimpleNamespace(
        request=SimpleNamespace(
            id=row.id,
            headers={
                "atp_dispatch_id": row.id,
                "atp_run_identity": row.run_identity,
            },
        )
    )


def test_commit_before_wakeup_survives_restart_and_enqueues_once(store):
    # No wakeup occurred after committing the intent; polling must discover it.
    assert dispatch.process_next_dispatch()
    assert not dispatch.process_next_dispatch()
    assert len(store.sent_tasks) == 1
    assert intent(store).status == "submitted"
    assert intent(store).attempt_count == 1


@pytest.mark.parametrize("change", [None, "stopped", "replaced", "moved"])
def test_scheduled_mobile_dispatch_survives_restart_and_rechecks_target(store, change):
    assert dispatch.process_next_dispatch()  # Drain the fixture's suite intent.
    store.sent_tasks.clear()
    with store.sessions.begin() as db:
        task = MobileSpecialTask(
            name="Startup",
            project_id=1,
            task_type=TaskType.performance,
            device_scope_type=DeviceScopeType.single_device,
        )
        db.add(task)
        db.flush()
        run = MobileSpecialRun(
            task_id=task.id,
            task_type=task.task_type,
            trigger_type=TriggerType.schedule,
            config_snapshot={"_schedule_identity": "a" * 32},
        )
        db.add(run)
        db.flush()
        row = dispatch.record_dispatch(
            db, run=run, task_name="run_mobile_special_task", project_id=1, extra_vars={}, queue="android-node-1"
        )
    with store.sessions.begin() as db:
        if change == "stopped":
            db.get(MobileSpecialRun, run.id).status = "stopped"
        if change == "replaced":
            db.get(MobileSpecialRun, run.id).config_snapshot = {}
        if change == "moved":
            db.get(MobileSpecialTask, task.id).project_id = 2

    assert dispatch.process_next_dispatch()
    assert not dispatch.process_next_dispatch()
    with store.sessions() as db:
        status = db.get(ExecutionDispatch, row.id).status
    if change:
        assert status == ("skipped" if change == "stopped" else "blocked")
        assert not store.sent_tasks
    else:
        assert status == "submitted"
        [(names, options)] = store.sent_tasks
        assert names == ("run_mobile_special_task",)
        assert options["args"] == (run.id,)
        assert options["queue"] == "android-node-1"
        assert options["headers"]["atp_run_identity"] == "a" * 32


def test_simultaneous_duplicates_accept_one_and_only_one(store):
    dispatch.process_next_dispatch()

    def accept(_):
        try:
            accept_suite_delivery(delivery(store), store.run.id, {}, "n16-fixture")
            return True
        except SuiteDeliveryRejected:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(accept, range(8))) == 1


def test_stale_mobile_delivery_cannot_claim_or_recover_a_replacement(store):
    from app.services.execution_run_leases import ExecutionLeaseConflict, acquire_execution_run_lease

    with store.sessions() as db:
        run = MobileSpecialRun(task_id=1, task_type=TaskType.performance, config_snapshot={"_schedule_identity": "new"})
        db.add(run)
        db.commit()
        now = datetime.now(timezone.utc)
        options = dict(
            task_type="android",
            run_id=run.id,
            lease_token="lease",
            worker_id="a",
            celery_task_id=None,
            ttl_seconds=60,
            now=now,
        )
        with pytest.raises(ExecutionLeaseConflict):
            acquire_execution_run_lease(db, run_identity="old", **options)
        acquire_execution_run_lease(db, run_identity="new", **options)
        run.config_snapshot = {"_schedule_identity": "replacement"}
        db.commit()
        counts = reconcile_expired_execution_run_leases(db, now=now + timedelta(minutes=2))
        assert counts["leases"] == 1 and counts["android"] == 0
        assert run.status == "pending"


def test_expired_publication_remains_uncertain_without_retry(store):
    with store.sessions.begin() as db:
        db.execute(
            update(ExecutionDispatch).values(
                status="publishing", claimed_at=datetime.now(timezone.utc) - timedelta(minutes=6)
            )
        )
    dispatch.reconcile_expired_publications()
    assert intent(store).status == "uncertain"
    assert not dispatch.process_next_dispatch()


@pytest.mark.parametrize("matching", [False, True])
def test_child_suite_lease_is_bound_to_its_resource_identity(store, matching):
    now = datetime.now(timezone.utc)
    with store.sessions.begin() as db:
        db.execute(update(PlanRun).values(status="passed"))
        db.execute(update(SuiteRun).values(status="passed"))
        db.add(
            GroupRunChild(
                parent_kind="plan",
                parent_run_id=store.plan_run.id,
                parent_identity=store.plan_run.identity_token,
                child_kind="suite",
                child_id=store.run.id,
                child_identity=store.run.identity_token,
            )
        )
        db.add(
            ExecutionRunLease(
                task_type="suite",
                run_id=store.run.id,
                run_identity=store.run.identity_token if matching else "old-resource",
                lease_token="a" * 32,
                worker_id="old-worker",
                status="expired",
                acquired_at=now,
                heartbeat_at=now,
                expires_at=now,
            )
        )

    async def read():
        engine = create_async_engine(f"sqlite+aiosqlite:///{store.path}")
        try:
            async with async_sessionmaker(engine)() as db:
                run = await db.get(PlanRun, store.plan_run.id)
                state = await groups.execution_state(db, "plan", run)
                assert state.reason == ("child_execution_uncertain" if matching else "terminal")
                assert state.requires_reconciliation is matching
                assert state.children[0].verified
                assert state.children[0].execution_uncertain is matching
        finally:
            await engine.dispose()

    asyncio.run(read())


def test_terminal_plan_with_hidden_child_requires_reconciliation(store):
    with store.sessions.begin() as db:
        db.execute(update(PlanRun).values(status="passed"))
        db.execute(update(SuiteRun).values(status="passed"))
        children = [store.run]
        for index in range(200):
            child = SuiteRun(
                suite_id=store.run.suite_id,
                triggered_by=1,
                status=SuiteRunStatus.running if index == 199 else SuiteRunStatus.passed,
            )
            db.add(child)
            children.append(child)
        db.flush()
        db.add_all(
            GroupRunChild(
                parent_kind="plan",
                parent_run_id=store.plan_run.id,
                parent_identity=store.plan_run.identity_token,
                child_kind="suite",
                child_id=child.id,
                child_identity=child.identity_token,
            )
            for child in children
        )

    async def read():
        engine = create_async_engine(f"sqlite+aiosqlite:///{store.path}")
        try:
            async with async_sessionmaker(engine)() as db:
                run = await db.get(PlanRun, store.plan_run.id)
                state = await groups.execution_state(db, "plan", run)
                assert state.child_count == 201
                assert len(state.children) == 200
                assert state.children_truncated
                assert state.reason == "children_truncated"
                assert state.requires_reconciliation
                assert state.has_more
                assert state.next_cursor is not None
                assert state.active_children_count == 0

                next_page = await groups.execution_state(db, "plan", run, limit=50, cursor=state.next_cursor)
                assert len(next_page.children) == 1
                assert next_page.children[0].status == "running"
                assert next_page.active_children_count == 1
                assert not next_page.has_more
        finally:
            await engine.dispose()

    asyncio.run(read())


def test_rollbacks_leave_neither_new_run_nor_intent(store):
    with store.sessions() as db:
        run = SuiteRun(suite_id=store.run.suite_id, triggered_by=1)
        db.add(run)
        db.flush()
        dispatch.record_suite_dispatch(db, run=run, project_id=1, extra_vars={}, queue="default")
        db.flush()
        db.rollback()
    with store.sessions() as db:
        assert len(db.scalars(select(SuiteRun)).all()) == 1
        assert len(db.scalars(select(ExecutionDispatch)).all()) == 1


def test_acceptance_is_permanent_even_if_worker_dies_before_start(store):
    with store.sessions.begin() as db:
        db.execute(update(ExecutionDispatch).values(status="uncertain", mode="server"))
    task = delivery(store)
    assert accept_suite_delivery(task, store.run.id, {}, "n16-fixture") == store.run.identity_token
    with pytest.raises(SuiteDeliveryRejected, match="INTENT_NOT_ACCEPTABLE"):
        accept_suite_delivery(task, store.run.id, {}, "n16-fixture")
    assert not dispatch.process_next_dispatch()
    assert intent(store).execution_token
    with store.sessions() as db:
        assert db.get(SuiteRun, store.run.id).status == SuiteRunStatus.pending


@pytest.mark.parametrize("fault", ["identity", "payload", "task_id", "headers"])
def test_invalid_message_does_not_consume_valid_delivery(store, fault):
    dispatch.process_next_dispatch()
    task = delivery(store)
    variables = {}
    if fault == "identity":
        task.request.headers["atp_run_identity"] = "replacement"
    elif fault == "payload":
        variables = {"unexpected": True}
    elif fault == "task_id":
        task.request.id = "another-message"
    else:
        task.request.headers = {}
    with pytest.raises(SuiteDeliveryRejected):
        accept_suite_delivery(task, store.run.id, variables, "n16-fixture")
    assert intent(store).execution_token is None
    accept_suite_delivery(delivery(store), store.run.id, {}, "n16-fixture")


def test_broker_timeout_is_uncertain_and_never_republished(store, monkeypatch):
    from app.worker.celery_app import celery_app

    with store.sessions.begin() as db:
        db.execute(update(ExecutionDispatch).values(mode="server"))
    calls = []

    def send(*args, **kwargs):
        calls.append(kwargs)
        raise TimeoutError("transport outcome unknown")

    monkeypatch.setattr(celery_app, "send_task", send, raising=False)
    assert dispatch.process_next_dispatch()
    assert intent(store).status == "uncertain"
    assert not dispatch.process_next_dispatch()
    assert len(calls) == 1
    assert calls[0]["retry"] is False


@pytest.mark.parametrize("kind", ["suite", "plan"])
@pytest.mark.parametrize("running", [False, True])
def test_cancel_is_persistent_and_does_not_claim_running_work_stopped(store, kind, running):
    model = SuiteRun if kind == "suite" else PlanRun
    source = store.run if kind == "suite" else store.plan_run
    with store.sessions.begin() as db:
        db.execute(update(model).values(status="running" if running else "pending"))

    async def cancel_twice():
        engine = create_async_engine(f"sqlite+aiosqlite:///{store.path}")
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                run = await db.get(model, source.id)
                assert await groups.request_cancel(db, kind, run) is (not running)
                await db.commit()
                first = run.cancel_requested_at
                assert await groups.request_cancel(db, kind, run) is False
                await db.commit()
                assert run.cancel_requested_at == first
        finally:
            await engine.dispose()

    asyncio.run(cancel_twice())
    with store.sessions() as db:
        run = db.get(model, source.id)
        assert run.cancel_requested_at is not None
        assert run.status.value == ("running" if running else "cancelled")
    if kind == "suite" and not running:
        dispatch.process_next_dispatch()
        assert intent(store).status == "skipped"


@pytest.mark.parametrize("kind", ["suite", "plan"])
@pytest.mark.parametrize("replacement,terminal", [(False, False), (True, False), (False, True)])
def test_expired_worker_preserves_replacements_and_terminal_results(store, kind, replacement, terminal):
    model = SuiteRun if kind == "suite" else PlanRun
    source = store.run if kind == "suite" else store.plan_run
    now = datetime.now(timezone.utc)
    with store.sessions.begin() as db:
        run = db.get(model, source.id)
        run.status = "passed" if terminal else "running"
        if replacement:
            run.identity_token = "b" * 32
        db.add(
            ExecutionRunLease(
                task_type=kind,
                run_id=source.id,
                run_identity=source.identity_token,
                lease_token="a" * 32,
                worker_id="lost",
                status="active",
                acquired_at=now,
                heartbeat_at=now,
                expires_at=now - timedelta(seconds=1),
            )
        )
    with store.sessions.begin() as db:
        counts = reconcile_expired_execution_run_leases(db, now=now)
    with store.sessions() as db:
        status = db.get(model, source.id).status.value
    assert status == ("passed" if terminal else "running" if replacement else "error")
    assert counts[kind] == (0 if replacement or terminal else 1)


@pytest.mark.parametrize("kind", ["case", "plan"])
def test_delivery_verifies_payload_and_accepts_once(store, kind):
    from app.services.suite_delivery import accept_delivery

    dispatch.process_next_dispatch()
    name = f"run_test_{kind}"
    with store.sessions.begin() as db:
        if kind == "case":
            db.add(Module(id=1, name="mod", project_id=1))
            db.add(TestCase(id=1, name="case", summary="s", case_code="1", case_type="api", module_id=1, creator_id=1))
            run = TestRun(case_id=1, triggered_by=1)
        else:
            run = db.get(PlanRun, store.plan_run.id)
        db.add(run)
        db.flush()
        row = dispatch.record_dispatch(
            db, task_name=name, run=run, project_id=1, extra_vars={"private": "sensitive"}, queue="default"
        )
        assert "sensitive" not in row.args_ciphertext
    assert dispatch.process_next_dispatch()
    args, kwargs = store.sent_tasks[-1]
    assert args == (name,)
    task = SimpleNamespace(request=SimpleNamespace(id=kwargs["task_id"], headers=kwargs["headers"]))
    with pytest.raises(SuiteDeliveryRejected, match="DISPATCH_HEADERS_REQUIRED"):
        accept_delivery(name, None, *kwargs["args"])
    with pytest.raises(SuiteDeliveryRejected, match="PAYLOAD"):
        accept_delivery(name, task, run.id, {}, run.trace_id)
    assert accept_delivery(name, task, *kwargs["args"]) == run.identity_token
    with pytest.raises(SuiteDeliveryRejected):
        accept_delivery(name, task, *kwargs["args"])


@pytest.mark.parametrize("scenario", ["stale", "concurrent", "rollback", "invalid", "empty"])
def test_cron_claim_and_dispatch_share_transaction(store, monkeypatch, scenario):
    from app.services import plan_schedule as scheduler
    from app.services.execution_context import ExecutionContext
    from app.models.plan import ScheduleType

    now = datetime(2026, 12, 12, 1, 0, tzinfo=timezone.utc)
    due = now - timedelta(minutes=1)

    async def context(db, project_id, env_id, overrides):
        assert (project_id, env_id) == (1, 3)
        return ExecutionContext("test", {"source": "env"})

    monkeypatch.setattr(scheduler, "build_execution_context", context)
    with store.sessions.begin() as db:
        plan = db.get(TestPlan, store.plan_run.plan_id)
        plan.env_id = 3
        plan.suite_ids = [] if scenario == "empty" else [{"suite_id": 1}]
        plan.schedule_type = ScheduleType.cron
        plan.cron_expression = "bad cron" if scenario == "invalid" else "*/5 * * * *"
        plan.next_run_at = due
        plan.is_enabled = True

    async def scan():
        engine = create_async_engine(f"sqlite+aiosqlite:///{store.path}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            if scenario == "concurrent":
                ready = asyncio.Barrier(2)

                async def claim():
                    async with factory() as db:
                        snapshot = await db.get(TestPlan, plan.id)
                        await asyncio.wait_for(ready.wait(), timeout=5)
                        claimed = await scheduler.schedule_due_plan(db, snapshot, now)
                        await db.commit()
                        return claimed

                assert sorted(await asyncio.gather(claim(), claim())) == [False, True]
                return

            async with factory() as db:
                first = await db.get(TestPlan, plan.id)
                claimed = await scheduler.schedule_due_plan(db, first, now)
                assert claimed == (scenario in {"rollback", "stale"})
                if scenario == "rollback":
                    await db.rollback()
                else:
                    await db.commit()
            if scenario == "stale":
                async with factory() as db:
                    assert not await scheduler.schedule_due_plan(db, first, now)
                    await db.commit()
        finally:
            await engine.dispose()

    asyncio.run(scan())
    with store.sessions() as db:
        saved = db.get(TestPlan, plan.id)
        assert saved.is_enabled == (scenario != "invalid")
        intents = db.scalars(select(ExecutionDispatch).where(ExecutionDispatch.task_name == "run_test_plan")).all()
        runs = db.scalars(select(PlanRun)).all()
        if scenario in {"stale", "concurrent"}:
            assert len(intents) == 1 and len(runs) == 2
            assert saved.next_run_at.replace(tzinfo=timezone.utc) == now + timedelta(minutes=5)
            assert dispatch._prepare(db, intents[0])[1] == {"source": "env"}
        else:
            assert not intents and len(runs) == 1
            if scenario == "invalid":
                assert saved.next_run_at is None
            else:
                assert saved.next_run_at.replace(tzinfo=timezone.utc) == due
