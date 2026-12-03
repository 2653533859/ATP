"""Android Agent 模型循环接入 API 的回归测试（A22 控制面）。

只验证装配与门禁，不连接真实设备与模型：适配器、模型请求都由替身接管。
"""

from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.android_agent as agent_api
from app.models.android_agent import AndroidAgentEvent, AndroidAgentSession
from app.models.base import Base
from app.core.config import settings
from app.models.bootstrap import load_all_models
from app.models.device import Device, DeviceLease
from app.models.project import Project
from app.models.user import User
from app.services.android_agent.loop import AgentLoopError
from app.services.device_leases import acquire_device_lease, release_device_lease

load_all_models()


@pytest.fixture(autouse=True)
def _force_local_agent_run_mode(monkeypatch):
    """交互式 Android Agent 仅单机模式开放；仓库 .env 默认开启多节点。"""
    monkeypatch.setattr(settings, "ANDROID_MULTI_NODE_ENABLED", False)


async def _setup(tmp_path: Path):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'run_api.sqlite').as_posix()}", connect_args={"timeout": 5}
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _configure(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    tables = [
        Base.metadata.tables["users"],
        Base.metadata.tables["ai_llm_configs"],
        Base.metadata.tables["projects"],
        Device.__table__,
        DeviceLease.__table__,
        AndroidAgentSession.__table__,
        AndroidAgentEvent.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add(User(username="runner", email="runner@example.com", hashed_password="pw", role="admin"))
        await db.commit()
        db.add(Project(name="Run Project", description="Test", owner_id=1))
        await db.commit()
        db.add(Device(id=5, serial="run-5554", status="online"))
        await db.commit()
    return engine, factory


async def _session(factory, *, status_value: str = "running") -> int:
    async with factory() as db:
        session = AndroidAgentSession(
            project_id=1,
            device_id=5,
            created_by=1,
            title="搜索商品",
            goal="搜索商品并打开详情",
            expected_outcome="详情页可见",
            package_name="com.example.shop",
            status=status_value,
            controller="agent",
        )
        db.add(session)
        if status_value == "running":
            lease = await acquire_device_lease(db, 5, owner_id=1, owner_label="agent-test")
            session.lease_token = lease.lease_token
        await db.commit()
        return session.id


@pytest.mark.asyncio
async def test_run_endpoint_rejects_non_running_session(tmp_path: Path):
    engine, factory = await _setup(tmp_path)
    try:
        session_id = await _session(factory, status_value="created")
        async with factory() as db:
            user = await db.get(User, 1)
            with pytest.raises(HTTPException) as exc_info:
                await agent_api.run_agent_session_endpoint(
                    project_id=1, session_id=session_id, max_rounds=5, db=db, current_user=user
                )
            assert exc_info.value.status_code == 409
            assert "agent_loop_rejected" in exc_info.value.detail
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_run_endpoint_requires_vision_model(tmp_path: Path):
    engine, factory = await _setup(tmp_path)
    try:
        session_id = await _session(factory)
        async with factory() as db:
            user = await db.get(User, 1)
            with pytest.raises(HTTPException) as exc_info:
                await agent_api.run_agent_session_endpoint(
                    project_id=1, session_id=session_id, max_rounds=5, db=db, current_user=user
                )
            # 会话未绑定模型配置
            assert exc_info.value.status_code == 409
            assert "model_capability_missing" in exc_info.value.detail
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_run_endpoint_returns_loop_result(tmp_path: Path, monkeypatch):
    engine, factory = await _setup(tmp_path)
    try:
        session_id = await _session(factory)
        async with factory() as db:
            user = await db.get(User, 1)
            db.add(
                agent_api.AILLMConfig(
                    id=1,
                    name="vision-model",
                    provider="openai",
                    api_key_encrypted="cipher",
                    model_name="gpt-4o",
                    supports_vision=True,
                    enabled=True,
                )
            )
            await db.commit()
            session = await db.get(AndroidAgentSession, session_id)
            session.llm_config_id = 1
            # 已取得租约的设备正常显示为 busy，不能被误判为离线。
            device = await db.get(Device, 5)
            device.status = "busy"
            await db.commit()

        monkeypatch.setattr(agent_api, "decrypt", lambda _value: "plain-key")
        monkeypatch.setattr(agent_api, "_build_device_adapter", lambda device, package: object())

        captured: dict[str, object] = {}

        async def fake_loop(session_factory, sid, *, adapter, llm_request, values, max_rounds):
            captured.update({"session_id": sid, "values": values, "max_rounds": max_rounds})
            from app.services.android_agent.loop import LoopResult

            return LoopResult(status="needs_review", reason="cannot_progress", steps=1, model_calls=2, tokens=30)

        monkeypatch.setattr(agent_api, "run_agent_session", fake_loop)

        async with factory() as db:
            user = await db.get(User, 1)
            result = await agent_api.run_agent_session_endpoint(
                project_id=1, session_id=session_id, max_rounds=7, db=db, current_user=user
            )
            bg_task = agent_api._ACTIVE_AGENT_RUN_TASKS.get(session_id)
            if bg_task is not None:
                await bg_task
        assert result.status == "running"
        assert result.reason == "accepted"
        assert captured["session_id"] == session_id
        assert captured["max_rounds"] == 7
        assert session_id not in agent_api._ACTIVE_AGENT_RUN_TASKS
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_run_endpoint_rejects_duplicate_concurrent_launch_and_handles_bg_error(tmp_path: Path, monkeypatch):
    import asyncio as _asyncio

    engine, factory = await _setup(tmp_path)
    try:
        session_id = await _session(factory)
        async with factory() as db:
            db.add(
                agent_api.AILLMConfig(
                    id=1,
                    name="vision-model",
                    provider="openai",
                    api_key_encrypted="cipher",
                    model_name="gpt-4o",
                    supports_vision=True,
                    enabled=True,
                )
            )
            await db.commit()
            session = await db.get(AndroidAgentSession, session_id)
            session.llm_config_id = 1
            await db.commit()

        monkeypatch.setattr(agent_api, "decrypt", lambda _value: "plain-key")
        monkeypatch.setattr(agent_api, "_build_device_adapter", lambda device, package: object())

        gate = _asyncio.Event()

        async def slow_then_reject(*args, **kwargs):
            await gate.wait()
            raise AgentLoopError("lease_missing")

        monkeypatch.setattr(agent_api, "run_agent_session", slow_then_reject)

        async with factory() as db:
            user = await db.get(User, 1)
            accepted = await agent_api.run_agent_session_endpoint(
                project_id=1, session_id=session_id, max_rounds=5, db=db, current_user=user
            )
            assert accepted.status == "running"
            with pytest.raises(HTTPException) as exc_info:
                await agent_api.run_agent_session_endpoint(
                    project_id=1, session_id=session_id, max_rounds=5, db=db, current_user=user
                )
            assert exc_info.value.status_code == 409
            assert "agent_loop_rejected" in exc_info.value.detail
            bg_task = agent_api._ACTIVE_AGENT_RUN_TASKS.get(session_id)
            gate.set()
            if bg_task is not None:
                await bg_task
            assert session_id not in agent_api._ACTIVE_AGENT_RUN_TASKS
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_run_endpoint_rejects_lost_lease_before_connecting(tmp_path: Path, monkeypatch):
    engine, factory = await _setup(tmp_path)
    try:
        session_id = await _session(factory)
        async with factory() as db:
            session = await db.get(AndroidAgentSession, session_id)
            await release_device_lease(db, 5, session.lease_token)
            await db.commit()
            user = await db.get(User, 1)

            async def fake_model(*args):
                return object()

            monkeypatch.setattr(agent_api, "_build_llm_request", fake_model)
            monkeypatch.setattr(
                agent_api, "_build_device_adapter", lambda *args: pytest.fail("connected without lease")
            )
            with pytest.raises(HTTPException) as exc_info:
                await agent_api.run_agent_session_endpoint(
                    project_id=1, session_id=session_id, max_rounds=5, db=db, current_user=user
                )
            assert exc_info.value.status_code == 409
            assert "lease_lost" in exc_info.value.detail
    finally:
        await engine.dispose()
