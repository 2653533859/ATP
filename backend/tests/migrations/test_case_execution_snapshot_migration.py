"""旧运行保留原值，不能拿当前配置伪造历史快照。"""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app.models.case import TestRun


def test_case_execution_snapshot_migration(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / "alembic/versions/20261227_0102_bind_case_execution.py"
    spec = spec_from_file_location("case_binding_migration", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE test_runs (id INTEGER PRIMARY KEY, status TEXT)"))
        conn.execute(text("INSERT INTO test_runs (id,status) VALUES (1,'pending'),(2,'passed')"))
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(conn)))
        module.upgrade()
        column = inspect(conn).get_columns("test_runs")[-1]
        assert column["name"] == TestRun.execution_snapshot.name
        assert column["nullable"] and column["type"].python_type is str
        assert not conn.scalar(text("SELECT COUNT(*) FROM test_runs WHERE execution_snapshot IS NOT NULL"))
        module.downgrade()
        assert [c["name"] for c in inspect(conn).get_columns("test_runs")] == ["id", "status"]
        assert conn.execute(text("SELECT * FROM test_runs ORDER BY id")).all() == [(1, "pending"), (2, "passed")]
    engine.dispose()
