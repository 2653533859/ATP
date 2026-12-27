import asyncio
from types import SimpleNamespace

import pytest

from app.api.v1 import api_contracts
from app.models.api_scenario import ApiScenario
from tests.scenario_db import scenario_db_fixture as scenario_db_fixture


class _DB:
    pass


def test_compare_api_contracts_checks_project_access(monkeypatch):
    calls = {}

    async def fake_access(db, user, project_id, role):
        calls.update(db=db, user=user, project_id=project_id, role=role)

    monkeypatch.setattr(api_contracts, "assert_project_access", fake_access)
    body = api_contracts.ApiContractCompareIn(baseline={"type": "object"}, current={"type": "object"})
    user = SimpleNamespace(id=9)

    result = asyncio.run(api_contracts.compare_api_contracts(7, body, _DB(), user))

    assert result["compatible"] is True
    assert calls["project_id"] == 7


@pytest.mark.asyncio
async def test_scenario_impact_snapshot_is_project_scoped_and_read_only(scenario_db):
    scenario_db.add_all(
        [
            ApiScenario(id=1, name="订单", project_id=7, steps=[{"method": "GET", "url": "/orders"}]),
            ApiScenario(id=2, name="其他项目", project_id=8, steps=[]),
        ]
    )
    await scenario_db.commit()
    rows = await api_contracts.read_project_scenarios_snapshot(scenario_db, 7)
    assert [row["id"] for row in rows] == [1]
    assert rows[0]["steps"] == [{"method": "GET", "url": "/orders"}]
    assert not scenario_db.dirty and not scenario_db.deleted and not scenario_db.new
