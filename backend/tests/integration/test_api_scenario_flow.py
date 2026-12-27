"""真实 PostgreSQL 验证场景主键、并发编辑、版本化执行记录以及级联清理。"""

import asyncio

import pytest
from sqlalchemy import select

from app.models.api_scenario import ApiScenarioRun


@pytest.mark.integration
@pytest.mark.asyncio
async def test_scenario_concurrent_requests_share_state(async_client, auth_headers, unique_name, db_session):
    project = await async_client.post(
        "/api/v1/projects",
        headers=auth_headers,
        json={"name": unique_name, "project_code": f"IT-SCN-{unique_name}"},
    )
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    url = "/api/v1/api-scenarios"

    def payload(name, **fields):
        return {"project_id": pid, "name": name, "steps": [{"url": f"/{name}", "method": "GET"}], **fields}

    created = await asyncio.gather(
        *(async_client.post(url, headers=auth_headers, json=payload(f"flow-{i}")) for i in range(6))
    )
    assert all(response.status_code == 201 for response in created)
    ids = {response.json()["id"] for response in created}
    assert len(ids) == len(created)
    listing = await async_client.get(url, headers=auth_headers, params={"project_id": pid})
    assert {row["id"] for row in listing.json()} == ids

    sid = created[0].json()["id"]
    detail = f"{url}/{sid}"
    editors = await asyncio.gather(
        *(async_client.put(detail, headers=auth_headers, json=payload(name, version=1)) for name in ("A", "B"))
    )
    assert sorted(res.status_code for res in editors) == [200, 409]
    winner = next(res.json() for res in editors if res.status_code == 200)
    assert winner["version"] == 2

    def record(version, duration):
        return async_client.post(
            f"{detail}/record-run",
            headers=auth_headers,
            json={"version": version, "status": "passed", "duration_ms": duration},
        )

    stale = await record(1, 99)
    assert stale.status_code == 409
    assert (await async_client.get(detail, headers=auth_headers)).json() == winner
    runs = await asyncio.gather(record(2, 10), record(2, 20))
    assert all(res.status_code == 200 for res in runs)
    query = select(ApiScenarioRun.duration_ms).where(ApiScenarioRun.scenario_id == sid).order_by(ApiScenarioRun.id)
    durations = (await db_session.scalars(query)).all()
    assert sorted(durations) == [10, 20]
    current = (await async_client.get(detail, headers=auth_headers)).json()
    assert current["last_run_duration_ms"] == durations[-1] and current["version"] == 2

    updated = await async_client.put(detail, headers=auth_headers, json=payload("revision", version=2))
    assert updated.status_code == 200
    assert updated.json()["last_run_status"] is None
    assert (await async_client.get(detail, headers=auth_headers)).json()["last_run_at"] is None
    assert (await db_session.scalars(query)).all() == durations
    stale_delete = await async_client.delete(detail, headers=auth_headers, params={"version": 2})
    assert stale_delete.status_code == 409
    assert (await async_client.get(detail, headers=auth_headers)).json()["version"] == 3
    for key in ids:
        deleted = await async_client.delete(
            f"{url}/{key}", headers=auth_headers, params={"version": 3 if key == sid else 1}
        )
        assert deleted.status_code == 204
    assert (await db_session.scalars(query)).all() == []
    assert (await async_client.get(detail, headers=auth_headers)).status_code == 404
