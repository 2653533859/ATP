"""Server startup lifespan and client-mode header verification tests."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app import main


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_enabled", [True, False])
async def test_server_lifespan_checks_alembic_without_local_queue(monkeypatch, agent_enabled):
    events = []
    monkeypatch.setattr(
        main,
        "settings",
        SimpleNamespace(
            OTEL_SERVICE_NAME="test",
            APP_AUTO_CREATE_TABLES=False,
            ANDROID_AGENT_ENABLED=agent_enabled,
        ),
    )
    monkeypatch.setattr(main, "setup_logging", lambda: None)
    monkeypatch.setattr(main, "verify_alembic_head_or_warn", lambda: events.append("alembic"))
    monkeypatch.setattr(main, "init_tracer", lambda _name: None)
    monkeypatch.setattr(main, "shutdown_tracer", lambda: None)
    monkeypatch.setattr(main, "ensure_bucket", lambda: None)
    monkeypatch.setattr(main, "_init_admin", AsyncMock())
    monkeypatch.setattr(main, "_recover_orphaned_agent_sessions", AsyncMock())
    close_pools = AsyncMock()
    monkeypatch.setattr(main, "close_loop_redis_pools", close_pools)
    monkeypatch.setattr(main, "engine", SimpleNamespace(dispose=AsyncMock()))
    from app.services.android_agent.coordinator import AgentCoordinator

    @asynccontextmanager
    async def fake_session():
        yield SimpleNamespace(commit=AsyncMock(side_effect=lambda: events.append("commit")))

    async def pause_sessions(_self, _db):
        events.append("pause_agent")

    monkeypatch.setattr(main, "AsyncSessionLocal", fake_session)
    monkeypatch.setattr(AgentCoordinator, "pause_disabled_sessions", pause_sessions)
    from app.api.v1 import android_agent, web_recordings

    monkeypatch.setattr(android_agent, "shutdown_active_agent_tasks", AsyncMock())
    monkeypatch.setattr(web_recordings, "close_all_recordings", AsyncMock())
    from app.services import execution_dispatch

    monkeypatch.setattr(execution_dispatch, "start_dispatcher", lambda: events.append("dispatch_start"))
    monkeypatch.setattr(execution_dispatch, "stop_dispatcher", lambda: None)

    async with main.lifespan(main.app):
        close_pools.assert_not_awaited()
        assert events == (
            ["alembic", "dispatch_start"] if agent_enabled else ["alembic", "pause_agent", "commit", "dispatch_start"]
        )
    close_pools.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_verify_client_mode_header_allows_server_and_client_but_rejects_legacy_local():
    async def next_response(_request):
        return "next"

    for mode in ("", "server", "client", "CLIENT"):
        req = SimpleNamespace(url=SimpleNamespace(path="/api/v1/projects"), headers={"x-atp-client-mode": mode})
        assert await main.verify_client_mode_header(req, next_response) == "next"

    legacy_req = SimpleNamespace(url=SimpleNamespace(path="/api/v1/projects"), headers={"x-atp-client-mode": "local"})
    resp = await main.verify_client_mode_header(legacy_req, next_response)
    assert resp.status_code == 409

    runtime_req = SimpleNamespace(url=SimpleNamespace(path="/api/v1/runtime"), headers={"x-atp-client-mode": "local"})
    assert await main.verify_client_mode_header(runtime_req, next_response) == "next"
