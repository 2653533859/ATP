"""FastAPI local gateway for ATP-Desktop: local Scrcpy/ADB mirror + HTTPS control-plane reverse proxy."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from atp_device_engine import (
    AdbDriver,
    IosWdaClient,
    ScrcpyStreamManager,
    capture_screenshot,
    inspect_ui_anchors,
    inspect_ui_hierarchy,
    inspect_ui_target,
    list_packages,
    send_keyevent,
    send_swipe,
    send_tap,
    send_text,
)
from desktop.gateway.config import GatewayConfig, save_config, validate_server_url
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.proxy import apply_upstream_response_headers, build_upstream_headers
from desktop.gateway.scheduler import DesktopTaskScheduler
from desktop.gateway.sync import DesktopDeviceSyncService

logger = logging.getLogger(__name__)

_ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class ClientConfigUpdateIn(BaseModel):
    server_url: str = Field(max_length=512)
    machine_name: str | None = Field(default=None, max_length=128)


class TapBodyIn(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)


class SwipeBodyIn(BaseModel):
    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(ge=0)
    y2: int = Field(ge=0)
    duration_ms: int = Field(default=300, ge=100, le=5000)


class KeyEventBodyIn(BaseModel):
    keycode: int | str


class TextBodyIn(BaseModel):
    text: str = Field(min_length=1, max_length=2048)


def _is_loopback_host_header(host_header: str | None) -> bool:
    if not host_header:
        return True
    parsed = urlparse(f"http://{host_header.strip()}")
    hostname = (parsed.hostname or "").lower()
    return hostname in _ALLOWED_LOOPBACK_HOSTS


def _verify_local_token(request: Request, expected_token: str) -> None:
    provided = (request.headers.get("x-local-token") or "").strip()
    if not provided or not secrets.compare_digest(provided, expected_token):
        raise HTTPException(status_code=403, detail="local_token_invalid: 缺少或无效的 X-Local-Token")


def _capture_client_auth_from_request(sync_service: DesktopDeviceSyncService, request: Request) -> None:
    sync_service.capture_request_auth(
        cookie_header=request.headers.get("cookie"),
        authorization=request.headers.get("authorization"),
    )


def _mjpeg_local_generator(driver: AdbDriver, serial: str, fps: float = 2.0):
    async def _gen():
        interval = 1.0 / max(0.5, min(fps, 10.0))
        failures = 0
        while True:
            captured = await asyncio.to_thread(capture_screenshot, driver, serial, max_width=720, fmt="jpeg")
            if captured is not None:
                data, media_type = captured
                failures = 0
                yield (
                    b"--frame\r\n"
                    + f"Content-Type: {media_type}\r\n".encode("ascii")
                    + f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
                    + data
                    + b"\r\n"
                )
            else:
                failures += 1
                if failures >= 5:
                    break
            await asyncio.sleep(interval)

    return _gen()


def create_gateway_app(
    config: GatewayConfig,
    *,
    remote_transport: httpx.AsyncBaseTransport | None = None,
    adb_driver: AdbDriver | None = None,
    scrcpy_manager: ScrcpyStreamManager | None = None,
    enable_background_loop: bool = True,
) -> FastAPI:
    """Create the ATP-Desktop local gateway ASGI application."""
    driver = adb_driver or AdbDriver(adb_binary=config.adb_path)
    stream_mgr = scrcpy_manager or ScrcpyStreamManager(
        adb_driver=driver,
        scrcpy_jar_path=config.scrcpy_server_path,
    )
    sync_service = DesktopDeviceSyncService(
        config,
        driver=driver,
        remote_transport=remote_transport,
    )
    dispatch_worker = DesktopDispatchWorker(sync_service)
    task_scheduler = DesktopTaskScheduler(dispatch_worker)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop_event = asyncio.Event()
        sync_task: asyncio.Task[None] | None = None
        dispatch_task: asyncio.Task[None] | None = None
        scheduler_task: asyncio.Task[None] | None = None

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
                        await asyncio.to_thread(dispatch_worker.flush_outbox_due)
                except Exception:
                    logger.warning("Gateway background sync iteration failed", exc_info=True)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=max(2.0, config.heartbeat_interval_sec))
                except TimeoutError:
                    pass

        if enable_background_loop:
            sync_task = asyncio.create_task(_sync_loop())
            dispatch_task = asyncio.create_task(dispatch_worker.run_loop(stop_event))
            scheduler_task = asyncio.create_task(task_scheduler.run_loop(stop_event))
        try:
            yield
        finally:
            stop_event.set()
            for bg_task in (sync_task, dispatch_task, scheduler_task):
                if bg_task is not None:
                    bg_task.cancel()
                    try:
                        await bg_task
                    except (asyncio.CancelledError, Exception):
                        pass
            try:
                await sync_service.logout_cleanly()
            except Exception:
                pass
            try:
                await sync_service.close_remote_client()
            except Exception:
                pass
            dispatch_worker.close()
            stream_mgr.cleanup_all()

    app = FastAPI(title="ATP-Desktop Local Gateway", version="1.0.0", lifespan=lifespan)
    app.state.gateway_config = config
    app.state.sync_service = sync_service
    app.state.dispatch_worker = dispatch_worker
    app.state.task_scheduler = task_scheduler
    app.state.scrcpy_manager = stream_mgr

    @app.middleware("http")
    async def _dns_rebinding_guard(request: Request, call_next):
        if not _is_loopback_host_header(request.headers.get("host")):
            return JSONResponse(status_code=403, content={"detail": "forbidden_host_header"})
        return await call_next(request)

    async def _forward_http(request: Request, upstream_path: str) -> Response:
        if not config.server_url:
            raise HTTPException(
                status_code=503,
                detail="server_url_not_configured: 请先配置远程 ATP 服务端地址",
            )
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

        async with sync_service.acquire_remote_client() as client:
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

            set_cookies = upstream_resp.headers.get_list("set-cookie")
            if set_cookies:
                sync_service.capture_set_cookie_headers(set_cookies)
                sync_service.authenticated = True

            content_type = (upstream_resp.headers.get("content-type") or "").lower()
            if "text/event-stream" in content_type:

                async def _iter_sse() -> AsyncIterator[bytes]:
                    try:
                        async for chunk in upstream_resp.aiter_bytes():
                            if chunk:
                                yield chunk
                    finally:
                        await upstream_resp.aclose()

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
            finally:
                await upstream_resp.aclose()

        if upstream_path == "/api/v1/auth/logout" and upstream_resp.status_code < 400:
            await sync_service.logout_cleanly()
        elif upstream_path == "/api/v1/auth/login" and upstream_resp.status_code < 400:
            sync_service.authenticated = True
            asyncio.create_task(sync_service.sync_once())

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
        _capture_client_auth_from_request(sync_service, request)
        snapshot = sync_service.info_snapshot()
        snapshot["active_job_id"] = dispatch_worker.active_job_id
        snapshot["scheduled_task_count"] = len(task_scheduler.cached_tasks)
        return snapshot

    @app.get("/api/v1/client/config")
    async def get_client_config() -> dict[str, Any]:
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
        flushed = await asyncio.to_thread(dispatch_worker.flush_outbox_due)
        return {"flushed": flushed, "pending_outbox_count": sync_service.outbox.pending_count()}

    @app.post("/api/v1/client/logout")
    async def logout_desktop_client(request: Request) -> dict[str, Any]:
        _verify_local_token(request, config.local_token)
        _capture_client_auth_from_request(sync_service, request)
        stream_mgr.cleanup_all()
        logged_out = await sync_service.logout_cleanly()
        return {"ok": True, "logged_out_remote": logged_out}

    @app.get("/api/v1/ios-devices/{udid}/screenshot")
    async def local_ios_wda_screenshot(request: Request, udid: str) -> Response:
        if udid not in sync_service.local_ios_udids:
            return await _forward_http(request, request.url.path)
        port = sync_service.ios_wda_ports.get(udid, 8100)
        wda = IosWdaClient(f"http://127.0.0.1:{port}", timeout=8.0)
        try:
            png_bytes = await asyncio.to_thread(wda.screenshot)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"本地 WDA 截图失败: {exc}") from exc
        return Response(content=png_bytes, media_type="image/png", headers={"X-ATP-Transport": "desktop_ios_usb_local"})

    @app.get("/api/v1/devices/{device_id}/screenshot")
    async def local_or_proxy_screenshot(
        request: Request,
        device_id: int,
        max_width: int | None = Query(default=None, ge=120, le=2160),
        fmt: str = Query(default="png", pattern="^(png|jpeg)$"),
    ) -> Response:
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        captured = await asyncio.to_thread(capture_screenshot, driver, local_serial, max_width=max_width, fmt=fmt)
        if captured is None:
            raise HTTPException(status_code=503, detail="本地 USB 设备截图失败，请检查 ADB 连接")
        data, media_type = captured
        return Response(content=data, media_type=media_type, headers={"X-ATP-Transport": "desktop_usb_local"})

    @app.get("/api/v1/devices/{device_id}/screen")
    async def local_or_proxy_mjpeg(
        request: Request,
        device_id: int,
        fps: float = Query(default=2.0, ge=0.5, le=10.0),
    ):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        return StreamingResponse(
            _mjpeg_local_generator(driver, local_serial, fps=fps),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"X-ATP-Transport": "desktop_usb_local"},
        )

    @app.post("/api/v1/devices/{device_id}/tap")
    async def local_or_proxy_tap(request: Request, device_id: int, body: TapBodyIn):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        ok = await asyncio.to_thread(send_tap, driver, local_serial, body.x, body.y)
        if not ok:
            raise HTTPException(status_code=503, detail="本地 USB 点击失败")
        return {"success": True, "transport": "desktop_usb_local"}

    @app.post("/api/v1/devices/{device_id}/swipe")
    async def local_or_proxy_swipe(request: Request, device_id: int, body: SwipeBodyIn):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        ok = await asyncio.to_thread(
            send_swipe,
            driver,
            local_serial,
            body.x1,
            body.y1,
            body.x2,
            body.y2,
            duration_ms=body.duration_ms,
        )
        if not ok:
            raise HTTPException(status_code=503, detail="本地 USB 滑动失败")
        return {"success": True, "transport": "desktop_usb_local"}

    @app.post("/api/v1/devices/{device_id}/keyevent")
    async def local_or_proxy_keyevent(request: Request, device_id: int, body: KeyEventBodyIn):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        ok = await asyncio.to_thread(send_keyevent, driver, local_serial, body.keycode)
        if not ok:
            raise HTTPException(status_code=503, detail="本地 USB 按键失败")
        return {"success": True, "keycode": str(body.keycode), "transport": "desktop_usb_local"}

    @app.post("/api/v1/devices/{device_id}/text")
    async def local_or_proxy_text(request: Request, device_id: int, body: TextBodyIn):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        ok = await asyncio.to_thread(send_text, driver, local_serial, body.text)
        if not ok:
            raise HTTPException(status_code=503, detail="本地 USB 文本输入失败")
        return {"success": True, "transport": "desktop_usb_local"}

    @app.get("/api/v1/devices/{device_id}/ui-target")
    async def local_or_proxy_ui_target(
        request: Request,
        device_id: int,
        x: int = Query(..., ge=0),
        y: int = Query(..., ge=0),
        include_fallback_bounds: bool = Query(default=False),
    ):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        return await asyncio.to_thread(
            inspect_ui_target,
            driver,
            local_serial,
            x,
            y,
            include_fallback_bounds=include_fallback_bounds,
        )

    @app.get("/api/v1/devices/{device_id}/ui-anchors")
    async def local_or_proxy_ui_anchors(request: Request, device_id: int):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        return await asyncio.to_thread(inspect_ui_anchors, driver, local_serial)

    @app.get("/api/v1/devices/{device_id}/ui-hierarchy")
    async def local_or_proxy_ui_hierarchy(request: Request, device_id: int):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        return await asyncio.to_thread(inspect_ui_hierarchy, driver, local_serial)

    @app.get("/api/v1/client/devices/{serial}/packages")
    async def local_device_packages(serial: str, include_system: bool = Query(default=False)):
        local_serial = sync_service.resolve_local_serial(serial=serial)
        if not local_serial:
            raise HTTPException(status_code=404, detail="未在当前桌面端发现该本地 USB 设备")
        result = await asyncio.to_thread(list_packages, driver, local_serial, include_system=include_system)
        if result is None:
            raise HTTPException(status_code=503, detail="读取本地设备包名失败")
        return result

    async def _run_local_scrcpy_ws(
        websocket: WebSocket,
        *,
        serial: str,
        device_id: int | None,
        reconnect: bool,
    ) -> None:
        await websocket.accept()
        loop = asyncio.get_running_loop()
        stream = None
        try:
            stream = await loop.run_in_executor(
                None,
                lambda: stream_mgr.create_client_stream(serial, force_restart=reconnect),
            )
            dev_info = stream.dev_info
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "metadata",
                        "device_id": device_id,
                        "serial": serial,
                        "client_id": config.client_id,
                        "transport": "desktop_usb_local",
                        "width": int(getattr(dev_info, "screen_width", 0) or 0),
                        "height": int(getattr(dev_info, "screen_height", 0) or 0),
                        "device_name": str(getattr(dev_info, "device_name", "") or ""),
                    },
                    ensure_ascii=False,
                )
            )

            async def _send_video_loop() -> None:
                while True:
                    chunk = await loop.run_in_executor(None, stream.get_chunk, 1.0)
                    if chunk is None:
                        break
                    if chunk:
                        await websocket.send_bytes(chunk)

            async def _recv_control_loop() -> None:
                while True:
                    raw_text = await websocket.receive_text()
                    try:
                        cmd = json.loads(raw_text)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(cmd, dict):
                        continue
                    cmd_type = cmd.get("type")
                    if cmd_type == "touch":
                        stream_mgr.send_touch_event(
                            serial,
                            int(cmd.get("action", 0)),
                            int(cmd.get("x", 0)),
                            int(cmd.get("y", 0)),
                            cmd.get("w"),
                            cmd.get("h"),
                        )
                    elif cmd_type == "key":
                        await loop.run_in_executor(None, stream_mgr.send_key_event, serial, int(cmd.get("keycode", 0)))
                    elif cmd_type == "text":
                        await loop.run_in_executor(None, stream_mgr.send_text_event, serial, str(cmd.get("text", "")))

            send_task = asyncio.create_task(_send_video_loop())
            recv_task = asyncio.create_task(_recv_control_loop())
            done, pending = await asyncio.wait([send_task, recv_task], return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    raise exc
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.warning("Desktop local Scrcpy WS error (%s): %s", serial, exc)
            try:
                await websocket.send_text(
                    json.dumps(
                        {"type": "error", "code": "scrcpy_local_failed", "message": str(exc)}, ensure_ascii=False
                    )
                )
            except Exception:
                pass
            try:
                await websocket.close(code=4008)
            except Exception:
                pass
        finally:
            if stream is not None:
                stream.close()

    @app.websocket("/ws/scrcpy/devices/{device_id}")
    async def scrcpy_ws_by_device_id(
        websocket: WebSocket,
        device_id: int,
        reconnect: bool = Query(default=False),
    ) -> None:
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            await websocket.accept()
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "code": "device_not_local",
                        "message": "该设备未插在本机桌面端，请使用截图轮询或在其所属桌面端操作",
                    },
                    ensure_ascii=False,
                )
            )
            await websocket.close(code=4009, reason="device_not_local")
            return
        await _run_local_scrcpy_ws(websocket, serial=local_serial, device_id=device_id, reconnect=reconnect)

    @app.websocket("/ws/scrcpy/{serial}")
    async def scrcpy_ws_by_serial(websocket: WebSocket, serial: str, reconnect: bool = Query(default=False)) -> None:
        local_serial = sync_service.resolve_local_serial(serial=serial) or serial
        await _run_local_scrcpy_ws(websocket, serial=local_serial, device_id=None, reconnect=reconnect)

    @app.get("/health")
    async def gateway_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "mode": "client",
            "client_id": config.client_id,
            "server_url": config.server_url,
        }

    @app.api_route("/api/v1/{proxy_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
    async def proxy_control_plane(request: Request, proxy_path: str) -> Response:
        return await _forward_http(request, f"/api/v1/{proxy_path}")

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
