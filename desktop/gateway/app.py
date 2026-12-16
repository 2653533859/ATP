"""FastAPI local gateway for ATP-Desktop: local Scrcpy/ADB mirror + HTTPS control-plane reverse proxy."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AsyncExitStack, asynccontextmanager, closing, contextmanager, nullcontext
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from atp_device_engine import AdbDriver, LocalWebRecorderManager, ScrcpyStreamManager
from desktop.gateway.config import GatewayConfig, save_config, validate_server_url
from desktop.gateway.device_routes import register_device_routes
from desktop.gateway.dispatcher import DesktopDispatchWorker, run_worker_thread
from desktop.gateway.proxy import apply_upstream_response_headers, build_upstream_headers
from desktop.gateway.recording_routes import register_recording_routes
from desktop.gateway.scheduler import DesktopTaskScheduler
from desktop.gateway.scrcpy_routes import register_scrcpy_routes
from desktop.gateway.sync import DesktopDeviceSyncService

logger = logging.getLogger(__name__)
_ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class ClientConfigUpdateIn(BaseModel):
    server_url: str = Field(max_length=512)
    machine_name: str | None = Field(default=None, max_length=128)


def _is_loopback_host_header(host_header: str | None) -> bool:
    if not host_header:
        return True
    try:
        parsed = urlparse(f"http://{host_header.strip()}")
        _ = parsed.port
    except ValueError:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.path or parsed.params or parsed.query or parsed.fragment:
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in _ALLOWED_LOOPBACK_HOSTS


def _is_loopback_origin(origin_header: str | None) -> bool:
    if not origin_header:
        return True
    try:
        parsed = urlparse(origin_header.strip())
        _ = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https", "ws", "wss"}:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.path or parsed.params or parsed.query or parsed.fragment:
        return False
    return (parsed.hostname or "").lower() in _ALLOWED_LOOPBACK_HOSTS


def _has_valid_local_token(provided: str | None, expected_token: str) -> bool:
    if not expected_token:
        return True
    token = (provided or "").strip()
    return bool(token) and secrets.compare_digest(token, expected_token)


def _verify_local_token(request: Request, expected_token: str) -> None:
    if not _has_valid_local_token(request.headers.get("x-local-token"), expected_token):
        raise HTTPException(status_code=403, detail="local_token_invalid: 缺少或无效的 X-Local-Token")


async def _verify_ws_security(websocket: WebSocket, expected_token: str) -> bool:
    if not _is_loopback_host_header(websocket.headers.get("host")):
        await websocket.close(code=1008, reason="forbidden_host_header")
        return False
    if not _is_loopback_origin(websocket.headers.get("origin")):
        await websocket.close(code=1008, reason="forbidden_origin")
        return False
    provided = websocket.headers.get("x-local-token") or websocket.query_params.get("local_token")
    if not _has_valid_local_token(provided, expected_token):
        await websocket.close(code=1008, reason="local_token_invalid")
        return False
    return True


def _capture_client_auth_from_request(sync_service: DesktopDeviceSyncService, request: Request) -> None:
    sync_service.capture_request_auth(
        cookie_header=request.headers.get("cookie"),
        authorization=request.headers.get("authorization"),
    )


@contextmanager
def _gateway_lock(outbox_path: Path) -> Iterator[None]:
    # Reserve a separate SQLite file. A process exit releases the OS lock, and
    # the long-lived transaction never holds up normal writes to the outbox.
    lock_path = f"{outbox_path.resolve()}.gateway-lock"
    with closing(sqlite3.connect(lock_path, timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise RuntimeError("桌面网关已在使用此数据目录") from exc
        yield


def create_gateway_app(
    config: GatewayConfig,
    *,
    remote_transport: httpx.AsyncBaseTransport | None = None,
    adb_driver: AdbDriver | None = None,
    scrcpy_manager: ScrcpyStreamManager | None = None,
    web_recorder_manager: LocalWebRecorderManager | None = None,
    enable_background_loop: bool = True,
    on_ready: Callable[[], None] | None = None,
) -> FastAPI:
    """Create the ATP-Desktop local gateway ASGI application."""
    driver = adb_driver or AdbDriver(adb_binary=config.adb_path)
    stream_mgr = scrcpy_manager or ScrcpyStreamManager(
        adb_driver=driver,
        scrcpy_jar_path=config.scrcpy_server_path,
    )
    local_recorder = web_recorder_manager or LocalWebRecorderManager(
        browsers_path=config.playwright_browsers_path,
    )
    sync_service = DesktopDeviceSyncService(
        config,
        driver=driver,
        remote_transport=remote_transport,
        active_stream_serials_fn=getattr(stream_mgr, "active_serials", None),
    )
    dispatch_worker = DesktopDispatchWorker(sync_service)
    from desktop.gateway.agent import agent_loop

    task_scheduler = DesktopTaskScheduler(dispatch_worker)
    _background_tasks: set[asyncio.Task[Any]] = set()

    def _track_background_task(coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
        return task

    @asynccontextmanager
    async def _run_gateway():
        stop_event = asyncio.Event()
        background: list[asyncio.Task[None]] = []

        async def _sync_loop() -> None:
            while not stop_event.is_set():
                try:
                    info = await sync_service.sync_once()
                    cancel_ids = info.get("pending_cancel_job_ids")
                    if isinstance(cancel_ids, list) and cancel_ids:
                        dispatch_worker.trigger_cancel(cancel_ids)
                    if (
                        info.get("connected")
                        and info.get("authenticated")
                        and int(info.get("pending_outbox_count") or 0) > 0
                    ):
                        await run_worker_thread(dispatch_worker.flush_outbox_due)
                except Exception:
                    logger.warning("Gateway background sync iteration failed", exc_info=True)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=max(2.0, config.heartbeat_interval_sec))
                except TimeoutError:
                    pass

        if enable_background_loop:
            recovered = sync_service.outbox.recover_interrupted_schedules()
            if recovered:
                logger.warning("Queued failure reports for %s interrupted desktop schedules", recovered)
            background = [
                asyncio.create_task(_sync_loop()),
                asyncio.create_task(dispatch_worker.run_loop(stop_event)),
                asyncio.create_task(agent_loop(dispatch_worker, stop_event)),
                asyncio.create_task(task_scheduler.run_loop(stop_event)),
            ]
        try:
            if on_ready is not None:
                on_ready()
            yield
        finally:
            stop_event.set()
            dispatch_worker.request_shutdown()
            for task in background:
                task.cancel()
            await asyncio.gather(*background, return_exceptions=True)
            for task in list(_background_tasks):
                task.cancel()
            if _background_tasks:
                await asyncio.gather(*list(_background_tasks), return_exceptions=True)
            try:
                await sync_service.logout_cleanly()
            except Exception:
                pass
            try:
                await sync_service.close_remote_client()
            except Exception:
                pass
            try:
                await local_recorder.close_all()
            except Exception:
                pass
            dispatch_worker.close()
            stream_mgr.cleanup_all()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        lock = _gateway_lock(sync_service.outbox.db_path) if enable_background_loop else nullcontext()
        try:
            with lock:
                async with _run_gateway():
                    yield
        finally:
            sync_service.outbox.close()

    app = FastAPI(title="ATP-Desktop Local Gateway", version="1.0.0", lifespan=lifespan)
    app.state.gateway_config = config
    app.state.sync_service = sync_service
    app.state.dispatch_worker = dispatch_worker
    app.state.task_scheduler = task_scheduler
    app.state.scrcpy_manager = stream_mgr
    app.state.web_recorder_manager = local_recorder

    @app.middleware("http")
    async def _dns_rebinding_guard(request: Request, call_next):
        if not _is_loopback_host_header(request.headers.get("host")):
            return JSONResponse(status_code=403, content={"detail": "forbidden_host_header"})
        if not _is_loopback_origin(request.headers.get("origin")):
            return JSONResponse(status_code=403, content={"detail": "forbidden_origin"})
        if config.local_token and request.url.path.startswith(
            ("/api/v1/devices/", "/api/v1/ios-devices/", "/api/v1/client/devices/", "/api/v1/web-recordings")
        ):
            if not _has_valid_local_token(request.headers.get("x-local-token"), config.local_token):
                return JSONResponse(
                    status_code=403, content={"detail": "local_token_invalid: 缺少或无效的 X-Local-Token"}
                )
        return await call_next(request)

    async def _forward_http(
        request: Request,
        upstream_path: str,
        *,
        require_local_token: bool = True,
    ) -> Response:
        if require_local_token:
            _verify_local_token(request, config.local_token)
        if not config.server_url:
            raise HTTPException(
                status_code=503,
                detail="server_url_not_configured: 请先配置远程 ATP 服务端地址",
            )
        if not config.local_token or _has_valid_local_token(request.headers.get("x-local-token"), config.local_token):
            _capture_client_auth_from_request(sync_service, request)
        body = await request.body()
        query = request.url.query
        url = f"{upstream_path}?{query}" if query else upstream_path
        headers = build_upstream_headers(request)
        accept_header = (request.headers.get("accept") or "").lower()
        is_sse_request = "text/event-stream" in accept_header or upstream_path.endswith("/stream")
        req_timeout: float | httpx.Timeout = (
            httpx.Timeout(connect=15.0, read=300.0, write=60.0, pool=15.0) if is_sse_request else 60.0
        )

        async with AsyncExitStack() as exit_stack:
            client = await exit_stack.enter_async_context(sync_service.acquire_remote_client())
            try:
                upstream_req = client.build_request(
                    method=request.method,
                    url=url,
                    headers=headers,
                    content=body if body else None,
                    timeout=req_timeout,
                )
                upstream_resp = await client.send(upstream_req, stream=True)
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=502, detail=f"upstream_unreachable: 无法连接服务端 ({exc})") from exc
            exit_stack.push_async_callback(upstream_resp.aclose)

            set_cookies = upstream_resp.headers.get_list("set-cookie")
            if set_cookies:
                sync_service.capture_set_cookie_headers(set_cookies)
                sync_service.authenticated = True

            content_type = (upstream_resp.headers.get("content-type") or "").lower()
            if "text/event-stream" in content_type:
                # Hold both the upstream response stream and pooled client lease until Starlette finishes streaming.
                stream_stack = exit_stack.pop_all()

                async def _iter_sse() -> AsyncIterator[bytes]:
                    try:
                        async for chunk in upstream_resp.aiter_bytes():
                            if chunk:
                                yield chunk
                    finally:
                        await stream_stack.aclose()

                sse_resp = StreamingResponse(
                    _iter_sse(),
                    status_code=upstream_resp.status_code,
                    media_type=upstream_resp.headers.get("content-type"),
                )
                apply_upstream_response_headers(sse_resp, upstream_resp.headers.raw)
                return sse_resp

            try:
                content = await upstream_resp.aread()
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=502, detail=f"upstream_unreachable: 无法连接服务端 ({exc})") from exc

        if upstream_path == "/api/v1/auth/logout" and upstream_resp.status_code < 400:
            await sync_service.logout_cleanly()
        elif (
            upstream_path == "/api/v1/auth/login"
            and request.method == "POST"
            and 200 <= upstream_resp.status_code < 300
        ):
            sync_service.authenticated = True
            _track_background_task(sync_service.sync_once())

        if upstream_path == "/api/v1/devices" and request.method == "GET" and upstream_resp.status_code == 200:
            try:
                parsed = json.loads(content.decode("utf-8"))
                if isinstance(parsed, list):
                    sync_service.update_device_mappings(parsed)
            except Exception:
                pass

        resp = Response(
            content=content,
            status_code=upstream_resp.status_code,
            media_type=upstream_resp.headers.get("content-type"),
        )
        apply_upstream_response_headers(resp, upstream_resp.headers.raw)
        return resp

    @app.get("/api/v1/client/info")
    async def get_client_info(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        snapshot = sync_service.info_snapshot()
        snapshot["active_job_id"] = dispatch_worker.active_job_id
        snapshot["scheduled_task_count"] = len(task_scheduler.cached_tasks)
        return snapshot

    @app.get("/api/v1/client/config")
    async def get_client_config(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        return {
            "client_id": config.client_id,
            "machine_name": config.machine_name,
            "server_url": config.server_url,
            "adb_path": config.adb_path,
            "scrcpy_server_path": config.scrcpy_server_path,
        }

    @app.put("/api/v1/client/config")
    async def update_client_config(request: Request, body: ClientConfigUpdateIn) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        try:
            normalized_url = validate_server_url(body.server_url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        config.server_url = normalized_url
        if body.machine_name is not None and body.machine_name.strip():
            config.machine_name = body.machine_name.strip()
        save_config(config)
        sync_service._registered_serial_snapshot = None
        return await sync_service.sync_once()

    @app.post("/api/v1/client/sync-now")
    async def trigger_sync_now(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        return await sync_service.sync_once()

    @app.post("/api/v1/client/dispatch-poll")
    async def trigger_dispatch_poll(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        return await dispatch_worker.poll_and_execute_once()

    @app.post("/api/v1/client/tasks-sync")
    async def trigger_client_tasks_sync(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        tasks = await task_scheduler.sync_tasks()
        return {"count": len(tasks), "tasks": tasks}

    @app.post("/api/v1/client/outbox-flush")
    async def trigger_outbox_flush(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        flushed = await run_worker_thread(dispatch_worker.flush_outbox_due)
        return {"flushed": flushed, "pending_outbox_count": sync_service.outbox.pending_count()}

    @app.post("/api/v1/client/logout")
    async def logout_desktop_client(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        stream_mgr.cleanup_all()
        logged_out = await sync_service.logout_cleanly()
        return {"ok": True, "logged_out_remote": logged_out}

    register_device_routes(
        app, sync_service, dispatch_worker, stream_mgr, _forward_http, _capture_client_auth_from_request
    )
    register_scrcpy_routes(app, sync_service, stream_mgr, _forward_http, _verify_ws_security)

    @app.get("/health")
    async def gateway_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "mode": "client",
            "client_id": config.client_id,
            "server_url": config.server_url,
        }

    register_recording_routes(
        app, config, sync_service, local_recorder, _forward_http, _capture_client_auth_from_request
    )

    @app.api_route("/api/v1/{proxy_path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
    async def proxy_control_plane(request: Request, proxy_path: str) -> Response:
        raw_path_bytes = request.scope.get("raw_path")
        raw_path_str = (
            raw_path_bytes.decode("latin-1", errors="ignore").lower()
            if isinstance(raw_path_bytes, (bytes, bytearray))
            else ""
        )
        if (
            "%" in proxy_path
            or "\\" in proxy_path
            or "?" in proxy_path
            or "#" in proxy_path
            or any(seg in {".", ".."} for seg in proxy_path.split("/"))
            or any(token in raw_path_str for token in ("%25", "%2e", "%5c", "%3f", "%23"))
        ):
            raise HTTPException(status_code=400, detail="invalid_proxy_path")
        # Browser <img>/<video> tags cannot send custom X-Local-Token headers for read-only media URLs.
        is_media_read = request.method in {"GET", "HEAD"} and proxy_path.startswith("storage/media/")
        return await _forward_http(request, f"/api/v1/{proxy_path}", require_local_token=not is_media_read)

    @app.get("/{spa_path:path}")
    async def serve_spa(spa_path: str) -> Response:
        dist_dir = config.frontend_dist_dir
        if not dist_dir.is_dir():
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "frontend_dist_missing: 请先构建 frontend/dist 后启动桌面端",
                    "expected_path": str(dist_dir),
                },
            )
        base_resolved = dist_dir.resolve()
        rel = spa_path.lstrip("/")
        if rel:
            candidate = (base_resolved / rel).resolve()
            if candidate.is_relative_to(base_resolved) and candidate.is_file():
                return FileResponse(candidate)
        index_file = base_resolved / "index.html"
        if not index_file.is_file():
            raise HTTPException(status_code=404, detail="index.html not found in frontend dist")
        return FileResponse(index_file)

    return app
