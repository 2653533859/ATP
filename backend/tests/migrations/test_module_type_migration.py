"""modules.module_type Alembic 迁移与用例类型回填验证。"""

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app.models import load_all_models

load_all_models()


def _load_migration():
    path = Path(__file__).resolve().parents[2] / "alembic/versions/20261217_0100_add_module_type.py"
    spec = importlib.util.spec_from_file_location("module_type_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_module_type_migration_backfills_and_is_reversible(tmp_path, monkeypatch):
    module = _load_migration()
    engine = create_engine(f"sqlite:///{(tmp_path / 'module_type.sqlite').as_posix()}")

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE modules ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "name VARCHAR(128) NOT NULL, "
                "module_code VARCHAR(32), "
                "project_id INTEGER NOT NULL, "
                "parent_id INTEGER, "
                "sort_order INTEGER NOT NULL DEFAULT 0)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE test_cases ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "module_id INTEGER NOT NULL, "
                "case_type VARCHAR(32) NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO modules (id, name, project_id) VALUES "
                "(1, '登录接口', 1), "
                "(2, 'Web首页', 1), "
                "(3, 'App个人中心', 1), "
                "(4, '混合模块', 1), "
                "(5, '空模块', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO test_cases (module_id, case_type) VALUES "
                "(1, 'api'), (1, 'grpc'), "
                "(2, 'web'), "
                "(3, 'android'), (3, 'ios'), "
                "(4, 'api'), (4, 'web')"
            )
        )

        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.upgrade()

        cols = {c["name"] for c in inspect(connection).get_columns("modules")}
        idxs = {i["name"] for i in inspect(connection).get_indexes("modules")}
        assert "module_type" in cols
        assert "ix_modules_project_id_module_type" in idxs

        rows = dict(connection.execute(text("SELECT id, module_type FROM modules")).all())
        assert rows == {1: "api", 2: "web", 3: "app", 4: "general", 5: "general"}

        # 幂等重复升级不会覆盖后续数据或报错
        module.upgrade()

        module.downgrade()
        assert "module_type" not in {c["name"] for c in inspect(connection).get_columns("modules")}
        assert "ix_modules_project_id_module_type" not in {
            i["name"] for i in inspect(connection).get_indexes("modules")
        }


def test_module_type_migration_propagates_tree_hierarchy_and_handles_existing_column(tmp_path, monkeypatch):
    module = _load_migration()
    engine = create_engine(f"sqlite:///{(tmp_path / 'module_tree_mig.sqlite').as_posix()}")

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE modules ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "name VARCHAR(128) NOT NULL, "
                "module_code VARCHAR(32), "
                "module_type VARCHAR(16) NOT NULL DEFAULT 'general', "
                "project_id INTEGER NOT NULL, "
                "parent_id INTEGER, "
                "sort_order INTEGER NOT NULL DEFAULT 0)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE test_cases ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "module_id INTEGER NOT NULL, "
                "case_type VARCHAR(32) NOT NULL)"
            )
        )
        # Tree 1: empty parent (10) + web child (11) -> both should become 'web' and stay linked
        # Tree 2: empty parent (20) + api child (21) + web child (22) -> children keep domains and unlink from mixed parent
        connection.execute(
            text(
                "INSERT INTO modules (id, name, project_id, parent_id) VALUES "
                "(10, 'Web父目录', 1, NULL), "
                "(11, 'Web子目录', 1, 10), "
                "(20, '混合父目录', 1, NULL), "
                "(21, 'API子目录', 1, 20), "
                "(22, 'Web冲突子目录', 1, 20)"
            )
        )
        connection.execute(
            text("INSERT INTO test_cases (module_id, case_type) VALUES " "(11, 'web'), " "(21, 'api'), " "(22, 'web')")
        )

        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.upgrade()

        rows = {
            r[0]: (r[1], r[2]) for r in connection.execute(text("SELECT id, module_type, parent_id FROM modules")).all()
        }
        assert rows[10] == ("web", None)
        assert rows[11] == ("web", 10)
        assert rows[20] == ("general", None)
        assert rows[21] == ("api", None)
        assert rows[22] == ("web", None)
