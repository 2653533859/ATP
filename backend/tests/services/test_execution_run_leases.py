"""Regression tests for execution worker leases and lost-worker recovery."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.case import RunStatus as CaseRunStatus
from app.models.case import CaseType, TestCase, TestRun
from app.models.device import Device, DeviceLease, DeviceStatus
from app.models.bootstrap import load_all_models
from app.models.execution_run_lease import ExecutionRunLease
from app.models.mobile_special import MobileSpecialRun, RunStatus as MobileRunStatus, TaskType
from app.models.performance import PerformanceRun, PerformanceRunStatus
from app.models.plan import PlanRun, PlanRunStatus
from app.models.suite import SuiteRun, SuiteRunStatus
from app.services.execution_run_leases import (
    ExecutionLeaseConflict,
    ExecutionRunLeaseGuard,
    acquire_execution_run_lease,
    heartbeat_execution_run_lease,
    reconcile_expired_execution_run_leases,
    release_execution_run_lease,
)

load_all_models()


class _LeaseSession:
    def __init__(self, lease=None, runs=None):
        self.lease = lease
        self.runs = runs or {}
        self.commits = 0
        self.rollbacks = 0

    def scalar(self, _statement):
        return self.lease

    def add(self, value):
        self.lease = value

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def get(self, model, run_id):
        return self.runs.get((model, run_id))


def test_late_performance_delivery_cannot_lease_reassigned_shard():
    session = _LeaseSession()
    with pytest.raises(ExecutionLeaseConflict, match="reassigned"):
        acquire_execution_run_lease(
            session,
            task_type="performance",
            run_id=12,
            lease_token="first",
            worker_id="a",
            celery_task_id=None,
            ttl_seconds=30,
            run_identity="6",
        )
    assert session.commits == 0
    assert session.lease is None


def test_existing_lease_rejects_duplicate_delivery_and_expired_lease_requires_new_run():
    now = datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc)
    session = _LeaseSession()
    lease = acquire_execution_run_lease(
        session,
        task_type="case",
        run_id=7,
        lease_token="first",
        worker_id="worker-a",
        celery_task_id="task-a",
        ttl_seconds=90,
        now=now,
    )

    with pytest.raises(ExecutionLeaseConflict, match="worker-a"):
        acquire_execution_run_lease(
            session,
            task_type="case",
            run_id=7,
            lease_token="duplicate",
            worker_id="worker-b",
            celery_task_id="task-b",
            ttl_seconds=90,
            now=now + timedelta(seconds=30),
        )

    lease.expires_at = now - timedelta(seconds=1)
    lease.status = "released"
    with pytest.raises(ExecutionLeaseConflict, match="released lease"):
        acquire_execution_run_lease(
            session,
            task_type="case",
            run_id=7,
            lease_token="replacement",
            worker_id="worker-b",
            celery_task_id="task-b",
            ttl_seconds=90,
            now=now + timedelta(seconds=91),
        )


def test_expired_active_lease_is_recovered_instead_of_replaying_the_same_run():
    now = datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc)
    run = TestRun(id=7, case_id=1, triggered_by=1, status=CaseRunStatus.running, result_summary={})
    lease = ExecutionRunLease(
        task_type="case",
        run_id=7,
        lease_token="expired",
        worker_id="dead-worker",
        status="active",
        acquired_at=now - timedelta(minutes=3),
        heartbeat_at=now - timedelta(minutes=2),
        expires_at=now - timedelta(minutes=1),
    )
    session = _LeaseSession(lease, {(TestRun, 7): run})

    with pytest.raises(ExecutionLeaseConflict, match="create a new run"):
        acquire_execution_run_lease(
            session,
            task_type="case",
            run_id=7,
            lease_token="late-delivery",
            worker_id="worker-b",
            celery_task_id="task-b",
            ttl_seconds=90,
            now=now,
        )

    assert lease.status == "expired"
    assert run.status == CaseRunStatus.error


class _InsertRaceSession(_LeaseSession):
    def __init__(self, winner):
        super().__init__()
        self.winner = winner
        self.scalar_calls = 0

    def scalar(self, _statement):
        self.scalar_calls += 1
        return None if self.scalar_calls == 1 else self.winner

    def commit(self):
        raise IntegrityError("insert", {}, RuntimeError("duplicate"))


def test_concurrent_insert_race_is_reported_as_a_lease_conflict():
    now = datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc)
    winner = ExecutionRunLease(
        task_type="suite",
        run_id=9,
        lease_token="winner",
        worker_id="worker-a",
        status="active",
        acquired_at=now,
        heartbeat_at=now,
        expires_at=now + timedelta(seconds=90),
    )
    session = _InsertRaceSession(winner)

    with pytest.raises(ExecutionLeaseConflict, match="worker-a"):
        acquire_execution_run_lease(
            session,
            task_type="suite",
            run_id=9,
            lease_token="loser",
            worker_id="worker-b",
            celery_task_id="task-b",
            ttl_seconds=90,
            now=now,
        )

    assert session.rollbacks == 1


class _UpdateSession:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self.commits = 0

    def execute(self, _statement):
        return SimpleNamespace(rowcount=self.rowcount)

    def commit(self):
        self.commits += 1


def test_heartbeat_and_release_require_the_current_fencing_token():
    heartbeat_session = _UpdateSession(1)
    assert heartbeat_execution_run_lease(
        heartbeat_session,
        task_type="plan",
        run_id=11,
        lease_token="current",
        ttl_seconds=90,
    )
    stale_session = _UpdateSession(0)
    assert not release_execution_run_lease(
        stale_session,
        task_type="plan",
        run_id=11,
        lease_token="stale",
    )


class _RecoverySession:
    def __init__(self, leases, runs):
        self.leases = leases
        self.runs = runs

    def scalars(self, _statement):
        return self.leases

    def get(self, model, run_id):
        return self.runs.get((model, run_id))


def test_reconcile_expired_leases_does_not_guess_legacy_group_identity():
    now = datetime(2026, 9, 8, 10, 0, tzinfo=timezone.utc)
    task_types = ["case", "suite", "plan", "android", "performance"]
    leases = [
        ExecutionRunLease(
            task_type=task_type,
            run_id=index,
            lease_token=f"token-{index}",
            worker_id="dead-worker",
            status="active",
            acquired_at=now - timedelta(minutes=5),
            heartbeat_at=now - timedelta(minutes=3),
            expires_at=now - timedelta(minutes=2),
        )
        for index, task_type in enumerate(task_types, start=1)
    ]
    case_run = TestRun(id=1, case_id=1, triggered_by=1, status=CaseRunStatus.running, result_summary={})
    suite_run = SuiteRun(id=2, suite_id=1, triggered_by=1, status=SuiteRunStatus.running, result_summary={})
    plan_run = PlanRun(id=3, plan_id=1, status=PlanRunStatus.running, result_summary={})
    mobile_run = MobileSpecialRun(
        id=4,
        task_id=1,
        task_type=TaskType.performance,
        status=MobileRunStatus.running,
        summary_json={},
        config_snapshot={},
    )
    performance_run = PerformanceRun(
        id=5,
        performance_test_id=1,
        project_id=1,
        status=PerformanceRunStatus.running.value,
        options_snapshot={},
        summary={},
    )
    session = _RecoverySession(
        leases,
        {
            (TestRun, 1): case_run,
            (SuiteRun, 2): suite_run,
            (PlanRun, 3): plan_run,
            (MobileSpecialRun, 4): mobile_run,
            (PerformanceRun, 5): performance_run,
        },
    )

    counts = reconcile_expired_execution_run_leases(session, now=now)

    assert counts == {
        "android": 1,
        "case": 1,
        "performance": 1,
        "plan": 0,
        "suite": 0,
        "leases": 5,
        "runs": 3,
    }
    assert case_run.status == CaseRunStatus.error
    assert suite_run.status == SuiteRunStatus.running
    assert plan_run.status == PlanRunStatus.running
    assert mobile_run.status == MobileRunStatus.failed
    assert performance_run.status == PerformanceRunStatus.failed.value
    assert all(lease.status == "expired" for lease in leases)


class _AndroidRecoverySession(_RecoverySession):
    def __init__(self, execution_lease, run, case, device, device_lease):
        super().__init__(
            [execution_lease],
            {
                (TestRun, run.id): run,
                (TestCase, case.id): case,
            },
        )
        self.scalar_values = [device_lease, device, device_lease]
        self.deleted = []

    def scalar(self, _statement):
        return self.scalar_values.pop(0)

    def delete(self, value):
        self.deleted.append(value)


def test_reconcile_abandoned_android_case_releases_its_device_lease():
    now = datetime(2026, 9, 10, 10, 0, tzinfo=timezone.utc)
    run = TestRun(id=21, case_id=8, triggered_by=1, status=CaseRunStatus.running, result_summary={})
    case = TestCase(
        id=8,
        name="Android recovery",
        case_code="ANDROID-RECOVERY",
        summary="Android recovery",
        case_type=CaseType.android,
        module_id=1,
        creator_id=1,
        config={"device_serial": "device-1"},
    )
    device = Device(id=5, serial="device-1", status=DeviceStatus.busy)
    device_lease = DeviceLease(
        id=13,
        device_id=5,
        lease_token="device-token",
        owner_label="case-run:21",
        acquired_at=now - timedelta(minutes=3),
        heartbeat_at=now - timedelta(minutes=3),
        expires_at=now + timedelta(minutes=12),
    )
    execution_lease = ExecutionRunLease(
        task_type="case",
        run_id=21,
        lease_token="execution-token",
        worker_id="dead-android-worker",
        status="active",
        acquired_at=now - timedelta(minutes=3),
        heartbeat_at=now - timedelta(minutes=2),
        expires_at=now - timedelta(minutes=1),
    )
    session = _AndroidRecoverySession(execution_lease, run, case, device, device_lease)

    counts = reconcile_expired_execution_run_leases(session, now=now)

    assert counts["case"] == 1
    assert run.status == CaseRunStatus.error
    assert run.result_summary["execution_recovery"] == {
        "reason": "worker_heartbeat_expired",
        "device_lease_released": True,
    }
    assert session.deleted == [device_lease]
    assert device.status == DeviceStatus.online


def test_case_recovery_uses_atomic_update_and_skips_terminal_or_mismatched_identity(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models.base import Base
    from app.models.project import Module, Project
    from app.models.user import User, UserRole
    from app.services.execution_run_leases import _recover_run

    engine = create_engine(f"sqlite:///{tmp_path / 'lease_atomic.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    with session_factory() as session:
        user = User(username="u1", email="u1@example.com", hashed_password="x", role=UserRole.engineer, is_active=True)
        session.add(user)
        session.flush()
        proj = Project(name="P", owner_id=user.id)
        session.add(proj)
        session.flush()
        mod = Module(name="M", project_id=proj.id)
        session.add(mod)
        session.flush()
        case = TestCase(
            name="C",
            case_code="C-1",
            summary="s",
            case_type=CaseType.api,
            module_id=mod.id,
            creator_id=user.id,
        )
        session.add(case)
        session.flush()
        passed_run = TestRun(
            case_id=case.id, triggered_by=user.id, status=CaseRunStatus.passed, identity_token="tok-pass"
        )
        active_run = TestRun(
            case_id=case.id, triggered_by=user.id, status=CaseRunStatus.running, identity_token="tok-live"
        )
        session.add_all([passed_run, active_run])
        session.commit()

        assert _recover_run(session, "case", passed_run.id, run_identity="tok-pass") is False
        assert _recover_run(session, "case", active_run.id, run_identity="tok-stale") is False
        assert _recover_run(session, "case", active_run.id, run_identity="tok-live") is True
        session.commit()

        session.refresh(passed_run)
        session.refresh(active_run)
        assert passed_run.status == CaseRunStatus.passed
        assert active_run.status == CaseRunStatus.error


def test_guard_caps_heartbeat_interval_below_the_expiry_window(monkeypatch):
    monkeypatch.setattr("app.services.execution_run_leases.settings.EXECUTION_RUN_LEASE_TTL_SECONDS", 30)
    monkeypatch.setattr("app.services.execution_run_leases.settings.EXECUTION_RUN_LEASE_HEARTBEAT_SECONDS", 1200)

    assert ExecutionRunLeaseGuard("case", 1).heartbeat_interval == 10


def test_guard_fences_a_late_worker_when_its_lease_was_already_recovered(monkeypatch):
    import app.core.database as database
    import app.services.execution_run_leases as lease_service

    class _GuardSession:
        def __init__(self):
            self.commits = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def commit(self):
            self.commits += 1

    session = _GuardSession()
    recovered = []
    monkeypatch.setattr(database, "sync_session_factory", lambda: session, raising=False)
    monkeypatch.setattr(lease_service, "release_execution_run_lease", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(
        lease_service,
        "_recover_run",
        lambda current, task_type, run_id, force=False, run_identity=None: recovered.append(
            (current, task_type, run_id, force)
        ),
    )
    guard = ExecutionRunLeaseGuard("performance", 41)

    guard.__exit__(None, None, None)

    assert recovered == [(session, "performance", 41, True)]
    assert session.commits == 1


@pytest.mark.parametrize("scenario", ["owned", "expired", "reconciled", "replaced", "cancelled", "wrong_token"])
def test_worker_cannot_commit_late_success(tmp_path, scenario):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models.base import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'fence.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    guard = ExecutionRunLeaseGuard("case", 1, run_identity="original")
    now = datetime.now(timezone.utc)
    with sessions() as worker:
        run = TestRun(id=1, case_id=1, triggered_by=1, status=CaseRunStatus.running, identity_token="original")
        worker.add(run)
        worker.commit()
        acquire_execution_run_lease(
            worker,
            task_type="case",
            run_id=1,
            lease_token=guard.lease_token,
            worker_id="worker",
            celery_task_id=None,
            ttl_seconds=60,
            run_identity="original",
            now=now,
        )
        guard.protect_case_writes(worker)
        with sessions() as other:
            lease = other.get(ExecutionRunLease, 1)
            current = other.get(TestRun, 1)
            if scenario == "expired":
                lease.expires_at = now - timedelta(seconds=1)
            elif scenario == "reconciled":
                reconcile_expired_execution_run_leases(other, now=now + timedelta(minutes=5))
            elif scenario == "replaced":
                current.identity_token = "replacement"
            elif scenario == "cancelled":
                current.status = CaseRunStatus.cancelled
            elif scenario == "wrong_token":
                lease.lease_token = "other-owner"
            other.commit()
        run.status = CaseRunStatus.passed
        if scenario == "owned":
            worker.commit()
        else:
            with pytest.raises(ExecutionLeaseConflict):
                worker.commit()
            worker.rollback()
        worker.refresh(run)
        assert run.status == {
            "owned": CaseRunStatus.passed,
            "reconciled": CaseRunStatus.error,
            "cancelled": CaseRunStatus.cancelled,
        }.get(scenario, CaseRunStatus.running)


def test_recover_sharded_performance_run_aggregates_parent():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models.base import Base
    from app.services.execution_run_leases import _recover_run

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as session:
        parent = PerformanceRun(
            id=100,
            performance_test_id=1,
            project_id=1,
            status=PerformanceRunStatus.pending.value,
            options_snapshot={},
            summary={},
        )
        shard_ok = PerformanceRun(
            id=101,
            performance_test_id=1,
            parent_run_id=100,
            project_id=1,
            status=PerformanceRunStatus.success.value,
            options_snapshot={},
            summary={"shard_index": 0, "rps": 50.0, "p95_ms": 120.0, "p99_ms": 200.0, "error_rate": 0.0},
        )
        shard_dead = PerformanceRun(
            id=102,
            performance_test_id=1,
            parent_run_id=100,
            project_id=1,
            status=PerformanceRunStatus.running.value,
            duration_ms=420,
            options_snapshot={},
            summary={"shard_index": 1},
        )
        session.add_all([parent, shard_ok, shard_dead])
        session.commit()

        assert _recover_run(session, "performance", 102) is True
        session.commit()
        session.refresh(parent)
        assert parent.status == PerformanceRunStatus.failed.value
        assert parent.finished_at is not None
        assert parent.duration_ms == 420
        assert parent.error_message is not None


def test_recover_run_tolerates_none_mobile_config_snapshot():
    from app.services.execution_run_leases import _recover_run

    mobile_run = MobileSpecialRun(
        id=99,
        task_id=1,
        task_type=TaskType.performance,
        status=MobileRunStatus.running,
        summary_json={},
        config_snapshot=None,
    )
    session = _RecoverySession([], {(MobileSpecialRun, 99): mobile_run})
    assert _recover_run(session, "android", 99, run_identity="sched-1") is False


def test_recover_run_with_force_skips_terminal_and_reassigned_performance_shard():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models.base import Base
    from app.services.execution_run_leases import _recover_run

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as session:
        done_perf = PerformanceRun(
            id=201,
            performance_test_id=1,
            project_id=1,
            performance_node_id=11,
            status=PerformanceRunStatus.success.value,
            options_snapshot={},
            summary={},
        )
        reassigned_perf = PerformanceRun(
            id=202,
            performance_test_id=1,
            project_id=1,
            performance_node_id=22,
            status=PerformanceRunStatus.running.value,
            options_snapshot={},
            summary={},
        )
        session.add_all([done_perf, reassigned_perf])
        session.commit()

        # force=True must never clobber a terminal success run or another node's reassigned shard
        assert _recover_run(session, "performance", 201, force=True, run_identity="11") is False
        assert _recover_run(session, "performance", 202, force=True, run_identity="11") is False
        session.commit()

        session.refresh(done_perf)
        session.refresh(reassigned_perf)
        assert done_perf.status == PerformanceRunStatus.success.value
        assert reassigned_perf.status == PerformanceRunStatus.running.value
        assert _recover_run(session, "performance", 202, force=True, run_identity="22") is True
        session.commit()
        session.refresh(reassigned_perf)
        assert reassigned_perf.status == PerformanceRunStatus.failed.value
