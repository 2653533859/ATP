"""断点续录回放的输入全部来自请求体：单步等待/超时必须钳制，总时长必须有预算。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.v1 import web_recordings as web_recordings_module
from app.api.v1.web_recordings import WebRecordingSession
from atp_device_engine import web_recorder as desktop_recorder


def _session(page, **overrides) -> WebRecordingSession:
    params = dict(
        session_id="replay-limits",
        owner_id=1,
        start_url="https://example.com",
        viewport_width=1280,
        viewport_height=720,
        status="starting",
        page=page,
    )
    params.update(overrides)
    return WebRecordingSession(**params)


@pytest.fixture(params=[web_recordings_module, desktop_recorder], ids=["server", "desktop"])
def recorder(request):
    return request.param


def _make_session(recorder, page, **overrides):
    if recorder is desktop_recorder:
        return recorder.LocalWebRecordingSession(
            session_id="replay-limits", start_url="https://example.com", _page=page, **overrides
        )
    return _session(page, **overrides)


def test_stopping_untouched_resume_does_not_replace_the_breakpoint_with_automatic_assertions(recorder):
    session = _make_session(recorder, None, is_resuming=True, status="recording", auto_assert=True)
    session._capture_page_assertions = AsyncMock()
    asyncio.run(session.stop())
    session._capture_page_assertions.assert_not_awaited()
    assert not session.steps


def test_replay_single_step_clamps_timeouts_and_waits(monkeypatch, recorder):
    calls = []
    sleeps = []

    async def _fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(recorder, "asyncio", SimpleNamespace(sleep=_fake_sleep))

    class _Page:
        async def goto(self, url, **kwargs):
            calls.append(("goto", kwargs.get("timeout")))

        async def click(self, selector, **kwargs):
            calls.append(("click", kwargs.get("timeout")))

    session = _make_session(recorder, _Page())

    asyncio.run(session._replay_single_step("goto", {"url": "https://example.com", "timeout_ms": 10**12}))
    asyncio.run(session._replay_single_step("click", {"selector": "#submit", "timeout_ms": -5}))
    asyncio.run(session._replay_single_step("click", {"selector": "#submit", "timeout_ms": 20_000}))
    for ms in (0, 10_000, 18_000, 25_000, 10**10):
        asyncio.run(session._replay_single_step("wait", {"ms": ms}))

    assert calls == [("goto", 60_000), ("click", 1_000), ("click", 20_000)]
    assert sleeps == [0, 10, 18, 25, 60]


def test_replay_prefix_stops_when_total_budget_is_exhausted(monkeypatch, recorder):
    executed = []
    clock = iter([0.0, 0.0, 301.0, 301.0, 301.0, 301.0])

    async def _noop_sleep(_delay):
        return None

    monkeypatch.setattr(recorder, "asyncio", SimpleNamespace(sleep=_noop_sleep, timeout=asyncio.timeout))
    monkeypatch.setattr(recorder, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    class _Page:
        async def goto(self, url, **_kwargs):
            executed.append(url)

    session = _make_session(
        recorder,
        _Page(),
        replay_steps=[
            {"action": "goto", "params": {"url": "https://example.com/a"}},
            {"action": "goto", "params": {"url": "https://example.com/b"}},
        ],
    )

    with pytest.raises(RuntimeError, match=r"续录第 2 步.*超出回放时间预算"):
        asyncio.run(session._replay_recorded_prefix())

    # 预算耗尽后禁止在未还原的现场继续录制
    assert executed == ["https://example.com/a"]
    assert session.replayed_step_count == 1


def test_replay_budget_cancels_one_step_without_counting_it(monkeypatch, recorder):
    monkeypatch.setattr(recorder, "_REPLAY_TOTAL_BUDGET_S", 0.01)
    session = _make_session(recorder, object(), replay_steps=[{"action": "wait", "params": {"ms": 10_000}}])

    with pytest.raises(RuntimeError, match=r"续录第 1 步.*超出回放时间预算"):
        asyncio.run(session._replay_recorded_prefix())

    assert session.replayed_step_count == 0
