"""录制时插入断言和试跑步骤在服务端、桌面端应保持一致。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.v1.web_recordings import WebRecordingSession, _persist_terminal_recording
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


def test_browser_callbacks_do_not_record_trial_actions(recorder):
    session, page = recorder
    page.main_frame = SimpleNamespace(url="https://example.org/orders")

    async def click(*_args, **_kwargs):
        session._handle_navigation(page.main_frame)
        session._handle_binding(None, {"type": "click", "selector": "#save"})
        session._handle_binding(None, {"type": "input", "selector": "#user", "value": "private"})

    page.click.side_effect = click
    request = {"action": "click", "params": {"selector": "#save"}}
    assert asyncio.run(session.interact("trial_step", request))["ok"]
    assert session.steps == []
    session.trial_only = True
    asyncio.run(click())  # 延迟回调也不应写入试跑快照。
    assert session.steps == []
    session.trial_only = False
    asyncio.run(click())
    assert [step["action"] for step in session.steps] == ["goto", "click", "fill"]


def test_trial_wait_respects_full_editor_range(recorder, monkeypatch):
    session, _ = recorder
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    for ms in (100, 15_000, 30_000):
        request = {"action": "wait", "params": {"ms": ms}}
        assert asyncio.run(session.interact("trial_step", request))["ok"]
        sleep.assert_awaited_with(ms / 1000)
    invalid = {"action": "wait", "params": {"ms": 30_001}}
    assert not asyncio.run(session.interact("trial_step", invalid))["ok"]
    assert sleep.await_count == 3


def test_idle_cleanup_renews_for_trials_and_does_not_affect_recordings(recorder, monkeypatch):
    session, _ = recorder

    async def run():
        loop = asyncio.get_running_loop()
        original = loop.call_later
        expiry = []

        def capture_expiry(delay, callback, *args, **kwargs):
            if delay == 300:
                expiry.append(callback)
            return original(delay, callback, *args, **kwargs)

        monkeypatch.setattr(loop, "call_later", capture_expiry)
        session._renew_trial_timeout()
        assert session._trial_timer is None
        session.trial_only = True
        session._renew_trial_timeout()
        first = session._trial_timer
        assert first is not None
        request = {"action": "click", "params": {"selector": "#save"}}
        assert (await session.interact("trial_step", request))["ok"]
        assert first.cancelled()
        assert session._trial_timer is not None and not session._trial_timer.cancelled()
        await expiry[-1]()
        assert session.status == "stopped"
        assert session.finished_at is not None
        assert session._trial_timer is None
        assert not session.steps

    asyncio.run(run())


def test_trial_only_rejects_recording_interactions_and_skips_persistence(recorder):
    session, _ = recorder
    session.trial_only = True

    assertion = asyncio.run(session.interact("insert_assertion", {"kind": "assert_text", "value": "ok"}))
    click = asyncio.run(session.interact("click", {"x": 10, "y": 20}))
    assert assertion["ok"] is False
    assert click["ok"] is False
    assert session.steps == []

    if isinstance(session, WebRecordingSession):
        session.status = "stopped"
        db = SimpleNamespace(execute=AsyncMock(), add=lambda *_a, **_kw: None, commit=AsyncMock())
        snapshot = asyncio.run(_persist_terminal_recording(db, session, owner_id=1, force_record_upsert=True))
        assert snapshot["trial_only"] is True
        db.execute.assert_not_awaited()
        db.commit.assert_not_awaited()
