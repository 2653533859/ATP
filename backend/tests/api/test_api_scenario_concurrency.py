"""不同实例的场景定义、乐观锁和运行结果必须使用同一事务数据源。"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import api_scenarios as routes
from app.core.config import settings
from app.models.user import UserRole
from tests.scenario_db import scenario_sessions


@pytest.fixture
def admin(tmp_path, monkeypatch):
    async def allow(*args):
        return None

    monkeypatch.setattr(routes, "assert_project_access", allow)
    monkeypatch.setattr(type(settings), "LOCAL_DATA_PATH", property(lambda _: tmp_path / "pod-a"))
    return SimpleNamespace(role=UserRole.admin, id=1)


def _save(name, version=None):
    return routes.ApiScenarioSaveIn(project_id=1, name=name, version=version, steps=[{"url": f"/{name}"}])


@pytest.mark.asyncio
async def test_creates_visible_from_every_replica_with_distinct_ids(tmp_path, monkeypatch, admin):
    async with scenario_sessions(tmp_path) as sessions:
        async with sessions() as first:
            a = await routes.create_api_scenario(_save("A"), admin, first)
        monkeypatch.setattr(type(settings), "LOCAL_DATA_PATH", property(lambda _: tmp_path / "pod-b"))
        async with sessions() as second:
            b = await routes.create_api_scenario(_save("B"), admin, second)
        async with sessions() as reader:
            rows = await routes.list_api_scenarios(1, None, None, admin, reader)
        assert a["id"] != b["id"]
        assert {s["name"] for s in rows} == {"A", "B"}
        assert not list(tmp_path.rglob("api_scenarios.json"))


@pytest.mark.asyncio
async def test_concurrent_creates_and_compare_and_swap_across_sessions(tmp_path, admin):
    async with scenario_sessions(tmp_path) as sessions:

        async def create(name):
            async with sessions() as db:
                return await routes.create_api_scenario(_save(name), admin, db)

        created = await asyncio.gather(*(create(f"flow-{i}") for i in range(8)))
        assert len({s["id"] for s in created}) == 8
        sid = created[0]["id"]

        async def edit(name):
            async with sessions() as db:
                try:
                    return await routes.update_api_scenario(sid, _save(name, 1), admin, db)
                except HTTPException as exc:
                    return exc.status_code

        results = await asyncio.gather(edit("A"), edit("B"))
        assert results.count(409) == 1
        winner = next(r for r in results if isinstance(r, dict))
        assert winner["version"] == 2
        async with sessions() as db:
            assert await routes.get_api_scenario(sid, admin, db) == winner
            await routes.delete_api_scenario(max(s["id"] for s in created), admin, db)
        replacement = await create("replacement")
        assert replacement["id"] > max(s["id"] for s in created)


@pytest.mark.asyncio
async def test_run_result_cannot_stamp_a_newer_definition(tmp_path, admin):
    async with scenario_sessions(tmp_path) as sessions:
        async with sessions() as db:
            created = await routes.create_api_scenario(_save("original"), admin, db)
            sid = created["id"]
            await routes.update_api_scenario(sid, _save("new", 1), admin, db)
        async with sessions() as db:
            with pytest.raises(HTTPException) as error:
                await routes.record_api_scenario_run(
                    sid, routes.ApiScenarioRunRecordIn(status="passed", version=1), admin, db
                )
            assert error.value.status_code == 409
        async with sessions() as db:
            current = await routes.get_api_scenario(sid, admin, db)
            assert current["name"] == "new" and current["last_run_status"] is None
