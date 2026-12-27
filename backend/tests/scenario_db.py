"""独立场景在本地测试中使用临时 SQLite，多个数据库会话共用同一个库。"""

from contextlib import asynccontextmanager

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.environment import Environment
from app.models.project import Module, Project


@asynccontextmanager
async def scenario_sessions(tmp_path):
    load_all_models()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'scenario.db'}")
    try:
        async with engine.begin() as conn:
            tables = [
                Base.metadata.tables[name]
                for name in ("projects", "modules", "environments", "test_cases", "api_scenarios", "api_scenario_runs")
            ]
            await conn.run_sync(Base.metadata.create_all, tables=tables)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions.begin() as db:
            db.add_all(Project(id=i, name=f"project-{i}", owner_id=1) for i in range(1, 11))
            db.add(Module(id=5, project_id=1, name="模块"))
            db.add(Module(id=6, project_id=2, name="其他项目模块"))
            db.add(Module(id=4, project_id=7, name="订单模块"))
            db.add(Environment(id=3, project_id=1, name="环境"))
        yield sessions
    finally:
        await engine.dispose()


@pytest_asyncio.fixture(name="scenario_db")
async def scenario_db_fixture(tmp_path):
    async with scenario_sessions(tmp_path) as sessions, sessions() as db:
        yield db
