import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.v1.router import router
from app.api.v1.ws import ws_router
from app.api.v1.mock_server import router as mock_router
from app.api.v1.device_agents import ws_router as device_agents_ws_router
from app.device_stream.router import ws_router as scrcpy_ws_router
from app.device_stream.manager import scrcpy_manager
from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.core.logging import setup_logging
from app.core.metrics import enable_metrics_for
from app.core.migrations_check import verify_alembic_head_or_warn
from app.core.minio_client import ensure_bucket
from app.core.otel import init_tracer, shutdown_tracer
from app.core.rate_limit import limiter
from app.middleware.csrf import CSRFMiddleware
from app.middleware.trace import TraceMiddleware
from app.core.security import hash_password
from app.models.bootstrap import load_all_models
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)


async def _sync_local_outbox_loop(stop_event: asyncio.Event) -> None:
    """Retry local result delivery while the desktop backend is online."""
    from app.services.cloud_sync_client import sync_pending_outbox

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(sync_pending_outbox, batch_size=10)
        except Exception:
            logger.warning("Local result sync sweep failed", exc_info=True)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=20)
        except TimeoutError:
            pass


load_all_models()


async def _init_admin():
    """首次启动时创建默认管理员，并对用户名/邮箱保持幂等。"""
    if settings.APP_ENV == "production" and settings.FIRST_ADMIN_PASSWORD == "Admin@123456":
        logger.warning(
            "FIRST_ADMIN_PASSWORD is still the default value under APP_ENV=production; rotate it before exposing the service"
        )
    async with AsyncSessionLocal() as db:
        if settings.ATP_LOCAL_MODE and await db.scalar(select(func.count(User.id))):
            return
        admin_lookup = select(User).where(
            (User.username == settings.FIRST_ADMIN_USERNAME) | (User.email == settings.FIRST_ADMIN_EMAIL)
        )
        result = await db.execute(admin_lookup)
        if result.scalars().first() is None:
            admin = User(
                username=settings.FIRST_ADMIN_USERNAME,
                email=settings.FIRST_ADMIN_EMAIL,
                hashed_password=hash_password(settings.FIRST_ADMIN_PASSWORD),
                role=UserRole.admin,
            )
            db.add(admin)
            try:
                await db.commit()
            except IntegrityError:
                # Multiple API replicas can bootstrap concurrently. If another
                # replica won the insert, the existing identity is sufficient.
                await db.rollback()
                result = await db.execute(admin_lookup)
                if result.scalars().first() is None:
                    raise


async def _recover_orphaned_agent_sessions() -> None:
    """启动时收敛已无法继续的 Android Agent 会话：非终态、但设备租约已失效。

    这里只按租约判断，不按"多久没有新事件"判断。启动瞬间无法区分三种没有新事件的会话：
    被本次重启打断的、其他副本正在驱动的、以及已启动/已恢复后正等用户点"执行一轮"的。
    按事件静默时间收敛会把后两种正常会话判成失败并释放它们的设备租约。

    因此被本次重启打断、租约仍有效的会话不会在这里收敛：它保持 running，不会自动继续设备操作
    （循环只由显式的 run 请求驱动），由用户继续或取消；租约到期后在下一次启动时收敛。
    要在重启后立刻收敛这类会话，需要先能识别"循环正在进行"，再配合周期性对账。

    恢复失败（例如数据库尚未迁移到含 Agent 表的版本）只告警，不阻断启动。
    """
    from app.services.android_agent.coordinator import AgentCoordinator

    try:
        async with AsyncSessionLocal() as db:
            recovered = await AgentCoordinator().recover_orphaned_sessions(db, inactive_threshold_seconds=None)
            await db.commit()
    except Exception:
        logger.warning("Android Agent 会话恢复扫描失败，已跳过", exc_info=True)
        return
    if recovered:
        logger.warning("Android Agent 会话恢复：%d 个租约已失效的会话已收敛为待人工核查 %s", len(recovered), recovered)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    sync_stop_event = asyncio.Event()
    sync_task: asyncio.Task[None] | None = None
    node_stop_event = asyncio.Event()
    node_task: asyncio.Task[None] | None = None
    device_monitor_stop_event = asyncio.Event()
    device_monitor_task: asyncio.Task[None] | None = None
    if settings.ATP_LOCAL_MODE:
        from app.core.database import sync_engine
        from app.core.local_schema import ensure_local_schema
        from app.core.local_run_ids import install_local_run_id_allocator

        ensure_local_schema(sync_engine)
        install_local_run_id_allocator()
    else:
        verify_alembic_head_or_warn()
    init_tracer(settings.OTEL_SERVICE_NAME)

    # 默认只通过 Alembic 管理表结构；仅在显式允许时才执行兜底建表。
    if settings.APP_AUTO_CREATE_TABLES:
        from app.models.base import Base

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    # 启动时确保默认对象存储 bucket 可用，避免首次上传时才暴露配置问题。
    ensure_bucket()

    # 启动时执行业务初始化
    await _init_admin()
    if not getattr(settings, "ANDROID_AGENT_ENABLED", True):
        from app.services.android_agent.coordinator import AgentCoordinator

        async with AsyncSessionLocal() as db:
            await AgentCoordinator().pause_disabled_sessions(db)
            await db.commit()
    await _recover_orphaned_agent_sessions()
    if settings.ATP_LOCAL_MODE:
        from app.core.local_workspace import ensure_local_workspace
        from app.services.local_jobs import start_local_runner

        await ensure_local_workspace()
        start_local_runner()
        # 本地模式没有 Celery Beat：由后台巡检定期扫描 ADB、刷新设备状态并回收过期租约。
        from app.services.local_device_monitor import local_device_monitor_enabled, run_local_device_monitor

        if local_device_monitor_enabled():
            device_monitor_task = asyncio.create_task(run_local_device_monitor(device_monitor_stop_event))
        if settings.CLOUD_SYNC_ENABLED and settings.CLOUD_SYNC_URL and settings.CLOUD_SYNC_API_KEY:
            sync_task = asyncio.create_task(_sync_local_outbox_loop(sync_stop_event))
            from app.services.remote_node_agent import run_local_node_agent

            node_task = asyncio.create_task(run_local_node_agent(app, node_stop_event))
    from app.services.execution_dispatch import start_dispatcher, stop_dispatcher

    start_dispatcher()
    if settings.LEGACY_DEVICE_AGENT_ENABLED:
        try:
            from app.device_agents.adb_keeper import adb_keeper
            from app.device_agents.tunnel_hub import tunnel_hub

            tunnel_hub.set_keeper(adb_keeper)
            tunnel_hub.startup_reset()
            adb_keeper.configure(tunnel_hub.desired_ports)
            adb_keeper.start_in_loop()
        except Exception:
            logger.warning("Device agent tunnel hub startup failed", exc_info=True)
    try:
        yield
    finally:
        if device_monitor_task is not None:
            device_monitor_stop_event.set()
            device_monitor_task.cancel()
            await asyncio.gather(device_monitor_task, return_exceptions=True)
        if node_task is not None:
            node_stop_event.set()
            node_task.cancel()
            await asyncio.gather(node_task, return_exceptions=True)
        if sync_task is not None:
            sync_stop_event.set()
            sync_task.cancel()
            await asyncio.gather(sync_task, return_exceptions=True)
        # 先停止投递，再停止执行队列；异常关闭也走相同清理路径。
        stop_dispatcher()
        if settings.ATP_LOCAL_MODE:
            from app.services.local_jobs import stop_local_runner

            stop_local_runner()
        from app.api.v1.android_agent import shutdown_active_agent_tasks

        await shutdown_active_agent_tasks()
        from app.api.v1.web_recordings import close_all_recordings

        await close_all_recordings()
        if settings.ATP_LOCAL_MODE:
            # 本地模式下 Web 执行跑在 atp-local-jobs 线程的 worker loop 上，
            # 需回到同一 loop 关闭池化浏览器，避免退出后残留浏览器进程。
            try:
                from app.services.browser_pool import close_all_browsers
                from app.worker.async_runner import run_async

                await asyncio.get_running_loop().run_in_executor(None, run_async, close_all_browsers())
            except Exception:
                logger.warning("Browser pool shutdown failed", exc_info=True)
        if settings.LEGACY_DEVICE_AGENT_ENABLED:
            try:
                from app.device_agents.adb_keeper import adb_keeper
                from app.device_agents.tunnel_hub import tunnel_hub

                await tunnel_hub.shutdown()
                adb_keeper.stop()
            except Exception:
                logger.warning("Device agent tunnel hub shutdown failed", exc_info=True)
        try:
            scrcpy_manager.cleanup_all()
        except Exception:
            logger.warning("Scrcpy manager cleanup failed", exc_info=True)
        await engine.dispose()
        shutdown_tracer()


app = FastAPI(
    title="ATP - 自动化测试平台",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(CSRFMiddleware)
app.add_middleware(TraceMiddleware)

_LOCAL_UNSUPPORTED_WRITE_PREFIXES = (
    "/api/v1/plans/webhook",
    "/api/v1/device-mirror",
    "/api/v1/ios",
    "/api/v1/performance/nodes",
    "/api/v1/performance/resources",
    "/api/v1/ai-cases",
)


@app.middleware("http")
async def reject_unsupported_local_writes(request: Request, call_next):
    client_mode = request.headers.get("x-atp-client-mode", "").strip().lower()
    if client_mode and not request.url.path.startswith(("/api/v1/runtime", "/health", "/metrics")):
        expected_mode = "local" if settings.ATP_LOCAL_MODE else "server"
        allowed_modes = {"local"} if settings.ATP_LOCAL_MODE else {"server", "client"}
        if client_mode not in allowed_modes:
            return JSONResponse(
                status_code=409,
                content={
                    "detail": f"客户端模式 ({client_mode}) 与当前后端运行模式 ({expected_mode}) 不一致，请打开正确的访问入口。"
                },
            )

    if (
        settings.ATP_LOCAL_MODE
        and request.method not in {"GET", "HEAD", "OPTIONS"}
        and request.url.path.startswith(_LOCAL_UNSUPPORTED_WRITE_PREFIXES)
    ):
        return JSONResponse(status_code=409, content={"detail": "此功能尚未纳入 Windows 本地模式首版"})
    return await call_next(request)


# Starlette 后注册的中间件在更外层。CORS 必须最后注册，否则上面 409 与
# CSRF 的 403 短路响应不会带上 CORS 头，跨源页面只能看到浏览器报错。
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Prometheus 指标必须在 include_router 之前，确保 instrumentator 覆盖所有 endpoint
enable_metrics_for(app)

app.include_router(router)
app.include_router(ws_router)  # WebSocket 路由，路径以 /ws/ 开头
app.include_router(device_agents_ws_router)
app.include_router(mock_router)  # Mock 服务，路径以 /mock/ 开头
app.include_router(scrcpy_ws_router)  # Scrcpy WebSocket 视频流

# 必须在路由注册后调用，以便自动埋 server span（包含路径模板）。
# OTEL endpoint 未配置时不挂载 OTel ASGI 中间件，保持本地/CI 的 no-op 行为。
if settings.OTEL_EXPORTER_OTLP_ENDPOINT:
    FastAPIInstrumentor.instrument_app(app)


@app.get("/health")
async def health():
    return {"status": "ok"}


if settings.ATP_LOCAL_MODE:
    from app.core.package_paths import installation_root

    _local_frontend_dist = installation_root() / "frontend" / "dist"

    @app.get("/{path:path}", include_in_schema=False)
    async def local_frontend(path: str) -> FileResponse:
        if not _local_frontend_dist.is_dir() or path.startswith(("api/", "ws/", "mock/")):
            raise HTTPException(status_code=404)
        asset = (_local_frontend_dist / path).resolve()
        if not asset.is_relative_to(_local_frontend_dist.resolve()):
            raise HTTPException(status_code=404)
        if asset.is_file():
            return FileResponse(asset)
        if "." in Path(path).name:
            raise HTTPException(status_code=404)
        return FileResponse(_local_frontend_dist / "index.html")
