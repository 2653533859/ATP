"""Migration regression tests for 20261117_0092_add_device_worker_ownership."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest
from sqlalchemy import create_engine, inspect, text

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261117_0092_add_device_worker_ownership.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("m_0092_device_worker_ownership", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_migration_0092_metadata_and_downgrade_guard():
    module = _load_migration()
    assert module.revision == "20261117_0092"
    assert module.down_revision == "20261113_0091"

    source = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "uq_devices_worker_id_serial" in source
    assert "uq_devices_unclaimed_serial" in source
    assert "ix_devices_worker_id" in source
    assert "HAVING COUNT(*) > 1" in source


def test_migration_0092_upgrade_and_downgrade_rejects_duplicate_serials(tmp_path):
    """Execute 20261117_0092 upgrade & downgrade against real DB connection, verifying duplicate serial rejection."""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    module = _load_migration()
    engine = create_engine(f"sqlite:///{(tmp_path / 'alembic_0092.db').as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE devices ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "serial VARCHAR(128) NOT NULL, "
            "name VARCHAR(128), model VARCHAR(128), brand VARCHAR(64), "
            "os_version VARCHAR(32), sdk_version VARCHAR(16), resolution VARCHAR(32), "
            "status VARCHAR(7), ip_address VARCHAR(64), port INTEGER, description TEXT, "
            "last_seen_at DATETIME, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
            "CONSTRAINT uq_devices_serial UNIQUE (serial)"
            ")"
        )
        conn.exec_driver_sql(
            "INSERT INTO devices (serial, name, status, created_at, updated_at) "
            "VALUES ('emulator-5554', 'Phone A', 'online', '2026-11-17 00:00:00', '2026-11-17 00:00:00')"
        )
        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()

        # After upgrade, two workers can own the same serial
        conn.exec_driver_sql("UPDATE devices SET worker_id='win-a' WHERE id=1")
        conn.exec_driver_sql(
            "INSERT INTO devices (serial, worker_id, name, status, created_at, updated_at) "
            "VALUES ('emulator-5554', 'win-b', 'Phone B', 'online', '2026-11-17 00:00:00', '2026-11-17 00:00:00')"
        )

        # Downgrade must refuse while duplicate serials exist across workers
        with Operations.context(MigrationContext.configure(conn)):
            with pytest.raises(RuntimeError, match="无法降级 20261117_0092"):
                module.downgrade()

        # Once conflict is resolved manually, downgrade succeeds and restores unique serial
        conn.exec_driver_sql("DELETE FROM devices WHERE worker_id='win-b'")
        with Operations.context(MigrationContext.configure(conn)):
            module.downgrade()

        cols = {col["name"] for col in inspect(conn).get_columns("devices")}
        assert "worker_id" not in cols
        assert "worker_hostname" not in cols
        assert conn.execute(text("SELECT serial FROM devices")).fetchall() == [("emulator-5554",)]
    engine.dispose()
