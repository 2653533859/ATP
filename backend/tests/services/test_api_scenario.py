import pytest
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.models.case import CaseType, TestCase
from app.models.bootstrap import load_all_models
from app.api.v1.api_scenarios import _bind_source_cases
from tests.scenario_db import scenario_db_fixture as scenario_db_fixture

from app.services.api_scenario import ApiScenarioError, build_api_scenario_policy, step_dependencies

load_all_models()


def test_policy_defaults_keep_legacy_api_behavior():
    policy = build_api_scenario_policy({})
    assert policy.failure_strategy == "continue"
    assert policy.context_scope == "scenario"
    assert policy.session_lifecycle == "isolated"


def test_legacy_reuse_flag_maps_to_session_lifecycle():
    assert build_api_scenario_policy({"reuse_api_session": True}).session_lifecycle == "reuse"


@pytest.mark.parametrize("explicit,legacy", [("isolated", True), ("reuse", False), (" ISOLATED ", True)])
def test_explicit_session_lifecycle_overrides_legacy_flag(explicit, legacy):
    policy = build_api_scenario_policy({"reuse_api_session": legacy, "session_lifecycle": explicit})
    assert policy.session_lifecycle == explicit.strip().lower()


def test_legacy_reuse_must_be_an_explicit_boolean():
    assert build_api_scenario_policy({"reuse_api_session": "false"}).session_lifecycle == "isolated"


def test_step_dependencies_only_allow_previous_steps_and_deduplicate():
    assert step_dependencies({"depends_on": [0, "0", 1]}, 2) == [0, 1]
    with pytest.raises(ApiScenarioError, match="更早"):
        step_dependencies({"depends_on": [2]}, 2)


@pytest.mark.parametrize(
    "config",
    [
        {"failure_strategy": "unknown"},
        {"context_scope": "request"},
        {"session_lifecycle": "global"},
    ],
)
def test_policy_rejects_unknown_values(config):
    with pytest.raises(ApiScenarioError):
        build_api_scenario_policy(config)


def test_source_case_binding_captures_and_preserves_import_fingerprint():
    source = TestCase(id=11, module_id=4, case_type=CaseType.api, config={"method": "GET", "url": "/orders"})

    class _DB:
        async def execute(self, _statement):
            class _Result:
                def scalars(self):
                    return self

                def all(self):
                    return [source]

            return _Result()

    step = {"method": "GET", "url": "/orders", "sourceCaseId": 11}
    bound = asyncio.run(_bind_source_cases(_DB(), 7, [step]))
    fingerprint = bound[0]["sourceCaseFingerprint"]
    assert len(fingerprint) == 64
    assert "sourceCaseFingerprint" not in step

    source.config = {"method": "GET", "url": "/orders-v2"}
    rebound = asyncio.run(_bind_source_cases(_DB(), 7, bound, preserve_existing=True))
    assert rebound[0]["sourceCaseFingerprint"] == fingerprint

    fresh = asyncio.run(_bind_source_cases(_DB(), 7, bound))
    assert fresh[0]["sourceCaseFingerprint"] != fingerprint


@pytest.mark.asyncio
async def test_scenario_create_and_update_persist_source_binding(scenario_db, monkeypatch):
    import app.api.v1.api_scenarios as scenarios

    source = TestCase(
        id=11,
        module_id=4,
        case_type=CaseType.api,
        config={"method": "GET", "url": "/orders"},
        creator_id=1,
        name="订单",
        case_code="C-11",
        summary="查询订单",
    )
    scenario_db.add(source)
    await scenario_db.commit()
    monkeypatch.setattr(scenarios, "assert_project_access", AsyncMock())
    user = SimpleNamespace(id=1)
    body = scenarios.ApiScenarioSaveIn(
        project_id=7, name="订单场景", steps=[{"method": "GET", "url": "/orders", "sourceCaseId": 11}]
    )
    created = await scenarios.create_api_scenario(body, user, scenario_db)
    fingerprint = created["steps"][0]["sourceCaseFingerprint"]

    source.config = {"method": "GET", "url": "/orders-v2"}
    await scenario_db.commit()
    updated_body = scenarios.ApiScenarioSaveIn(project_id=7, name="订单场景", steps=created["steps"], version=1)
    updated = await scenarios.update_api_scenario(created["id"], updated_body, user, scenario_db)
    assert updated["steps"][0]["sourceCaseFingerprint"] == fingerprint
    rows = await scenarios.list_api_scenarios(7, None, None, user, scenario_db)
    assert rows[0]["steps"][0]["sourceCaseFingerprint"] == fingerprint
    assert rows[0]["stale_step_count"] == 1
