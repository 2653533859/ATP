"""旧场景文件只读预检、幂等导入，以及冲突时整批拒绝。"""

import json

import pytest
from sqlalchemy import func, select

from app.cli.import_api_scenarios import LegacyScenarioError, import_scenarios
from app.core.config import settings
from app.core.migrations_check import _warn_if_legacy_scenarios_present
from app.models.api_scenario import ApiScenario, ApiScenarioRun
from app.services.api_scenario_store import read_project_scenarios_snapshot
from tests.scenario_db import scenario_db_fixture as scenario_db_fixture


def _legacy(sid=42, **fields):
    return {
        "id": sid,
        "scenario_code": f"SCN-{sid:04d}",
        "name": "订单",
        "project_id": 1,
        "module_id": 5,
        "env_id": 3,
        "description": "旧版场景",
        "version": 7,
        "steps": [{"uid": "s", "url": "/orders", "body": {"tags": [1, "test"]}}],
        "step_count": 1,
        "created_at": "2026-12-01T10:00:00+00:00",
        "updated_at": "2026-12-05T10:00:00+00:00",
        "last_run_status": "passed",
        "last_run_duration_ms": 15,
        "last_run_at": "2026-12-05T10:00:00+00:00",
        **fields,
    }


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_startup_warns_without_changing_nonempty_legacy_data(tmp_path, caplog, monkeypatch):
    monkeypatch.setattr(type(settings), "LOCAL_DATA_PATH", property(lambda _: tmp_path))
    path = tmp_path / "api_scenarios.json"
    _warn_if_legacy_scenarios_present()
    assert not path.exists()
    path.write_bytes(b"\xef\xbb\xbf[\n ]")
    _warn_if_legacy_scenarios_present()
    assert not caplog.records
    _write(path, [_legacy(name="must-not-leak")])
    original = path.read_bytes()
    _warn_if_legacy_scenarios_present()
    assert "import_api_scenarios" in caplog.text and "must-not-leak" not in caplog.text
    assert path.read_bytes() == original


@pytest.mark.asyncio
async def test_preview_identical_replicas_apply_and_repeat(scenario_db, tmp_path):
    first = _write(tmp_path / "pod-a.json", [_legacy()])
    second = _write(tmp_path / "pod-b.json", [_legacy(), _legacy(99)])
    before = [file.read_bytes() for file in (first, second)]
    counts = await import_scenarios(scenario_db, [first, second])
    assert counts == {"unique": 2, "duplicates": 1, "existing": 0, "pending": 2}
    assert await read_project_scenarios_snapshot(scenario_db, 1) == []
    assert await import_scenarios(scenario_db, [first, second], apply=True) == counts
    await scenario_db.commit()
    assert await read_project_scenarios_snapshot(scenario_db, 1) == [_legacy(99), _legacy()]
    assert await import_scenarios(scenario_db, [first, second], apply=True) == {
        "unique": 2,
        "duplicates": 1,
        "existing": 2,
        "pending": 0,
    }
    assert await scenario_db.scalar(select(func.count()).select_from(ApiScenarioRun)) == 2
    assert [file.read_bytes() for file in (first, second)] == before
    next_scenario = ApiScenario(project_id=1, name="new", steps=[])
    scenario_db.add(next_scenario)
    await scenario_db.flush()
    assert next_scenario.id > 99


@pytest.mark.asyncio
@pytest.mark.parametrize("data", ["", "{bad", "null", "{}", "[1]", "[[]]", '[{"id":1}]'])
async def test_rejects_invalid_input_without_renaming_or_truncating(scenario_db, tmp_path, data):
    legacy = tmp_path / "api_scenarios.json"
    legacy.write_text(data, encoding="utf-8")
    with pytest.raises(LegacyScenarioError):
        await import_scenarios(scenario_db, [legacy], apply=True)
    assert legacy.read_text(encoding="utf-8") == data
    assert not legacy.with_suffix(".corrupted").exists()
    assert await read_project_scenarios_snapshot(scenario_db, 1) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"id": True},
        {"project_id": None},
        {"project_id": 101},
        {"version": 0},
        {"module_id": 6},
        {"env_id": 404},
        {"steps": [1]},
        {"step_count": 2},
        {"scenario_code": "WRONG"},
        {"last_run_at": None},
        {"last_run_duration_ms": -1},
        {"created_at": "invalid"},
        {"unexpected_field": "must-not-leak"},
    ],
)
async def test_invalid_reference_or_record_prevents_partial_import(scenario_db, tmp_path, change):
    file = _write(tmp_path / "mixed.json", [_legacy(11), _legacy(**change)])
    with pytest.raises(LegacyScenarioError) as exc:
        await import_scenarios(scenario_db, [file], apply=True)
    assert "must-not-leak" not in str(exc.value)
    assert await read_project_scenarios_snapshot(scenario_db, None) == []


@pytest.mark.asyncio
async def test_conflicting_files_and_existing_ids_reject_whole_batch(scenario_db, tmp_path):
    first = _write(tmp_path / "a.json", [_legacy()])
    conflict = _write(tmp_path / "b.json", [_legacy(11), _legacy(name="must-not-leak")])
    for apply in (False, True):
        with pytest.raises(LegacyScenarioError, match="42") as error:
            await import_scenarios(scenario_db, [first, conflict], apply=apply)
        assert "must-not-leak" not in str(error.value)
    assert await read_project_scenarios_snapshot(scenario_db, None) == []
    await import_scenarios(scenario_db, [first], apply=True)
    await scenario_db.commit()
    with pytest.raises(LegacyScenarioError, match="42"):
        await import_scenarios(scenario_db, [conflict], apply=True)
    assert await read_project_scenarios_snapshot(scenario_db, None) == [_legacy()]


@pytest.mark.asyncio
async def test_missing_source_is_an_error_but_empty_list_is_valid(scenario_db, tmp_path):
    path = tmp_path / "missing.json"
    with pytest.raises(LegacyScenarioError):
        await import_scenarios(scenario_db, [path], apply=True)
    assert not path.exists()
    _write(path, [])
    assert (await import_scenarios(scenario_db, [path], apply=True))["unique"] == 0
