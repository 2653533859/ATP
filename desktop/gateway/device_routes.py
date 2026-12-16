"""Desktop device operations and control-plane fallback for remote devices."""

from __future__ import annotations

import asyncio
import base64
import json
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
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
from atp_device_engine.adb_driver import normalize_tcpip_target
from atp_device_engine.lowcode_runner import _execute_adb_step
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.proxy import apply_upstream_response_headers, build_upstream_headers
from desktop.gateway.sync import DesktopDeviceSyncService


def _ios_recording_frame(wda: IosWdaClient) -> dict[str, Any]:
    """WDA rectangles are in logical points, unlike Retina screenshot pixels."""
    png = wda.screenshot()
    root = ET.fromstring(wda.source())
    nodes = [node for node in root.iter() if node.get("visible") != "false"]
    app = next((node for node in nodes if node.tag == "XCUIElementTypeApplication"), root)
    width, height = int(float(app.get("width", "0"))), int(float(app.get("height", "0")))
    if width <= 0 or height <= 0 or not png:
        raise ValueError("WDA 无有效屏幕尺寸或截图")
    names = Counter(node.get("name") for node in nodes)
    controls = []
    for node in nodes:
        name = node.get("name")
        if not name or names[name] != 1 or node.get("enabled") == "false":
            continue
        if node.tag not in {
            "XCUIElementTypeButton",
            "XCUIElementTypeLink",
            "XCUIElementTypeSwitch",
            "XCUIElementTypeTab",
        }:
            continue
        try:
            rect = {key: int(float(node.attrib[key])) for key in ("x", "y", "width", "height")}
        except (ValueError, KeyError, OverflowError):
            continue
        if rect["width"] > 0 and rect["height"] > 0:
            controls.append({**rect, "name": name})
    return {"width": width, "height": height, "controls": controls, "png": base64.b64encode(png).decode("ascii")}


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


async def _mjpeg_local_generator(driver: AdbDriver, serial: str, fps: float = 2.0) -> AsyncIterator[bytes]:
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


def register_device_routes(
    app: FastAPI,
    sync_service: DesktopDeviceSyncService,
    dispatch_worker: DesktopDispatchWorker,
    stream_mgr: ScrcpyStreamManager,
    forward_http: Callable[[Request, str], Awaitable[Response]],
    capture_auth: Callable[[DesktopDeviceSyncService, Request], None],
) -> None:
    config = sync_service.config
    driver = sync_service.driver
    local_package_snapshots: dict[str, dict[str, Any]] = {}

    @app.post("/api/v1/devices/connect")
    async def local_or_proxy_connect_device(request: Request, body: RemoteDeviceConnectBodyIn):
        own_client_worker = f"client:{config.client_id}"
        requested_worker = (body.worker_id or "").strip()
        if requested_worker and not requested_worker.startswith("client:"):
            return await forward_http(request, request.url.path)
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

        capture_auth(sync_service, request)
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
            return await forward_http(request, request.url.path)

        serial = (body.serial or "").strip()
        local_serial = await sync_service.aresolve_local_serial(device_id=body.device_id, serial=serial or None)
        if not local_serial and requested_worker != own_client_worker:
            return await forward_http(request, request.url.path)

        target_serial = local_serial or serial
        if not target_serial:
            raise HTTPException(status_code=400, detail="缺少待断开的设备序列号")

        capture_auth(sync_service, request)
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
        resp = await forward_http(request, request.url.path)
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
        resp = await forward_http(request, request.url.path)
        if resp.status_code < 400 and mapped_serial:
            sync_service.device_id_to_serial.pop(int(device_id), None)
            sync_service.serial_to_device_id.pop(mapped_serial, None)
            sync_service.last_registered_devices.pop(mapped_serial, None)
            is_local_offline_wifi = ":" in mapped_serial and mapped_serial not in sync_service.local_serials
            if is_local_offline_wifi:
                await _disconnect_local_offline_wifi_serials([mapped_serial])
        return resp

    @app.get("/api/v1/ios-devices/{udid}/recording-frame")
    async def local_ios_recording_frame(udid: str, response: Response) -> dict[str, Any]:
        if udid not in sync_service.local_ios_udids:
            raise HTTPException(status_code=404, detail="本地 iOS 设备未连接")
        port = sync_service.ios_wda_ports.get(udid, 8100)
        if any(
            other != udid and sync_service.ios_wda_ports.get(other, 8100) == port
            for other in sync_service.local_ios_udids
        ):
            raise HTTPException(status_code=409, detail="请为每台 iOS 设备分配独立 WDA 端口")
        response.headers["Cache-Control"] = "no-store"
        wda = IosWdaClient(f"http://127.0.0.1:{port}", timeout=8.0)
        try:
            return await asyncio.to_thread(_ios_recording_frame, wda)
        except Exception as exc:
            raise HTTPException(status_code=503, detail="无法读取 WDA 截图或页面层级") from exc

    @app.get("/api/v1/ios-devices/{udid}/screenshot")
    async def local_ios_wda_screenshot(request: Request, udid: str) -> Response:
        if udid not in sync_service.local_ios_udids:
            return await forward_http(request, request.url.path)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        return StreamingResponse(
            _mjpeg_local_generator(driver, local_serial, fps=fps),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"X-ATP-Transport": "desktop_usb_local"},
        )

    @app.post("/api/v1/devices/{device_id}/tap")
    async def local_or_proxy_tap(request: Request, device_id: int, body: TapBodyIn):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        ok = await asyncio.to_thread(send_tap, driver, local_serial, body.x, body.y)
        if not ok:
            raise HTTPException(status_code=503, detail="本地 USB 点击失败")
        return {"success": True, "transport": "desktop_usb_local"}

    @app.post("/api/v1/devices/{device_id}/swipe")
    async def local_or_proxy_swipe(request: Request, device_id: int, body: SwipeBodyIn):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        ok = await asyncio.to_thread(send_keyevent, driver, local_serial, body.keycode)
        if not ok:
            raise HTTPException(status_code=503, detail="本地 USB 按键失败")
        return {"success": True, "keycode": str(body.keycode), "transport": "desktop_usb_local"}

    @app.post("/api/v1/devices/{device_id}/text")
    async def local_or_proxy_text(request: Request, device_id: int, body: TextBodyIn):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        return await asyncio.to_thread(inspect_ui_anchors, driver, local_serial)

    @app.get("/api/v1/devices/{device_id}/ui-hierarchy")
    async def local_or_proxy_ui_hierarchy(request: Request, device_id: int):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        return await asyncio.to_thread(inspect_ui_hierarchy, driver, local_serial)

    @app.get("/api/v1/client/devices/{serial}/packages")
    async def local_device_packages(serial: str, include_system: bool = Query(default=False)):
        local_serial = await sync_service.aresolve_local_serial(serial=serial)
        if not local_serial:
            raise HTTPException(status_code=404, detail="未在当前桌面端发现该本地 USB 设备")
        result = await asyncio.to_thread(list_packages, driver, local_serial, include_system=include_system)
        if result is None:
            raise HTTPException(status_code=503, detail="读取本地设备包名失败")
        return result

    async def _refresh_package_snapshot(device_id: int, local_serial: str, include_system: bool) -> dict[str, Any]:
        result = await asyncio.to_thread(list_packages, driver, local_serial, include_system=include_system)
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

    @app.get("/api/v1/devices/{device_id}/packages")
    async def local_or_proxy_device_packages(request: Request, device_id: int):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        cached = local_package_snapshots.get(local_serial)
        if cached is not None:
            return {**cached, "device_id": device_id}
        return await _refresh_package_snapshot(device_id, local_serial, include_system=False)

    @app.post("/api/v1/devices/{device_id}/packages/refresh", status_code=202)
    async def local_or_proxy_refresh_device_packages(
        request: Request,
        device_id: int,
        include_system: bool = Query(default=False),
    ):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        await _refresh_package_snapshot(device_id, local_serial, include_system)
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
        capture_auth(sync_service, request)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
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
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
        raw_body = await request.body()
        if raw_body:
            media_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
            if media_type != "application/json":
                raise HTTPException(status_code=415, detail="unsupported_media_type: 仅支持 application/json")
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
