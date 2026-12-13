"""录制时插入断言和试跑步骤在服务端、桌面端应保持一致。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.v1.web_recordings import WebRecordingSession
from atp_device_engine.web_recorder import LocalWebRecordingSession


@pytest.fixture(params=["server", "desktop"])
def recorder(request):
    page = SimpleNamespace(click=AsyncMock(), fill=AsyncMock(), goto=AsyncMock())
    options = dict(session_id="studio", start_url="https://example.org", project_id=1, status="recording")
    if request.param == "server":
        session = WebRecordingSession(**options, owner_id=1, viewport_width=1280, viewport_height=720, page=page)
    else:
        session = LocalWebRecordingSession(**options, _page=page)
    return session, page


def test_insert_assertion_appends_only_valid_checks(recorder):
    session, _ = recorder

    def insert(kind, value):
        return asyncio.run(session.interact("insert_assertion", {"kind": kind, "value": value}))["ok"]

    assert insert("assert_text", "  已提交 ")
    assert not insert("assert_text", " ")
    assert not insert("assert_visible", "a" * 1025)
    assert not insert("click", "button")
    assert insert("assert_visible", "#order")
    assert [s["params"] for s in session.steps] == [{"text": "已提交"}, {"selector": "#order"}]
    session.status = "stopped"
    with pytest.raises(RuntimeError):
        insert("assert_text", "已完成")


def test_trial_is_not_a_recorded_action_and_clears_replay_flag(recorder):
    session, page = recorder

    def trial(action, **params):
        return asyncio.run(session.interact("trial_step", {"action": action, "params": params}))

    assert trial("click", selector="#save")["ok"]
    page.click.assert_awaited_once()
    assert not trial("goto", url="file:///invalid")["ok"]
    page.goto.assert_not_awaited()
    page.fill.side_effect = RuntimeError("secret-value")
    failure = trial("fill", selector="#input", value="secret-value")
    assert not failure["ok"]
    assert "secret-value" not in str(failure)
    assert not session._replaying_prefix
    assert session.steps == []
