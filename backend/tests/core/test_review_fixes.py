"""Regression tests for code-review fixes across core, API, and tunnel hub."""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.v1 import security
from app.api.v1.cases import crud as cases_crud
from app.core import rate_limit
from app.device_agents.tunnel_hub import TunnelHub
from app.worker import async_runner


def test_rate_limiter_enables_redis_fallback_and_swallow_errors():
    assert rate_limit.limiter._swallow_errors is True
    assert rate_limit.limiter._in_memory_fallback_enabled is True


def test_close_loop_redis_pools_disconnects_and_async_runner_cleans_up(monkeypatch):
    redis_client_path = Path(__file__).resolve().parents[2] / "app" / "core" / "redis_client.py"
    spec = importlib.util.spec_from_file_location("_real_redis_client_for_test", redis_client_path)
    assert spec is not None and spec.loader is not None
    real_redis_client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real_redis_client)
    monkeypatch.setitem(sys.modules, "app.core.redis_client", real_redis_client)

    disconnected: list[str] = []

    class _FakePool:
        def __init__(self, label: str) -> None:
            self.label = label

        async def disconnect(self) -> None:
            disconnected.append(self.label)

    async def _exercise_cleanup() -> None:
        loop = asyncio.get_running_loop()
        real_redis_client._loop_pools[loop] = {
            (2, 5.0): _FakePool("p1"),
            (3, 5.0): _FakePool("p2"),
        }
        await real_redis_client.close_loop_redis_pools()
        assert loop not in real_redis_client._loop_pools

    asyncio.run(_exercise_cleanup())
    assert disconnected == ["p1", "p2"]

    async def _thread_task() -> str:
        loop = asyncio.get_running_loop()
        real_redis_client._loop_pools[loop] = {
            (2, 5.0): _FakePool("thread-pool"),
        }
        return "done"

    assert async_runner._run_in_new_thread(_thread_task()) == "done"
    assert "thread-pool" in disconnected


def test_list_cases_response_default_is_none_and_fastapi_injects_header():
    sig = inspect.signature(cases_crud.list_cases)
    assert sig.parameters["response"].default is None

    class _FakeResult:
        def __init__(self, items):
            self._items = items

        def scalars(self):
            return self

        def all(self):
            return self._items

        def scalar_one(self):
            return len(self._items)

    class _FakeDB:
        async def execute(self, *_args, **_kwargs):
            return _FakeResult([])

    direct_result = asyncio.run(
        cases_crud.list_cases(
            project_id=None,
            db=_FakeDB(),
            user=SimpleNamespace(id=1, role=SimpleNamespace(value="admin"), is_superuser=True),
        )
    )
    assert direct_result == []

    # Verify FastAPI still injects a real Response onto list_cases itself
    from app.api.deps import get_current_user
    from app.core.database import get_db

    probe_app = FastAPI()
    probe_app.include_router(cases_crud.router, prefix="/api/v1")
    probe_app.dependency_overrides[get_db] = lambda: _FakeDB()
    probe_app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=1, role=SimpleNamespace(value="admin"), is_superuser=True
    )

    resp = TestClient(probe_app).get("/api/v1/cases")
    assert resp.status_code == 200
    assert resp.headers.get("X-Total-Count") == "0"


def test_mask_pii_rejects_multibyte_payload_over_1mb_utf8():
    # ~400k 3-byte Chinese chars is < 1M chars but ~1.2 MB UTF-8 bytes
    oversized_text = "中" * 400_000
    body = security.PiiMaskRequest(payload={"text": oversized_text})
    dummy_user = SimpleNamespace(id=1)

    try:
        asyncio.run(security.mask_pii_endpoint(body=body, _user=dummy_user))
    except HTTPException as exc:
        assert exc.status_code == 413
    else:
        raise AssertionError("expected 413 for >1MB UTF-8 payload")


def test_tunnel_hub_teardown_prunes_unlocked_registration_lock():
    async def _run() -> None:
        hub = TunnelHub()
        lock_idle = hub._registration_lock("agent-idle")
        lock_busy = hub._registration_lock("agent-busy")

        class _DummyWS:
            async def close(self) -> None:
                return None

        session_idle = SimpleNamespace(
            closed=False,
            name="agent-idle",
            agent_id=1,
            devices={},
            conns={},
            _probe_futures={},
            websocket=_DummyWS(),
        )

        async def _noop_shutdown() -> None:
            return None

        session_idle.shutdown_sender = _noop_shutdown
        hub._sessions["agent-idle"] = session_idle  # type: ignore[assignment]
        hub._persist_agent_offline = lambda _agent_id: None  # type: ignore[method-assign]
        hub._notify_keeper = lambda: None  # type: ignore[method-assign]

        assert "agent-idle" in hub._registration_locks
        assert lock_idle is not None
        await hub._teardown_session(session_idle, reason="test")  # type: ignore[arg-type]
        assert "agent-idle" not in hub._registration_locks

        # Busy lock must be preserved until unlocked
        session_busy = SimpleNamespace(
            closed=False,
            name="agent-busy",
            agent_id=2,
            devices={},
            conns={},
            _probe_futures={},
            websocket=_DummyWS(),
        )
        session_busy.shutdown_sender = _noop_shutdown
        hub._sessions["agent-busy"] = session_busy  # type: ignore[assignment]
        await lock_busy.acquire()
        try:
            await hub._teardown_session(session_busy, reason="test-busy")  # type: ignore[arg-type]
            assert hub._registration_locks.get("agent-busy") is lock_busy
        finally:
            lock_busy.release()

    asyncio.run(_run())
