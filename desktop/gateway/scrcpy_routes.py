"""Local Scrcpy WebSockets and stream reconnection."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Query, Request, Response, WebSocket, WebSocketDisconnect

from atp_device_engine import ScrcpyClientStream, ScrcpyStreamManager
from desktop.gateway.sync import DesktopDeviceSyncService

logger = logging.getLogger(__name__)


def _close_abandoned_stream(opening: asyncio.Future[ScrcpyClientStream]) -> None:
    if not opening.cancelled() and opening.exception() is None:
        try:
            opening.result().close()
        except Exception:
            logger.debug("Ignoring error closing abandoned Scrcpy stream", exc_info=True)


def register_scrcpy_routes(
    app: FastAPI,
    sync_service: DesktopDeviceSyncService,
    stream_mgr: ScrcpyStreamManager,
    forward_http: Callable[[Request, str], Awaitable[Response]],
    verify_ws_security: Callable[[WebSocket, str], Awaitable[bool]],
) -> None:
    config = sync_service.config

    @app.post("/api/v1/devices/by-id/{device_id}/stream/reconnect")
    async def local_or_proxy_reconnect_stream(
        request: Request,
        device_id: int,
        force: bool = Query(default=True),
    ):
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
        if not local_serial:
            return await forward_http(request, request.url.path)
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
            opening = loop.run_in_executor(
                None,
                lambda: stream_mgr.create_client_stream(serial, force_restart=reconnect),
            )
            try:
                stream = await asyncio.shield(opening)
            except asyncio.CancelledError:
                # The worker thread may still subscribe after the WebSocket is gone.
                opening.add_done_callback(_close_abandoned_stream)
                raise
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
                        await loop.run_in_executor(
                            None,
                            stream_mgr.send_touch_event,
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

            tasks = (asyncio.create_task(_send_video_loop()), asyncio.create_task(_recv_control_loop()))
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                # A cancelled ASGI handler also owns both loops. Drain them before detaching the stream.
                for task in tasks:
                    task.cancel()
                await asyncio.wait(tasks)
            for task in tasks:
                if task.cancelled():
                    continue
                exc = task.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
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
        if not await verify_ws_security(websocket, config.local_token):
            return
        local_serial = await sync_service.aresolve_local_serial(device_id=device_id)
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
        if not await verify_ws_security(websocket, config.local_token):
            return
        local_serial = await sync_service.aresolve_local_serial(serial=serial) or serial
        await _run_local_scrcpy_ws(websocket, serial=local_serial, device_id=None, reconnect=reconnect)
