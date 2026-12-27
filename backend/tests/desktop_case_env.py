"""桌面直连回归共用 SQLite 测试库、实际 FastAPI 路由和登录用户。"""

import asyncio
from pathlib import Path

import httpx
import pytest_asyncio
from fastapi import FastAPI
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.cases import runs as cases_runs_api
from app.api.v1.desktop_clients import router as desktop_clients_router
from app.core.security import hash_password
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseStatus, CaseType, TestCase
from app.models.project import Module, Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject


@pytest_asyncio.fixture(name="web_dispatch_env")
async def desktop_env_fixture(monkeypatch, tmp_path: Path):
    load_all_models()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'web_dispatch.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async with sessions() as db:
        owner = User(
            username="web_owner",
            email="web_owner@example.com",
            hashed_password=hash_password("Pass123!"),
            role=UserRole.engineer,
            is_active=True,
        )
        db.add(owner)
        await db.flush()

        project = Project(name="Desktop Web Project", description="web", owner_id=owner.id)
        db.add(project)
        await db.flush()
        db.add(UserProject(project_id=project.id, user_id=owner.id, role=ProjectRole.editor))

        module = Module(name="Web Module", project_id=project.id)
        db.add(module)
        await db.flush()

        web_case = TestCase(
            name="Web 登录流",
            case_code="ATP-WEB-CLIENT-1",
            summary="desktop web lowcode",
            case_type=CaseType.web,
            status=CaseStatus.active,
            review_status="approved",
            automation_status="auto",
            module_id=module.id,
            creator_id=owner.id,
            owner_id=owner.id,
            config={
                "browser": "chromium",
                "headless": True,
                "steps": [
                    {"action": "goto", "name": "打开首页", "params": {"url": "https://example.test"}},
                    {"action": "assert_text", "name": "校验标题", "params": {"text": "欢迎回来"}},
                ],
            },
        )
        db.add(web_case)
        await db.commit()
        for obj in (owner, project, module, web_case):
            await db.refresh(obj)

    from app.core import minio_client, redis_client
    from app.services import notifier

    async def _no_run_event(*_args, **_kwargs):
        return None

    monkeypatch.setattr(redis_client, "publish_run_event", _no_run_event)
    monkeypatch.setattr(minio_client, "ensure_bucket", lambda: None)
    monkeypatch.setattr(minio_client, "upload_bytes", lambda *args, **kwargs: None)
    monkeypatch.setattr(minio_client, "presigned_url", lambda obj_name, **_kw: f"/api/v1/storage/media/{obj_name}")

    async def _no_email(_db, _pid):
        return False

    async def _no_notify(*_args, **_kwargs):
        return None

    monkeypatch.setattr(notifier, "email_html_report_enabled", _no_email)
    monkeypatch.setattr(notifier, "send_notifications", _no_notify)

    async def _override_get_db():
        async with sessions() as session:
            yield session

    def _override_user():
        return owner

    app = FastAPI()
    # 旧测试会在收集期间替换依赖模块。以每个路由绑定的函数对象为准。
    overrides = {"db": _override_get_db, "current_user": _override_user, "_": _override_user}
    for router in (desktop_clients_router, cases_runs_api.router):
        app.include_router(router, prefix="/api/v1")
        for route in router.routes:
            if isinstance(route, APIRoute):
                for dependency in route.dependant.dependencies:
                    override = overrides.get(dependency.name)
                    if override is not None:
                        app.dependency_overrides[dependency.call] = override

    yield {"app": app, "sessions": sessions, "owner": owner, "project": project, "web_case": web_case}
    await engine.dispose()


class SyncBridge(httpx.BaseTransport):
    """把同步桌面网关请求送到测试事件循环内的实际 API。"""

    def __init__(self, app):
        self.app = app
        self.loop = asyncio.get_running_loop()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        async def send():
            async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as ac:
                resp = await ac.request(
                    method=request.method,
                    url=str(request.url),
                    headers=dict(request.headers),
                    content=request.read(),
                )
                return httpx.Response(
                    status_code=resp.status_code,
                    headers=list(resp.headers.multi_items()),
                    content=resp.content,
                )

        return asyncio.run_coroutine_threadsafe(send(), self.loop).result(timeout=20.0)


@pytest_asyncio.fixture(name="queued_env")
async def queued_env_fixture(web_dispatch_env, tmp_path, monkeypatch):
    """使用真实的加密投递意图与 Worker 入口，仅替代 Celery、Redis 及分布式租约。"""
    import contextlib
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from app.core import database
    from app.models.execution_dispatch import ExecutionDispatch
    from app.services import execution_dispatch, web_run_control
    from app.worker import tasks

    async def noop(*args, **kwargs):
        pass

    env = web_dispatch_env
    engine = create_engine(f"sqlite:///{tmp_path / 'web_dispatch.db'}")
    monkeypatch.setattr(cases_runs_api, "notify_case_dispatch", lambda *_: None)
    monkeypatch.setattr(execution_dispatch, "_mode", lambda: "server")
    monkeypatch.setattr(execution_dispatch, "wake_dispatcher", lambda: None)
    monkeypatch.setattr(database, "sync_session_factory", sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(database, "AsyncSessionLocal", env["sessions"])
    monkeypatch.setattr(web_run_control, "is_cancel_requested", lambda *a: False)
    monkeypatch.setattr(tasks, "is_cancel_requested", lambda *a: False)
    monkeypatch.setattr(tasks, "_safe_publish_run_event", noop)
    monkeypatch.setattr(tasks, "_safe_invalidate_stats_cache", noop)
    monkeypatch.setattr(tasks, "execution_run_lease", lambda *a, **kw: contextlib.nullcontext(None))
    monkeypatch.setattr(tasks, "run_async", asyncio.run)

    async def consume(rid):
        async with env["sessions"]() as db:
            intent = await db.scalar(select(ExecutionDispatch).where(ExecutionDispatch.run_id == rid))
            assert intent, "未创建服务端投递意图"
            intent.status = "submitted"
            await db.commit()
            args = await db.run_sync(lambda session: execution_dispatch._prepare(session, intent))
            headers = {"atp_dispatch_id": intent.id, "atp_run_identity": intent.run_identity}

        def receive():
            # 有的独立测试只替换装饰器，保留 Worker 的 bind=True 原函数。
            if not hasattr(tasks.run_test_case, "push_request"):
                from types import SimpleNamespace

                delivery = SimpleNamespace(request=SimpleNamespace(id=intent.id, headers=headers))
                return tasks.run_test_case(delivery, *args)
            tasks.run_test_case.push_request(id=intent.id, headers=headers)
            try:
                tasks.run_test_case.run(*args)
            finally:
                tasks.run_test_case.pop_request()

        await asyncio.to_thread(receive)

    try:
        yield {**env, "consume": consume, "tasks": tasks}
    finally:
        engine.dispose()
