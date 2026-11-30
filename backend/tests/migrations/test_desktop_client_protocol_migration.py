"""Regression tests for Alembic revision 20261130_0095 (desktop client protocol)."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


MIGRATION_FILE = (
    Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261130_0095_add_desktop_client_protocol.py"
)


def _load_migration():
    spec = spec_from_file_location("m_0095_desktop_client", MIGRATION_FILE)
    assert spec and spec.loader
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_desktop_client_protocol_migration_upgrade_and_downgrade(tmp_path):
    mod = _load_migration()
    assert mod.revision == "20261130_0095"
    assert mod.down_revision == "20261127_0094"

    engine = create_engine(f"sqlite:///{(tmp_path / 'desktop_0095.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE projects (id INTEGER PRIMARY KEY)"))
        conn.execute(
            text(
                "CREATE TABLE devices ("
                "id INTEGER PRIMARY KEY, "
                "serial VARCHAR(128) NOT NULL, "
                "worker_id VARCHAR(128), "
                "worker_hostname VARCHAR(128)"
                ")"
            )
        )
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            insp = inspect(conn)
            for table in ("client_nodes", "client_dispatch_jobs", "client_idempotency_records"):
                assert insp.has_table(table)

            device_cols = {col["name"] for col in insp.get_columns("devices")}
            assert {"client_id", "owner_id", "connection_mode"} <= device_cols

            job_indexes = {idx["name"] for idx in insp.get_indexes("client_dispatch_jobs")}
            assert "ix_client_dispatch_jobs_client_status_id" in job_indexes

            mod.downgrade()
            insp_after = inspect(conn)
            for table in ("client_nodes", "client_dispatch_jobs", "client_idempotency_records"):
                assert not insp_after.has_table(table)

            device_cols_after = {col["name"] for col in insp_after.get_columns("devices")}
            assert not ({"client_id", "owner_id", "connection_mode"} & device_cols_after)
    engine.dispose()
