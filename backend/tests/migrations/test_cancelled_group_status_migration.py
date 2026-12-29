"""历史取消回填必须同时核对请求、原始原因、子项、汇总和租约。"""

from datetime import UTC, datetime
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select

from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.execution_run_lease import ExecutionRunLease
from app.models.plan import PlanRun
from app.models.suite import SuiteRun


def test_cancelled_group_upgrade_preserves_failed_and_unverified_runs(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "alembic/versions/20261228_0105_add_cancelled_group_status.py"
    spec = spec_from_file_location("cancelled_group_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "20261227_0104"
    for name in ("suiterunstatus", "planrunstatus"):
        assert f"ALTER TYPE {name} ADD VALUE IF NOT EXISTS 'cancelled'" in path.read_text(encoding="utf-8")
    load_all_models()
    engine = create_engine("sqlite://")
    now = datetime.now(UTC)
    rows = [{"status": status} for status in ("passed", "passed", "skipped", "skipped")]
    summary = {"total": 4, "passed": 2, "failed": 0, "error": 0, "skipped": 2}
    old_message = "套件已请求停止或执行归属无法确认；已启动子任务/批次已结束，后续用例未继续执行"
    with engine.begin() as conn:
        Base.metadata.create_all(conn, tables=[m.__table__ for m in (SuiteRun, PlanRun, ExecutionRunLease)])
        conn.exec_driver_sql("CREATE TABLE test_runs (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO test_runs (id) VALUES (1)")
        for idx, changes in enumerate(
            [
                {},
                {"cancel_requested_at": None},
                {"result_summary": {**summary, "failed": 1}},
                {"case_run_ids": [*rows[:3], {"status": "error"}]},
                {"error_message": "Worker heartbeat expired"},
                {"result_summary": {**summary, "fixtures": {"status": "failed"}}},
                {"case_run_ids": []},
                {"identity_token": "expired"},
            ],
            44,
        ):
            data = dict(
                id=idx,
                status="error",
                suite_id=1,
                triggered_by=1,
                cancel_requested_at=now,
                error_message=old_message,
                result_summary=summary,
                case_run_ids=rows,
            )
            conn.execute(SuiteRun.__table__.insert().values({**data, **changes}))
        conn.execute(
            ExecutionRunLease.__table__.insert().values(
                run_id=51,
                task_type="suite",
                run_identity="expired",
                lease_token="token",
                worker_id="worker",
                acquired_at=now,
                heartbeat_at=now,
                expires_at=now,
                status="expired",
            )
        )
        conn.execute(
            PlanRun.__table__.insert().values(
                id=28,
                plan_id=1,
                status="error",
                error_message="用户取消了排队执行；未继续启动子任务",
                cancel_requested_at=now,
            )
        )
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(conn)))
        for _ in range(2):
            migration.upgrade()
            assert conn.exec_driver_sql("SELECT suite_cancel_requested FROM test_runs WHERE id=1").scalar_one() == 0
            assert conn.scalars(select(SuiteRun.id).where(SuiteRun.status == "cancelled")).all() == [44]
            assert conn.scalar(select(SuiteRun.result_summary).where(SuiteRun.id == 44)) == summary
            assert conn.scalar(select(PlanRun.status)) == "cancelled"
            migration.downgrade()
            assert [c["name"] for c in inspect(conn).get_columns("test_runs")] == ["id"]
            assert set(conn.scalars(select(SuiteRun.status))) == {"error"}
            assert conn.scalar(select(PlanRun.status)) == "error"
    engine.dispose()
