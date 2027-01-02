from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.core.config import Settings


def test_database_pool_settings_defaults_and_bounds() -> None:
    cfg = Settings(_env_file=None)
    assert cfg.POSTGRES_POOL_SIZE == 10
    assert cfg.POSTGRES_MAX_OVERFLOW == 20
    assert cfg.POSTGRES_SYNC_POOL_SIZE == 5
    assert cfg.POSTGRES_SYNC_MAX_OVERFLOW == 10
    assert cfg.POSTGRES_POOL_TIMEOUT_SECONDS == 30
    assert cfg.POSTGRES_POOL_RECYCLE_SECONDS == 1800

    valid_edge = Settings(
        _env_file=None,
        POSTGRES_POOL_SIZE=1,
        POSTGRES_MAX_OVERFLOW=0,
        POSTGRES_SYNC_POOL_SIZE=1,
        POSTGRES_SYNC_MAX_OVERFLOW=0,
        POSTGRES_POOL_TIMEOUT_SECONDS=1,
        POSTGRES_POOL_RECYCLE_SECONDS=60,
    )
    assert valid_edge.POSTGRES_MAX_OVERFLOW == 0
    assert valid_edge.POSTGRES_SYNC_MAX_OVERFLOW == 0


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("POSTGRES_POOL_SIZE", 0),
        ("POSTGRES_POOL_SIZE", 201),
        ("POSTGRES_MAX_OVERFLOW", -1),
        ("POSTGRES_MAX_OVERFLOW", 201),
        ("POSTGRES_SYNC_POOL_SIZE", 0),
        ("POSTGRES_SYNC_POOL_SIZE", 101),
        ("POSTGRES_SYNC_MAX_OVERFLOW", -1),
        ("POSTGRES_SYNC_MAX_OVERFLOW", 101),
        ("POSTGRES_POOL_TIMEOUT_SECONDS", 0),
        ("POSTGRES_POOL_TIMEOUT_SECONDS", 301),
        ("POSTGRES_POOL_RECYCLE_SECONDS", 59),
        ("POSTGRES_POOL_RECYCLE_SECONDS", 86401),
    ],
)
def test_database_pool_settings_reject_out_of_range(field_name: str, bad_value: int) -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, **{field_name: bad_value})


def test_database_engines_wire_pool_settings(repo_root: Path) -> None:
    db_path = repo_root / "backend" / "app" / "core" / "database.py"
    source = db_path.read_text(encoding="utf-8")
    for snippet in (
        "pool_size=settings.POSTGRES_POOL_SIZE",
        "max_overflow=settings.POSTGRES_MAX_OVERFLOW",
        "pool_size=settings.POSTGRES_SYNC_POOL_SIZE",
        "max_overflow=settings.POSTGRES_SYNC_MAX_OVERFLOW",
        "pool_timeout=settings.POSTGRES_POOL_TIMEOUT_SECONDS",
        "pool_recycle=settings.POSTGRES_POOL_RECYCLE_SECONDS",
    ):
        assert snippet in source

    # 独立加载真实模块，避免被其他测试注入的 app.core.database stub 干扰。
    spec = importlib.util.spec_from_file_location("_atp_database_pool_check", db_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        cfg = module.settings
        async_pool = module.engine.sync_engine.pool
        assert async_pool.size() == cfg.POSTGRES_POOL_SIZE
        assert async_pool._max_overflow == cfg.POSTGRES_MAX_OVERFLOW
        assert async_pool._timeout == cfg.POSTGRES_POOL_TIMEOUT_SECONDS
        assert async_pool._recycle == cfg.POSTGRES_POOL_RECYCLE_SECONDS
        assert async_pool._pre_ping is True

        sync_pool = module.sync_engine.pool
        assert sync_pool.size() == cfg.POSTGRES_SYNC_POOL_SIZE
        assert sync_pool._max_overflow == cfg.POSTGRES_SYNC_MAX_OVERFLOW
        assert sync_pool._timeout == cfg.POSTGRES_POOL_TIMEOUT_SECONDS
        assert sync_pool._recycle == cfg.POSTGRES_POOL_RECYCLE_SECONDS
        assert sync_pool._pre_ping is True
    finally:
        module.sync_engine.dispose()
        module.engine.sync_engine.dispose()
