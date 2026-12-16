"""Web recording endpoints, registered before the control-plane catch-all."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from atp_device_engine import LocalWebRecorderManager, LocalWebRecorderUnavailableError, check_playwright_runtime
from atp_device_engine.web_recorder import LocalWebRecordingStartError
from desktop.gateway.config import GatewayConfig
from desktop.gateway.proxy import build_upstream_headers
from desktop.gateway.sync import DesktopDeviceSyncService

logger = logging.getLogger(__name__)
_STORAGE_STATE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_storage_state_name(raw_name: str | None) -> str | None:
    if raw_name is None:
        return None
    stripped = str(raw_name).strip()
    if not stripped:
        return None
    if stripped == "." or ".." in stripped or not _STORAGE_STATE_NAME_RE.match(stripped):
        raise HTTPException(status_code=400, detail="登录态凭证名称格式非法")
    return stripped


def _require_json_content_type(request: Request, body: bytes) -> None:
    if not body:
        return
    media_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(status_code=415, detail="unsupported_media_type: 仅支持 application/json")


def register_recording_routes(
    app: FastAPI,
    config: GatewayConfig,
    sync_service: DesktopDeviceSyncService,
    local_recorder: LocalWebRecorderManager,
    forward_http: Callable[[Request, str], Awaitable[Response]],
    capture_auth: Callable[[DesktopDeviceSyncService, Request], None],
) -> None:
    _persist_locks: dict[str, asyncio.Lock] = {}

    @app.get("/api/v1/web-recordings/workers")
    async def local_or_proxy_web_recording_workers(request: Request) -> dict[str, Any]:
        capture_auth(sync_service, request)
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
        capture_auth(sync_service, request)
        target_header = (request.headers.get("x-atp-web-recorder-target") or "").strip().lower()
        body_bytes = await request.body()
        _require_json_content_type(request, body_bytes)
        try:
            body_json = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"请求体 JSON 无效: {exc}") from exc
        if not isinstance(body_json, dict):
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")

        target = target_header or str(body_json.get("recorder_target") or "auto").strip().lower()
        if target == "server":
            return await forward_http(request, "/api/v1/web-recordings")

        start_url = str(body_json.get("start_url") or "").strip()
        if not start_url:
            raise HTTPException(status_code=400, detail="缺少 start_url")
        parsed = urlparse(start_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(status_code=400, detail="地址必须是有效的 http 或 https URL")

        try:
            raw_project_id = body_json.get("project_id")
            project_id = int(raw_project_id) if raw_project_id is not None else None
            browser = str(body_json.get("browser") or "chromium").strip().lower()
            viewport_w = int(body_json.get("viewport_width") or 1280)
            viewport_h = int(body_json.get("viewport_height") or 720)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="project_id 与 viewport 参数必须为整数") from exc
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
            try:
                async with sync_service.acquire_remote_client() as client:
                    state_resp = await client.get(
                        f"/api/v1/projects/{project_id}/web-storage-states/{use_storage_state}/content",
                        headers=headers,
                        timeout=10.0,
                    )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502, detail=f"upstream_unreachable: 加载 Web 登录态失败 ({exc})"
                ) from exc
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
            return await forward_http(request, "/api/v1/web-recordings")
        except LocalWebRecordingStartError as exc:
            raise HTTPException(status_code=400, detail=f"无法启动录制: {exc}") from exc

    async def _sync_local_recording_snapshot(request: Request, session_id: str) -> dict[str, Any]:
        lock = _persist_locks.setdefault(session_id, asyncio.Lock())
        async with lock:
            try:
                session = local_recorder.get(session_id)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail="录制会话不存在或已结束") from exc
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
            return await forward_http(request, request.url.path)
        capture_auth(sync_service, request)
        return JSONResponse(content=await _sync_local_recording_snapshot(request, session_id))

    @app.post("/api/v1/web-recordings/{session_id}/screenshot")
    async def local_or_proxy_web_recording_screenshot(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            return await forward_http(request, request.url.path)
        try:
            png_bytes = await local_recorder.get(session_id).screenshot()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return Response(content=png_bytes, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/v1/web-recordings/{session_id}/interact")
    async def local_or_proxy_web_recording_interact(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            return await forward_http(request, request.url.path)
        raw = await request.body()
        _require_json_content_type(request, raw)
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"请求体 JSON 无效: {exc}") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
        try:
            session = local_recorder.get(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="录制会话不存在或已结束") from exc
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
            return await forward_http(request, request.url.path)
        capture_auth(sync_service, request)
        try:
            session = local_recorder.get(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="录制会话不存在或已结束") from exc
        await session.stop()
        snapshot = await _sync_local_recording_snapshot(request, session_id)
        return JSONResponse(content=snapshot)

    @app.delete("/api/v1/web-recordings/{session_id}", status_code=204)
    async def local_or_proxy_delete_web_recording(request: Request, session_id: str) -> Response:
        if not local_recorder.has_session(session_id):
            if session_id.startswith("local-"):
                raise HTTPException(status_code=404, detail="录制会话不存在")
            return await forward_http(request, request.url.path)
        _persist_locks.pop(session_id, None)
        await local_recorder.delete(session_id)
        return Response(status_code=204)
