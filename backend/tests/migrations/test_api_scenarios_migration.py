"""场景表和运行记录的真实 DDL、约束、索引及反向迁移。"""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.models.api_scenario import ApiScenario, ApiScenarioRun


def test_scenario_tables_match_models_and_downgrade(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / "alembic/versions/20261227_0101_add_api_scenarios.py"
    spec = spec_from_file_location("api_scenarios_migration", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON"))
        for table in ("projects", "modules", "environments"):
            conn.execute(text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)"))
            conn.execute(text(f"INSERT INTO {table} (id) VALUES (1)"))
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(conn)))
        module.upgrade()
        inspector = inspect(conn)
        for model in (ApiScenario, ApiScenarioRun):
            table = model.__table__
            assert {col["name"]: col["nullable"] for col in inspector.get_columns(table.name)} == {
                col.name: col.nullable for col in table.columns
            }
            assert {i["name"]: i["column_names"] for i in inspector.get_indexes(table.name)} == {
                i.name: list(i.columns.keys()) for i in table.indexes
            }
        assert inspector.get_check_constraints("api_scenarios")[0]["name"] == "ck_api_scenarios_version"
        insert = text(
            "INSERT INTO api_scenarios(project_id, module_id, env_id, name, steps, version) "
            "VALUES (:pid, 1, 1, 'flow', '[]', :version)"
        )
        for pid, version in [(1, 0), (2, 1)]:
            with pytest.raises(IntegrityError):
                conn.execute(insert, {"pid": pid, "version": version})
        conn.execute(insert, {"pid": 1, "version": 1})
        conn.execute(
            text(
                "INSERT INTO api_scenario_runs(scenario_id, scenario_version, status, duration_ms) "
                "VALUES (1, 1, 'passed', 8)"
            )
        )
        conn.execute(text("DELETE FROM modules"))
        conn.execute(text("DELETE FROM environments"))
        assert conn.execute(text("SELECT module_id,env_id FROM api_scenarios")).one() == (None, None)
        conn.execute(text("DELETE FROM projects"))
        assert conn.scalar(text("SELECT count(*) FROM api_scenarios")) == 0
        assert conn.scalar(text("SELECT count(*) FROM api_scenario_runs")) == 0
        module.downgrade()
        assert set(inspect(conn).get_table_names()) == {"projects", "modules", "environments"}
    engine.dispose()
