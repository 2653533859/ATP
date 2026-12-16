"""P3.A iter3 healing 反馈端点测试：采纳/拒绝/幂等/边界。"""

import asyncio
import types

from fastapi import HTTPException

from app.api.v1.cases.runs import submit_healing_feedback
from app.models.bootstrap import load_all_models
from app.models.case import RunStatus, StepResult
from app.schemas.case import HealingFeedbackRequest

load_all_models()


class _FakeResult:
    def __init__(self, obj):
        self._obj = obj

    def scalar_one_or_none(self):
        return self._obj


class _FakeDB:
    def __init__(self, step):
        self._step = step
        self.commits = 0
        self.execute_calls = 0

    async def execute(self, _stmt):
        self.execute_calls += 1
        if self.execute_calls % 2:
            return _FakeResult(
                types.SimpleNamespace(
                    id=10,
                    case_id=20,
                    steps=[self._step] if self._step is not None else [],
                    result_summary={},
                )
            )
        return _FakeResult(self._step)

    async def get(self, model, _pk):
        if model.__name__ == "TestCase":
            return types.SimpleNamespace(module_id=30)
        if model.__name__ == "Module":
            return types.SimpleNamespace(project_id=40)
        return None

    async def commit(self):
        self.commits += 1


def _make_step(run_id=10, healing_status="done"):
    step = StepResult(id=1, run_id=run_id, step_index=0, name="s")
    step.status = RunStatus.failed
    step.healing_status = healing_status
    step.healing_suggestion = "try X"
    return step


def test_submit_feedback_adopted_writes_field():
    step = _make_step()
    db = _FakeDB(step)
    asyncio.run(
        submit_healing_feedback(run_id=10, step_id=1, body=HealingFeedbackRequest(action="adopted"), db=db, _=None)
    )
    assert step.healing_feedback == "adopted"
    assert step.healing_feedback_at is not None
    assert db.commits == 1


def test_submit_feedback_rejected_writes_field():
    step = _make_step()
    db = _FakeDB(step)
    asyncio.run(
        submit_healing_feedback(run_id=10, step_id=1, body=HealingFeedbackRequest(action="rejected"), db=db, _=None)
    )
    assert step.healing_feedback == "rejected"


def test_submit_feedback_404_when_step_missing():
    db = _FakeDB(None)
    try:
        asyncio.run(
            submit_healing_feedback(
                run_id=10, step_id=999, body=HealingFeedbackRequest(action="adopted"), db=db, _=None
            )
        )
    except HTTPException as exc:
        assert exc.status_code == 404
    else:
        raise AssertionError("expected 404")


def test_submit_feedback_400_when_healing_not_done():
    step = _make_step(healing_status="pending")
    db = _FakeDB(step)
    try:
        asyncio.run(
            submit_healing_feedback(run_id=10, step_id=1, body=HealingFeedbackRequest(action="adopted"), db=db, _=None)
        )
    except HTTPException as exc:
        assert exc.status_code == 400
    else:
        raise AssertionError("expected 400")


def test_submit_feedback_is_idempotent_overwrite():
    """重复提交覆盖最新值。"""
    step = _make_step()
    db = _FakeDB(step)
    asyncio.run(
        submit_healing_feedback(run_id=10, step_id=1, body=HealingFeedbackRequest(action="adopted"), db=db, _=None)
    )
    assert step.healing_feedback == "adopted"
    asyncio.run(
        submit_healing_feedback(run_id=10, step_id=1, body=HealingFeedbackRequest(action="rejected"), db=db, _=None)
    )
    assert step.healing_feedback == "rejected"
    assert db.commits == 2
