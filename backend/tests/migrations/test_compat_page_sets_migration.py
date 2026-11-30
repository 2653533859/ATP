"""Regression tests for Alembic revision 20261127_0094 (compat_page_sets)."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


MIGRATION_FILE = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261127_0094_add_compat_page_sets.py"


def _load_migration():
    spec = spec_from_file_location("m_0094_compat", MIGRATION_FILE)
    assert spec and spec.loader
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_compat_page_sets_migration_upgrade_and_downgrade(tmp_path):
    mod = _load_migration()
    assert mod.revision == "20261127_0094"
    assert mod.down_revision == "20261126_0093"

    engine = create_engine(f"sqlite:///{(tmp_path / 'compat_0094.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE projects (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            insp = inspect(conn)
            for table in ("compat_page_sets", "compat_visual_runs", "compat_page_results"):
                assert insp.has_table(table)
            run_fks = {fk["referred_table"] for fk in insp.get_foreign_keys("compat_visual_runs")}
            assert "projects" in run_fks
            assert "compat_page_sets" in run_fks

            mod.downgrade()
            insp_after = inspect(conn)
            for table in ("compat_page_sets", "compat_visual_runs", "compat_page_results"):
                assert not insp_after.has_table(table)
    engine.dispose()
