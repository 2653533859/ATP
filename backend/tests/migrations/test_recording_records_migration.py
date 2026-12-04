"""录制历史与 Web 证据记录：Alembic 迁移与 SQLite 本地库升级测试。"""

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app.models import load_all_models

load_all_models()


def _load_migration():
    path = Path(__file__).resolve().parents[2] / "alembic/versions/20261113_0091_add_recording_records.py"
    spec = importlib.util.spec_from_file_location("recording_records_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_recording_records_upgrade_and_downgrade(tmp_path, monkeypatch):
    module = _load_migration()
    engine = create_engine(f"sqlite:///{(tmp_path / 'migration.sqlite').as_posix()}")
    with engine.begin() as connection:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))

        module.upgrade()
        inspector = inspect(connection)
        assert "recording_records" in inspector.get_table_names()
        columns = {column["name"] for column in inspector.get_columns("recording_records")}
        assert {
            "id",
            "project_id",
            "owner_id",
            "kind",
            "source",
            "session_id",
            "title",
            "target_url",
            "browser",
            "device_id",
            "device_serial",
            "case_id",
            "status",
            "steps",
            "asset_ids",
            "artifacts",
            "summary",
        } <= columns

        connection.execute(
            text(
                "INSERT INTO recording_records "
                "(project_id, kind, source, session_id, title, status, steps, asset_ids, artifacts, summary) "
                "VALUES (1, 'web', 'workbench', 'sess-1', '登录录制', 'draft', '[]', '[]', '{}', '{}')"
            )
        )
        assert connection.execute(text("SELECT COUNT(*) FROM recording_records")).scalar_one() == 1

        # 重复 upgrade 幂等
        module.upgrade()

        module.downgrade()
        assert "recording_records" not in inspect(connection).get_table_names()
