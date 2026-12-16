"""Hermes 草稿确认必须受项目边界和可执行类型约束。"""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.v1 import hermes
from app.models.case import TestCase, TestRun
from app.models.project import Module
from app.schemas.hermes import HermesDraftConfirmIn, HermesDraftIn


@pytest.mark.asyncio
async def test_record_draft_cannot_update_case_in_another_project(monkeypatch):
    now = datetime.now(timezone.utc)
    case = TestCase(id=201, module_id=10, config={"original": True})
    case.updated_at = now
    session = SimpleNamespace(
        drafts=[
            {
                "id": "record-1",
                "draft_type": "record",
                "status": "pending_confirmation",
                "payload": {"case_id": 201, "expected_updated_at": now.isoformat(), "config": {"changed": True}},
            }
        ]
    )

    class FakeDB:
        async def get(self, model, obj_id):
            if model is TestCase and obj_id == 201:
                return case
            if model is Module and obj_id == 10:
                return Module(id=10, project_id=2)
            return None

    commit = AsyncMock()
    monkeypatch.setattr(hermes, "assert_project_access", AsyncMock())
    monkeypatch.setattr(hermes, "_owned_session", AsyncMock(return_value=session))
    monkeypatch.setattr(hermes, "_commit_hermes_state", commit)

    with pytest.raises(HTTPException) as exc_info:
        await hermes.confirm_hermes_draft(
            1,
            HermesDraftConfirmIn(project_id=1, draft_id="record-1", confirmation="CONFIRM"),
            FakeDB(),
            SimpleNamespace(id=7),
        )

    assert exc_info.value.status_code == 404
    assert case.config == {"original": True}
    assert session.drafts[0]["status"] == "pending_confirmation"
    commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("draft_type", ["api", "regression", "android", "summary"])
async def test_unimplemented_draft_types_cannot_be_created_or_confirmed(monkeypatch, draft_type):
    session = SimpleNamespace(drafts=[])
    commit = AsyncMock()
    monkeypatch.setattr(hermes, "assert_project_access", AsyncMock())
    monkeypatch.setattr(hermes, "_owned_session", AsyncMock(return_value=session))
    monkeypatch.setattr(hermes, "_commit_hermes_state", commit)
    user = SimpleNamespace(id=7)

    with pytest.raises(HTTPException) as create_error:
        await hermes.create_hermes_draft(
            1, HermesDraftIn(project_id=1, draft_type=draft_type, payload={}), SimpleNamespace(), user
        )
    assert create_error.value.status_code == 422
    assert session.drafts == []

    session.drafts = [{"id": "old-draft", "draft_type": draft_type, "status": "pending_confirmation", "payload": {}}]
    with pytest.raises(HTTPException) as confirm_error:
        await hermes.confirm_hermes_draft(
            1,
            HermesDraftConfirmIn(project_id=1, draft_id="old-draft", confirmation="CONFIRM"),
            SimpleNamespace(),
            user,
        )
    assert confirm_error.value.status_code == 422
    assert session.drafts[0]["status"] == "pending_confirmation"
    commit.assert_not_awaited()


def test_hermes_draft_persists_normalized_payload():
    from app.api.v1 import hermes
    from app.schemas.hermes import HermesDraftIn, HermesDraftUpdateIn

    session_obj = SimpleNamespace(id=5, project_id=1, user_id=7, drafts=[])
    db = SimpleNamespace(commit=AsyncMock(), flush=AsyncMock())
    user = SimpleNamespace(id=7, role="admin")

    async def fake_access(*_a, **_kw):
        return None

    async def fake_owned(*_a, **_kw):
        return session_obj

    async def fake_commit(_db):
        return None

    hermes_orig = (hermes.assert_project_access, hermes._owned_session, hermes._commit_hermes_state)
    hermes.assert_project_access = fake_access
    hermes._owned_session = fake_owned
    hermes._commit_hermes_state = fake_commit
    try:
        created = asyncio.run(
            hermes.create_hermes_draft(
                session_id=5,
                body=HermesDraftIn(
                    project_id=1,
                    draft_type="summary",
                    payload={"title": "  日报  ", "summary": "  全部通过  "},
                ),
                db=db,
                user=user,
            )
        )
        assert created["payload"] == {"title": "  日报  ", "content": "全部通过"}
        assert session_obj.drafts[-1]["payload"] == {"title": "  日报  ", "content": "全部通过"}

        updated = asyncio.run(
            hermes.update_hermes_draft(
                session_id=5,
                draft_id=created["id"],
                body=HermesDraftUpdateIn(
                    project_id=1,
                    payload={"content": "  更新总结  "},
                ),
                db=db,
                user=user,
            )
        )
        assert updated["payload"] == {"title": "Hermes 测试总结", "content": "更新总结"}
    finally:
        hermes.assert_project_access, hermes._owned_session, hermes._commit_hermes_state = hermes_orig


@pytest.mark.asyncio
async def test_defect_draft_rejects_cross_project_run_idor_and_invalid_ids(monkeypatch):
    foreign_run = TestRun(id=301, case_id=201, triggered_by=7)
    foreign_case = TestCase(id=201, module_id=10, config={})
    session = SimpleNamespace(
        drafts=[
            {
                "id": "def-foreign",
                "draft_type": "defect",
                "status": "pending_confirmation",
                "payload": {"title": "Cross project bug", "run_id": 301},
            },
            {
                "id": "def-bad-id",
                "draft_type": "defect",
                "status": "pending_confirmation",
                "payload": {"title": "Bad id", "run_id": True},
            },
        ]
    )

    class FakeDB:
        def add(self, _item):
            pass

        async def flush(self):
            pass

        async def get(self, model, obj_id):
            if model is TestRun and obj_id == 301:
                return foreign_run
            if model is TestCase and obj_id == 201:
                return foreign_case
            if model is Module and obj_id == 10:
                return Module(id=10, project_id=999)
            return None

    commit = AsyncMock()
    monkeypatch.setattr(hermes, "assert_project_access", AsyncMock())
    monkeypatch.setattr(hermes, "_owned_session", AsyncMock(return_value=session))
    monkeypatch.setattr(hermes, "_commit_hermes_state", commit)

    with pytest.raises(HTTPException) as exc_idor:
        await hermes.confirm_hermes_draft(
            1,
            HermesDraftConfirmIn(project_id=1, draft_id="def-foreign", confirmation="CONFIRM"),
            FakeDB(),
            SimpleNamespace(id=7),
        )
    assert exc_idor.value.status_code == 404

    with pytest.raises(HTTPException) as exc_bool:
        await hermes.confirm_hermes_draft(
            1,
            HermesDraftConfirmIn(project_id=1, draft_id="def-bad-id", confirmation="CONFIRM"),
            FakeDB(),
            SimpleNamespace(id=7),
        )
    assert exc_bool.value.status_code == 422
    commit.assert_not_awaited()
