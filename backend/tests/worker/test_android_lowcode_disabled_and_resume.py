"""Android 低代码禁用步骤与断点续跑 (start_step_index) 回归测试。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.models.bootstrap import load_all_models
from app.models.case import RunStatus
from app.worker.executors import android_lowcode_executor

load_all_models()


class _FakeDb:
    def __init__(self) -> None:
        self.added: list[object] = []
        self.committed = 0

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def add_all(self, objs: list[object]) -> None:
        self.added.extend(objs)

    async def commit(self) -> None:
        self.committed += 1


class _FakeControl:
    device_id = 1
    device_serial = "emulator-5554"
    holds_lease = False
    heartbeats = 0

    def check_cancel(self) -> None:
        return None

    async def refresh(self, _db: object) -> None:
        return None

    def assert_write_allowed(self) -> None:
        return None


@pytest.mark.asyncio
async def test_android_lowcode_skips_disabled_and_prefix_steps(monkeypatch):
    executed_actions: list[tuple[str, dict]] = []

    def _fake_exec(serial: str, action: str, params: dict):
        executed_actions.append((action, dict(params)))
        return {"success": True, "data": {"ok": True}}

    monkeypatch.setattr(android_lowcode_executor, "_execute_step_sync", _fake_exec)
    monkeypatch.setattr(android_lowcode_executor, "_capture_android_text_artifact", AsyncMock(return_value=None))
    monkeypatch.setattr(android_lowcode_executor, "_safe_publish", AsyncMock())

    case = SimpleNamespace(
        id=101,
        project_id=1,
        module_id=None,
        config={
            "device_serial": "emulator-5554",
            "start_step_index": 1,
            "collect_device_artifacts": False,
            "steps": [
                {"action": "click", "name": "前置步骤", "params": {"text": "首页"}},
                {"action": "click", "name": "禁用步骤", "disabled": True, "params": {"text": "跳过我"}},
                {"action": "assert_text", "name": "校验首页", "params": {"text": "欢迎"}},
            ],
        },
    )
    run = SimpleNamespace(
        id=201,
        status=RunStatus.running,
        duration_ms=0,
        error_message=None,
        result_summary=None,
    )
    db = _FakeDb()

    await android_lowcode_executor._run_android_lowcode_steps(
        db=db,  # type: ignore[arg-type]
        run=run,  # type: ignore[arg-type]
        case=case,  # type: ignore[arg-type]
        extra_vars={},
        control=_FakeControl(),  # type: ignore[arg-type]
    )

    assert run.status == RunStatus.passed
    assert executed_actions == [("assert_text", {"text": "欢迎"})]
    step_statuses = [getattr(item, "status", None) for item in db.added]
    assert step_statuses == [RunStatus.skipped, RunStatus.skipped, RunStatus.passed]
    assert run.result_summary["execution_control"]["executed_steps"] == 1


@pytest.mark.asyncio
async def test_android_lowcode_all_disabled_steps_marks_warning(monkeypatch):
    monkeypatch.setattr(android_lowcode_executor, "_execute_step_sync", lambda *a, **kw: {"success": True})
    monkeypatch.setattr(android_lowcode_executor, "_safe_publish", AsyncMock())

    prepare = AsyncMock(return_value=(None, None))
    monkeypatch.setattr(android_lowcode_executor, "_prepare_android_run", prepare)
    collect = AsyncMock(return_value={})
    monkeypatch.setattr(android_lowcode_executor, "_collect_android_artifacts", collect)
    case = SimpleNamespace(
        id=102,
        project_id=1,
        module_id=None,
        config={
            "device_serial": "emulator-5554",
            "collect_device_artifacts": False,
            "steps": [
                {"action": "click", "name": "仅有的禁用步骤", "params": {"text": "登录", "disabled": True}},
            ],
        },
    )
    run = SimpleNamespace(
        id=202,
        status=RunStatus.running,
        duration_ms=0,
        error_message=None,
        result_summary=None,
    )
    db = _FakeDb()

    await android_lowcode_executor._run_android_lowcode_steps(
        db=db,  # type: ignore[arg-type]
        run=run,  # type: ignore[arg-type]
        case=case,  # type: ignore[arg-type]
        extra_vars={},
        control=_FakeControl(),  # type: ignore[arg-type]
    )

    assert run.status == RunStatus.skipped
    assert android_lowcode_executor._safe_publish.await_args.args[1]["status"] == "skipped"
    prepare.assert_not_awaited()
    collect.assert_not_awaited()
    events = [call.args[1] for call in android_lowcode_executor._safe_publish.await_args_list]
    assert [event["type"] for event in events] == ["step_result", "completed"]
    assert events[0]["step"]["status"] == "skipped"
    assert run.result_summary["warning"] == "all_steps_skipped"
    assert run.result_summary["execution_control"]["executed_steps"] == 0
