"""FastAPI local gateway for ATP-Desktop: local Scrcpy/ADB mirror + HTTPS control-plane reverse proxy."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from atp_device_engine import (
    AdbDriver,
    IosWdaClient,
    LocalWebRecorderManager,
    LocalWebRecorderUnavailableError,
    ScrcpyStreamManager,
    capture_screenshot,
    check_playwright_runtime,
    inspect_ui_anchors,
    inspect_ui_hierarchy,
    inspect_ui_target,
    list_packages,
    send_keyevent,
    send_swipe,
    send_tap,
    send_text,
)
from atp_device_engine.adb_driver import normalize_tcpip_target
from atp_device_engine.lowcode_runner import _execute_adb_step
from atp_device_engine.web_recorder import LocalWebRecordingStartError
from desktop.gateway.config import GatewayConfig, save_config, validate_server_url
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.proxy import apply_upstream_response_headers, build_upstream_headers
from desktop.gateway.scheduler import DesktopTaskScheduler
from desktop.gateway.sync import DesktopDeviceSyncService

logger = logging.getLogger(__name__)
_STORAGE_STATE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_storage_state_name(raw_name: str | None) -> str | None:
    if raw_name is None:
        return None
    stripped = str(raw_name).strip()
    if not stripped:
        return None
    if not _STORAGE_STATE_NAME_RE.match(stripped) or ".." in stripped:
        raise HTTPException(status_code=400, detail="登录态凭证名称格式非法")
    return stripped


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


class ExecuteStepBodyIn(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    project_id: int | None = Field(default=None, ge=1)
    timeout_seconds: float | None = Field(default=None, ge=1.0, le=60.0)


class RemoteDeviceConnectBodyIn(BaseModel):
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5555, ge=1, le=65535)
    worker_id: str | None = Field(default=None, max_length=128)


class RemoteDeviceDisconnectBodyIn(BaseModel):
    serial: str = Field(default="", max_length=128)
    device_id: int | None = Field(default=None, ge=1)
    worker_id: str | None = Field(default=None, max_length=128)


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
    web_recorder_manager: LocalWebRecorderManager | None = None,
    enable_background_loop: bool = True,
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
    local_package_snapshots: dict[str, dict[str, Any]] = {}
    sync_service = DesktopDeviceSyncService(
        config,
        driver=driver,
        remote_transport=remote_transport,
        active_stream_serials_fn=getattr(stream_mgr, "active_serials", None),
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
            try:
                await local_recorder.close_all()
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
    app.state.web_recorder_manager = local_recorder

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

    @app.post("/api/v1/devices/connect")
    async def local_or_proxy_connect_device(request: Request, body: RemoteDeviceConnectBodyIn):
        own_client_worker = f"client:{config.client_id}"
        requested_worker = (body.worker_id or "").strip()
        if requested_worker and not requested_worker.startswith("client:"):
            return await _forward_http(request, request.url.path)
        if requested_worker.startswith("client:") and requested_worker != own_client_worker:
            raise HTTPException(
                status_code=409,
                detail=f"client_device_local_only: 目标节点 '{requested_worker}' 为其他桌面客户端，请在对应 ATP-Desktop 客户端内发起连接",
            )

        try:
            host, port = normalize_tcpip_target(body.host, int(body.port or 5555))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        serial = f"{host}:{port}"

        _capture_client_auth_from_request(sync_service, request)
        if not sync_service._has_auth_credentials():
            raise HTTPException(status_code=401, detail="请先登录后再连接本地 ADB 设备")
        connect_fn = getattr(driver, "connect_tcpip", None)
        if callable(connect_fn):
            ok, msg = await asyncio.to_thread(connect_fn, host, port)
        else:
            out = await asyncio.to_thread(driver.run, "connect", serial)
            ok = out is not None and "connected" in str(out).lower() and "failed" not in str(out).lower()
            msg = str(out or f"无法连接到 {serial}")
        if not ok:
            raise HTTPException(status_code=400, detail=f"本地 WiFi ADB 连接失败: {msg}")

        sync_service._registered_serial_snapshot = None
        await sync_service.sync_once()
        return {
            "success": True,
            "message": msg or f"已通过本机桌面端连接到 {serial}",
            "serial": serial,
            "device": sync_service.last_registered_devices.get(serial),
            "transport": "desktop_usb_local",
        }

    @app.post("/api/v1/devices/disconnect")
    async def local_or_proxy_disconnect_device(request: Request, body: RemoteDeviceDisconnectBodyIn):
        own_client_worker = f"client:{config.client_id}"
        requested_worker = (body.worker_id or "").strip()
        if requested_worker and requested_worker != own_client_worker:
            if requested_worker.startswith("client:"):
                raise HTTPException(
                    status_code=409,
                    detail=f"client_device_local_only: 设备由其他桌面客户端 '{requested_worker}' 托管，请在对应 ATP-Desktop 客户端中断开",
                )
            return await _forward_http(request, request.url.path)

        serial = (body.serial or "").strip()
        local_serial = sync_service.resolve_local_serial(device_id=body.device_id, serial=serial or None)
        if not local_serial and requested_worker != own_client_worker:
            return await _forward_http(request, request.url.path)

        target_serial = local_serial or serial
        if not target_serial:
            raise HTTPException(status_code=400, detail="缺少待断开的设备序列号")

        _capture_client_auth_from_request(sync_service, request)
        if not sync_service._has_auth_credentials():
            raise HTTPException(status_code=401, detail="请先登录后再断开本地 ADB 设备")
        if dispatch_worker.active_job_id is not None and dispatch_worker.active_device_serial == target_serial:
            raise HTTPException(
                status_code=409,
                detail="设备当前正在本机执行自动化任务，请等待任务结束或先取消后再断开",
            )
        if hasattr(stream_mgr, "cleanup_device"):
            await asyncio.to_thread(stream_mgr.cleanup_device, target_serial)
        disconnect_fn = getattr(driver, "disconnect_tcpip", None)
        if callable(disconnect_fn):
            ok, msg = await asyncio.to_thread(disconnect_fn, target_serial)
        else:
            out = await asyncio.to_thread(driver.run, "disconnect", target_serial)
            ok = out is not None
            msg = str(out or f"已断开 {target_serial}")
        sync_service.drop_local_serial(target_serial)
        await sync_service.sync_once()
        return {
            "success": bool(ok),
            "message": msg or f"已断开 {target_serial}",
            "serial": target_serial,
            "worker_id": own_client_worker,
            "transport": "desktop_usb_local",
        }

    async def _disconnect_local_offline_wifi_serials(target_serials: list[str]) -> None:
        disconnect_fn = getattr(driver, "disconnect_tcpip", None)
        for s in target_serials:
            if ":" not in s:
                continue
            try:
                if callable(disconnect_fn):
                    await asyncio.to_thread(disconnect_fn, s)
                else:
                    await asyncio.to_thread(driver.run, "disconnect", s)
            except Exception:
                pass
            sync_service.drop_local_serial(s)

    @app.delete("/api/v1/devices/offline/purge")
    async def proxy_purge_offline_and_cleanup_local(request: Request) -> Response:
        resp = await _forward_http(request, request.url.path)
        if resp.status_code < 400:
            offline_wifi = [
                dev.serial for dev in sync_service.local_devices if dev.status == "offline" and ":" in dev.serial
            ]
            if offline_wifi:
                await _disconnect_local_offline_wifi_serials(offline_wifi)
        return resp

    @app.delete("/api/v1/devices/{device_id}")
    async def proxy_delete_device_and_cleanup_local(request: Request, device_id: int) -> Response:
        mapped_serial = sync_service.device_id_to_serial.get(int(device_id))
        resp = await _forward_http(request, request.url.path)
        if resp.status_code < 400 and mapped_serial:
            sync_service.device_id_to_serial.pop(int(device_id), None)
            sync_service.serial_to_device_id.pop(mapped_serial, None)
            sync_service.last_registered_devices.pop(mapped_serial, None)
            is_local_offline_wifi = ":" in mapped_serial and mapped_serial not in sync_service.local_serials
            if is_local_offline_wifi:
                await _disconnect_local_offline_wifi_serials([mapped_serial])
        return resp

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

    @app.get("/api/v1/devices/{device_id}/packages")
    async def local_or_proxy_device_packages(request: Request, device_id: int):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        cached = local_package_snapshots.get(local_serial)
        if cached is not None:
            return {**cached, "device_id": device_id}
        result = await asyncio.to_thread(list_packages, driver, local_serial, include_system=False)
        if result is None:
            raise HTTPException(status_code=503, detail="读取本地 USB 设备包名失败")
        snapshot = {
            "device_id": device_id,
            "serial": local_serial,
            "current_package": result.get("current_package"),
            "current_activity": result.get("current_activity"),
            "packages": list(result.get("packages") or []),
            "read_at": datetime.now(timezone.utc).isoformat(),
            "stale": False,
            "source": "desktop_usb_local",
        }
        local_package_snapshots[local_serial] = snapshot
        return snapshot

    @app.post("/api/v1/devices/{device_id}/packages/refresh", status_code=202)
    async def local_or_proxy_refresh_device_packages(
        request: Request,
        device_id: int,
        include_system: bool = Query(default=False),
    ):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        result = await asyncio.to_thread(list_packages, driver, local_serial, include_system=include_system)
        if result is None:
            raise HTTPException(status_code=503, detail="读取本地 USB 设备包名失败")
        local_package_snapshots[local_serial] = {
            "device_id": device_id,
            "serial": local_serial,
            "current_package": result.get("current_package"),
            "current_activity": result.get("current_activity"),
            "packages": list(result.get("packages") or []),
            "read_at": datetime.now(timezone.utc).isoformat(),
            "stale": False,
            "source": "desktop_usb_local",
        }
        return {"status": "completed", "device_id": device_id, "serial": local_serial}

    async def _post_local_match_image_preview(
        request: Request,
        device_id: int,
        local_serial: str,
        payload: dict[str, Any],
        *,
        timeout: float = 30.0,
    ) -> httpx.Response:
        if not config.server_url:
            raise HTTPException(status_code=503, detail="server_url_not_configured: 请先配置远程 ATP 服务端地址")
        _capture_client_auth_from_request(sync_service, request)
        if not payload.get("screenshot_base64"):
            captured = await asyncio.to_thread(capture_screenshot, driver, local_serial, max_width=None, fmt="png")
            if captured is None:
                raise HTTPException(status_code=503, detail="本地 USB 设备截图失败，无法进行图像匹配")
            payload["screenshot_base64"] = "data:image/png;base64," + base64.b64encode(captured[0]).decode("ascii")
        headers = [
            (k, v) for k, v in build_upstream_headers(request) if k.lower() not in {"content-type", "content-length"}
        ]
        async with sync_service.acquire_remote_client() as client:
            try:
                return await client.post(
                    f"/api/v1/devices/{device_id}/match-image-preview",
                    json=payload,
                    headers=headers,
                    timeout=timeout,
                )
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=502, detail=f"upstream_unreachable: 无法连接服务端 ({exc})") from exc

    @app.post("/api/v1/devices/{device_id}/execute-step")
    async def local_or_proxy_execute_step(request: Request, device_id: int, body: ExecuteStepBodyIn):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        action = str(body.action or "").strip().lower()
        params = dict(body.params or {})
        raw_timeout = body.timeout_seconds if body.timeout_seconds is not None else params.get("timeout", 10.0)
        try:
            if isinstance(raw_timeout, bool):
                raise ValueError("bool timeout")
            timeout_sec = max(1.0, min(float(raw_timeout), 60.0))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="timeout_seconds 必须为 1~60 之间的数字") from exc
        if action in {"click_image", "assert_image"}:
            started = time.monotonic()
            match_payload: dict[str, Any] = {"project_id": body.project_id, "platform": "android"}
            obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
            inline_tpl = str(
                params.get("template_base64") or params.get("image_base64") or params.get("template") or ""
            ).strip()
            if obj_name and not obj_name.startswith("data:image/"):
                match_payload["image_object_name"] = obj_name
            elif obj_name.startswith("data:image/"):
                match_payload["template_base64"] = obj_name
            elif inline_tpl:
                match_payload["template_base64"] = inline_tpl
            if isinstance(params.get("image_options"), dict):
                match_payload["image_options"] = params["image_options"]
            match_resp = await _post_local_match_image_preview(
                request,
                device_id,
                local_serial,
                match_payload,
                timeout=min(timeout_sec + 5.0, 60.0),
            )
            if match_resp.status_code >= 400:
                detail_msg = f"图像匹配服务返回 HTTP {match_resp.status_code}"
                try:
                    detail_json = match_resp.json()
                    if isinstance(detail_json, dict) and detail_json.get("detail"):
                        detail_msg = str(detail_json["detail"])
                except Exception:
                    pass
                return {
                    "success": False,
                    "error": detail_msg,
                    "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
                    "data": None,
                }
            match_data = match_resp.json()
            matched_ok = isinstance(match_data, dict) and match_data.get("status") == "matched"
            if not matched_ok:
                reason = (
                    str(match_data.get("reason") or match_data.get("status") or "未匹配到目标图像")
                    if isinstance(match_data, dict)
                    else "未匹配到目标图像"
                )
                return {
                    "success": False,
                    "error": reason,
                    "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
                    "data": match_data if isinstance(match_data, dict) else None,
                }
            if action == "click_image":
                pt = match_data.get("point") if isinstance(match_data, dict) else None
                if not isinstance(pt, list) or len(pt) < 2:
                    return {
                        "success": False,
                        "error": "图像匹配成功但未返回有效点击坐标",
                        "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
                        "data": match_data,
                    }
                tapped = await asyncio.to_thread(send_tap, driver, local_serial, int(pt[0]), int(pt[1]))
                if not tapped:
                    return {
                        "success": False,
                        "error": "本地 USB 点击目标坐标失败",
                        "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
                        "data": match_data,
                    }
            return {
                "success": True,
                "error": None,
                "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
                "data": match_data,
            }
        started = time.monotonic()
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(_execute_adb_step, driver, local_serial, action, params),
                timeout=timeout_sec,
            )
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail=f"单步试跑超时（>{timeout_sec:.0f}s）") from exc
        duration_ms = max(0, int((time.monotonic() - started) * 1000))
        return {
            "success": bool(result.get("success")),
            "error": result.get("error"),
            "duration_ms": duration_ms,
            "data": result.get("data"),
        }

    @app.post("/api/v1/devices/{device_id}/match-image-preview")
    async def local_or_proxy_match_image_preview(request: Request, device_id: int) -> Response:
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        raw_body = await request.body()
        try:
            payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"请求体 JSON 无效: {exc}") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
        upstream_resp = await _post_local_match_image_preview(request, device_id, local_serial, payload)
        resp = Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            media_type=upstream_resp.headers.get("content-type"),
        )
        apply_upstream_response_headers(resp, upstream_resp.headers.raw)
        return resp

    @app.post("/api/v1/devices/by-id/{device_id}/stream/reconnect")
    async def local_or_proxy_reconnect_stream(
        request: Request,
        device_id: int,
        force: bool = Query(default=True),
    ):
        local_serial = sync_service.resolve_local_serial(device_id=device_id)
        if not local_serial:
            return await _forward_http(request, request.url.path)
        if force and hasattr(stream_mgr, "cleanup_device"):
            await asyncio.to_thread(stream_mgr.cleanup_device, local_serial)
        return {
            "status": "reconnected",
            "mode": "desktop_usb_local",
            "device_id": device_id,
            "serial": local_serial,
        }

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

    @app.get("/api/v1/web-recordings/workers")
    async def local_or_proxy_web_recording_workers(request: Request) -> dict[str, Any]:
        _capture_client_auth_from_request(sync_service, request)
        local_ok, _, local_reason = check_playwright_runtime(config.playwright_browsers_path)
        remote_data: dict[str, Any] = {}
        if config.server_url:
            try:
                headers = build_upstream_headers(request)
                async with sync_service.acquire_remote_client() as client:
                    resp = await client.get("/api/v1/web-recordings/workers", headers=headers, timeout=4.0)
                if resp.status_code < 400:
                    parsed = resp.json()
                    if isinstance(parsed, dict):
                        remote_data = parsed
            except Exception:
                pass

        remote_workers = [
            {**dict(w), "is_local": False} for w in (remote_data.get("workers") or []) if isinstance(w, dict)
        ]
        merged_workers: list[dict[str, Any]] = []
        if local_ok:
            active_local = local_recorder.active_count()
            cap_local = local_recorder.capacity
            merged_workers.append(
                {
                    "worker_id": config.client_id,
                    "active_sessions": active_local,
                    "capacity": cap_local,
                    "available": active_local < cap_local,
                    "updated_at": time.time(),
                    "is_local": True,
                }
            )
        merged_workers.extend(remote_workers)
        available_count = sum(1 for item in merged_workers if item.get("available"))
        remote_ready = bool(remote_data.get("ready")) or any(bool(w.get("available")) for w in remote_workers)
        local_available = local_ok and local_recorder.active_count() < local_recorder.capacity
        return {
            "mode": "desktop_local" if local_ok else str(remote_data.get("mode") or "worker"),
            "ready": bool(local_available or remote_ready),
            "local_available": local_ok,
            "local_reason": local_reason,
            "remote_ready": remote_ready,
            "workers": merged_workers,
            "registered_count": len(merged_workers),
            "available_count": available_count,
        }

    @app.post("/api/v1/web-recordings")
    async def local_or_proxy_start_web_recording(request: Request) -> Response:
        _capture_client_auth_from_request(sync_service, request)
        target_header = (request.headers.get("x-atp-web-recorder-target") or "").strip().lower()
        body_bytes = await request.body()
        try:
            body_json = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"请求体 JSON 无效: {exc}") from exc
        if not isinstance(body_json, dict):
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")

        target = target_header or str(body_json.get("recorder_target") or "auto").strip().lower()
        if target == "server":
            return await _forward_http(request, "/api/v1/web-recordings")

        start_url = str(body_json.get("start_url") or "").strip()
        if not start_url:
            raise HTTPException(status_code=400, detail="缺少 start_url")
        parsed = urlparse(start_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(status_code=400, detail="地址必须是有效的 http 或 https URL")

        raw_project_id = body_json.get("project_id")
        project_id = int(raw_project_id) if raw_project_id is not None else None
        browser = str(body_json.get("browser") or "chromium").strip().lower()
        viewport_w = int(body_json.get("viewport_width") or 1280)
        viewport_h = int(body_json.get("viewport_height") or 720)
        replay_steps = (
            list(body_json.get("replay_steps") or []) if isinstance(body_json.get("replay_steps"), list) else []
        )
        auto_assert = bool(body_json.get("auto_assert", True))
        source = str(body_json.get("source") or "workbench")
        use_storage_state = _validate_storage_state_name(body_json.get("use_storage_state"))
        save_storage_state = _validate_storage_state_name(body_json.get("save_storage_state"))

        loaded_storage_state: dict[str, Any] | None = None
        if use_storage_state and project_id is not None and config.server_url:
            headers = [
                (k, v)
                for k, v in build_upstream_headers(request)
                if k.lower() not in {"content-type", "content-length"}
            ]
            async with sync_service.acquire_remote_client() as client:
                state_resp = await client.get(
                    f"/api/v1/projects/{project_id}/web-storage-states/{use_storage_state}/content",
                    headers=headers,
                    timeout=10.0,
                )
            if state_resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"未找到可用登录态 '{use_storage_state}'")
            if state_resp.status_code >= 400:
                raise HTTPException(status_code=state_resp.status_code, detail="加载 Web 登录态失败")
            payload_state = state_resp.json()
            if isinstance(payload_state, dict) and isinstance(payload_state.get("storage_state"), dict):
                loaded_storage_state = payload_state["storage_state"]

        try:
            headless_override = (
                bool(body_json["headless"]) if "headless" in body_json and body_json["headless"] is not None else None
            )
            session = await local_recorder.start(
                start_url=start_url,
                project_id=project_id,
                browser=browser,
                viewport_width=viewport_w,
                viewport_height=viewport_h,
                replay_steps=replay_steps,
                auto_assert=auto_assert,
                source=source,
                trial_only=body_json.get("trial_only") is True,
                headless=headless_override,
                storage_state=loaded_storage_state,
                save_storage_state=save_storage_state,
            )
            return JSONResponse(content=session.snapshot())
        except LocalWebRecorderUnavailableError as exc:
            if target == "local":
                raise HTTPException(status_code=409, detail=f"local_recorder_unavailable: {exc}") from exc
            logger.warning("Local web recorder unavailable (%s); falling back to remote server", exc)
            return await _forward_http(request, "/api/v1/web-recordings")
        except LocalWebRecordingStartError as exc:
            raise HTTPException(status_code=400, detail=f"无法启动录制: {exc}") from exc

    async def _sync_local_recording_snapshot(request: Request, session_id: str) -> dict[str, Any]:
        session = local_recorder.get(session_id)
        snapshot = session.snapshot()
        if (
            session.status in {"stopped", "error"}
            and not session.trial_only
            and not session.assets_persisted
            and config.server_url
            and snapshot.get("project_id") is not None
        ):
            try:
                headers = [
                    (k, v)
                    for k, v in build_upstream_headers(request)
                    if k.lower() not in {"content-type", "content-length"}
                ]
                import_payload = dict(snapshot)
                if session.save_storage_state and isinstance(session.captured_storage_state, dict):
                    import_payload["save_storage_state"] = session.save_storage_state
                    import_payload["captured_storage_state"] = session.captured_storage_state
                async with sync_service.acquire_remote_client() as client:
                    sync_resp = await client.post(
                        "/api/v1/web-recordings/import-local",
                        json=import_payload,
                        headers=headers,
                        timeout=15.0,
                    )
                if sync_resp.status_code < 400:
                    persisted = sync_resp.json()
                    if isinstance(persisted, dict):
                        if isinstance(persisted.get("asset_ids"), list):
                            session.asset_ids = list(persisted["asset_ids"])
                        if persisted.get("recording_record_id") is not None:
                            session.recording_record_id = int(persisted["recording_record_id"])
                        if persisted.get("saved_storage_state"):
                            session.saved_storage_state = str(persisted["saved_storage_state"])
                        session.captured_storage_state = None
                        session.assets_persisted = bool(persisted.get("assets_persisted", True))
                        snapshot = session.snapshot()
            except Exception as exc:
                logger.warning("Failed to persist local web recording %s to remote server: %s", session_id, exc)
        return snapshot

    @app.get("/api/v1/web-recordings/{session_id}")
    async def local_or_proxy_get_web_recording(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            return await _forward_http(request, request.url.path)
        _capture_client_auth_from_request(sync_service, request)
        return JSONResponse(content=await _sync_local_recording_snapshot(request, session_id))

    @app.post("/api/v1/web-recordings/{session_id}/screenshot")
    async def local_or_proxy_web_recording_screenshot(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            return await _forward_http(request, request.url.path)
        try:
            png_bytes = await local_recorder.get(session_id).screenshot()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return Response(content=png_bytes, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/web-recordings/{session_id}/interact")
    async def local_or_proxy_web_recording_interact(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            return await _forward_http(request, request.url.path)
        raw = await request.body()
        body = json.loads(raw.decode("utf-8")) if raw else {}
        session = local_recorder.get(session_id)
        try:
            res = await session.interact(str(body.get("action") or ""), dict(body.get("params") or {}))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if res.get("ok") is False:
            raise HTTPException(status_code=400, detail=str(res.get("error") or "交互动作执行失败"))
        return JSONResponse(content={"ok": True, "result": res, "snapshot": session.snapshot()})

    @app.post("/api/v1/web-recordings/{session_id}/stop")
    async def local_or_proxy_stop_web_recording(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            return await _forward_http(request, request.url.path)
        _capture_client_auth_from_request(sync_service, request)
        session = local_recorder.get(session_id)
        await session.stop()
        snapshot = await _sync_local_recording_snapshot(request, session_id)
        return JSONResponse(content=snapshot)

    @app.delete("/api/v1/web-recordings/{session_id}", status_code=204)
    async def local_or_proxy_delete_web_recording(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            if session_id.startswith("local-"):
                raise HTTPException(status_code=404, detail="录制会话不存在")
            return await _forward_http(request, request.url.path)
        await local_recorder.delete(session_id)
        return Response(status_code=204)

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
