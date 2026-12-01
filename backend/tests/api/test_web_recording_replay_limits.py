"""断点续录回放的输入全部来自请求体：单步等待/超时必须钳制，总时长必须有预算。"""

import asyncio
from types import SimpleNamespace

import pytest

from app.api.v1 import web_recordings as web_recordings_module
from app.api.v1.web_recordings import WebRecordingSession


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


def test_replay_single_step_clamps_timeouts_and_waits(monkeypatch):
    calls = []
    sleeps = []

    async def _fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(web_recordings_module, "asyncio", SimpleNamespace(sleep=_fake_sleep))

    class _Page:
        async def goto(self, url, **kwargs):
            calls.append(("goto", kwargs.get("timeout")))

        async def click(self, selector, **kwargs):
            calls.append(("click", kwargs.get("timeout")))

    session = _session(_Page())

    asyncio.run(session._replay_single_step("goto", {"url": "https://example.com", "timeout_ms": 10**12}))
    asyncio.run(session._replay_single_step("click", {"selector": "#submit", "timeout_ms": -5}))
    asyncio.run(session._replay_single_step("wait", {"ms": 10**10}))

    assert calls == [("goto", web_recordings_module._REPLAY_MAX_STEP_TIMEOUT_MS), ("click", 1_000)]
    # 单步等待值也受上限保护
    assert max(sleeps) == web_recordings_module._REPLAY_MAX_WAIT_MS / 1000


def test_replay_prefix_stops_when_total_budget_is_exhausted(monkeypatch):
    executed = []
    clock = iter([0.0, 0.0, 301.0, 301.0, 301.0, 301.0])

    async def _noop_sleep(_delay):
        return None

    monkeypatch.setattr(web_recordings_module, "asyncio", SimpleNamespace(sleep=_noop_sleep, timeout=asyncio.timeout))
    monkeypatch.setattr(web_recordings_module, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    class _Page:
        async def goto(self, url, **_kwargs):
            executed.append(url)

    session = _session(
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


def test_replay_budget_cancels_one_step_without_counting_it(monkeypatch):
    monkeypatch.setattr(web_recordings_module, "_REPLAY_TOTAL_BUDGET_S", 0.01)
    session = _session(object(), replay_steps=[{"action": "wait", "params": {"ms": 10_000}}])

    with pytest.raises(RuntimeError, match=r"续录第 1 步.*超出回放时间预算"):
        asyncio.run(session._replay_recorded_prefix())

    assert session.replayed_step_count == 0
