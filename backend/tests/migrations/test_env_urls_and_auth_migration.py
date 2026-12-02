"""Regression tests for Alembic revision 20261202_0096 (environment URLs & auto-auth)."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


MIGRATION_FILE = (
    Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261202_0096_add_environment_urls_and_auth.py"
)


def _load_migration():
    spec = spec_from_file_location("m_0096_env_urls_auth", MIGRATION_FILE)
    assert spec and spec.loader
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_env_urls_and_auth_migration_upgrade_and_downgrade(tmp_path):
    mod = _load_migration()
    assert mod.revision == "20261202_0096"
    assert mod.down_revision == "20261130_0095"

    engine = create_engine(f"sqlite:///{(tmp_path / 'env_0096.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE environments ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "name VARCHAR(64) NOT NULL, "
                "description TEXT, "
                "project_id INTEGER NOT NULL)"
            )
        )
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            insp = inspect(conn)
            cols = {col["name"] for col in insp.get_columns("environments")}
            assert {"base_url", "web_base_url", "auth_config", "auth_cache_encrypted", "auth_cache_updated_at"} <= cols

            mod.downgrade()
            insp_after = inspect(conn)
            cols_after = {col["name"] for col in insp_after.get_columns("environments")}
            assert not (
                {"base_url", "web_base_url", "auth_config", "auth_cache_encrypted", "auth_cache_updated_at"}
                & cols_after
            )
    engine.dispose()
