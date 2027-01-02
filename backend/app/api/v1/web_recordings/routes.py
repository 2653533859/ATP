"""Web 录制包 - FastAPI 路由层与进程清理入口。

可被测试 monkeypatch 的符号通过 ``app.api.v1.web_recordings`` 模块访问。
路由声明顺序需保持 ``/workers``、``""``、``/import-local`` 优先于 ``/{session_id}``。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.web_recordings as _wr
from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.minio_client import read_bytes, upload_bytes
from app.core.url_security import validate_http_url_syntax
from app.models.project import Project
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.web_recording_transport import WebRecordingTransportError

from .sanitize import WebRecordingInteractIn, WebRecordingStart

router = APIRouter(prefix="/web-recordings", tags=["Web 用例录制"])


def _recording_http_error(exc: WebRecordingTransportError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def _recording_worker_status(worker: dict[str, Any]) -> dict[str, Any] | None:
    worker_id = str(worker.get("worker_id") or "").strip()
    if not worker_id:
        return None
    try:
        active_sessions = max(0, int(worker.get("active_sessions", 0)))
        capacity = max(1, int(worker.get("capacity", 1)))
    except (TypeError, ValueError):
        active_sessions = 0
        capacity = 1
    updated_at = worker.get("updated_at")
    try:
        updated_at = float(updated_at) if updated_at is not None else None
    except (TypeError, ValueError):
        updated_at = None
    return {
        "worker_id": f"worker-{hashlib.sha256(worker_id.encode('utf-8')).hexdigest()[:12]}",
        "active_sessions": active_sessions,
        "capacity": capacity,
        "available": active_sessions < capacity,
        "updated_at": updated_at,
    }


@router.get("/workers")
async def get_recording_workers(user: User = Depends(get_current_user)):
    """Return a safe health summary so the UI can preflight Web recording."""
    del user  # Authentication is required; worker metadata is intentionally not user-specific.
    configured_mode = _wr.settings.WEB_RECORDER_MODE.strip().lower()
    mode = "worker" if configured_mode == "worker" else "local"
    if mode != "worker":
        return {
            "mode": mode,
            "ready": True,
            "workers": [],
            "registered_count": 0,
            "available_count": 0,
        }
    try:
        workers = [
            status
            for item in await _wr.list_recording_workers()
            if (status := _recording_worker_status(item)) is not None
        ]
    except WebRecordingTransportError as exc:
        raise _recording_http_error(exc) from exc
    available_count = sum(1 for worker in workers if worker["available"])
    return {
        "mode": "worker",
        "ready": available_count > 0,
        "workers": workers,
        "registered_count": len(workers),
        "available_count": available_count,
    }


@router.post("")
async def start_recording(
    payload: WebRecordingStart,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        payload.start_url = await asyncio.to_thread(_wr.validate_public_http_url, payload.start_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _wr.assert_project_access(db, user, payload.project_id, ProjectRole.editor)
    if await db.get(Project, payload.project_id) is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    from app.worker.executors.web_lowcode_executor import _sanitize_storage_state_name

    if payload.use_storage_state:
        try:
            safe_use = _sanitize_storage_state_name(payload.use_storage_state)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        payload.use_storage_state = safe_use
        obj_name = f"storage-states/projects/{payload.project_id}/{safe_use}.json"
        try:
            raw_state = await asyncio.to_thread(read_bytes, obj_name)
        except Exception as exc:
            raise HTTPException(status_code=404, detail=f"未找到可用登录态 '{safe_use}'") from exc
        if not raw_state:
            raise HTTPException(status_code=404, detail=f"未找到可用登录态 '{safe_use}'")
    if payload.save_storage_state:
        try:
            payload.save_storage_state = _sanitize_storage_state_name(payload.save_storage_state)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            return await _wr.remote_manager.start(payload.model_dump(), user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
    session = await _wr.manager.start(payload, user.id)
    return session.snapshot()


@router.post("/import-local")
async def import_local_recording(
    payload: dict[str, Any],
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Persist a finished local ATP-Desktop Web recording session's steps, assets, and record."""
    raw_pid = payload.get("project_id")
    if not isinstance(raw_pid, int) or raw_pid < 1:
        raise HTTPException(status_code=400, detail="缺少有效的 project_id")
    await _wr.assert_project_access(db, user, raw_pid, ProjectRole.editor)
    if await db.get(Project, raw_pid) is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    start_url = str(payload.get("start_url") or "").strip()
    if start_url:
        try:
            validate_http_url_syntax(start_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    normalized = {
        **payload,
        "id": str(payload.get("id") or f"local-{uuid.uuid4().hex}"),
        "status": "stopped" if payload.get("status") not in {"stopped", "error"} else payload["status"],
    }
    captured_state = payload.get("captured_storage_state")
    save_state_name = payload.get("save_storage_state")
    if save_state_name and isinstance(captured_state, dict):
        from app.worker.executors.web_lowcode_executor import _sanitize_storage_state_name

        try:
            safe_name = _sanitize_storage_state_name(save_state_name)
            encoded = json.dumps(captured_state, ensure_ascii=False).encode("utf-8")
            if len(encoded) <= 2 * 1024 * 1024:
                obj_name = f"storage-states/projects/{raw_pid}/{safe_name}.json"
                await asyncio.to_thread(upload_bytes, obj_name, encoded, "application/json")
                normalized["saved_storage_state"] = safe_name
        except Exception as exc:
            _wr.logger.warning("保存桌面端录制登录态失败: %s", exc)
    session = _wr._session_from_snapshot(normalized, user.id)
    if _wr._is_async_db_session(db):
        return await _wr._persist_terminal_recording(db, session, user.id, force_record_upsert=True)
    return session.snapshot()


@router.get("/{session_id}")
async def get_recording(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            snapshot = await _wr.remote_manager.get(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        if snapshot.get("status") in {"stopped", "error"} and _wr._is_async_db_session(db):
            session = _wr._session_from_snapshot(snapshot, user.id)
            return await _wr._persist_terminal_recording(db, session, user.id)
        return snapshot
    session = _wr.manager.get(session_id, user.id)
    if session.status in {"stopped", "error"} and session.recording_record_id is None and _wr._is_async_db_session(db):
        return await _wr._persist_terminal_recording(db, session, user.id)
    return session.snapshot()


@router.post("/{session_id}/screenshot", response_class=Response)
async def capture_recording_screenshot(session_id: str, user: User = Depends(get_current_user)):
    if _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            data = await _wr.remote_manager.screenshot(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})
    session = _wr.manager.get(session_id, user.id)
    try:
        data = await session.screenshot()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/{session_id}/interact")
async def interact_recording_page(
    session_id: str,
    body: WebRecordingInteractIn,
    user: User = Depends(get_current_user),
):
    """向云端录制页面下发用户交互动作（点击坐标、输入文字、按键、滚动、导航等）。"""
    if _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            return await _wr.remote_manager.interact(session_id, user.id, body.action, body.params)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
    session = _wr.manager.get(session_id, user.id)
    try:
        res = await session.interact(body.action, body.params)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(res, dict) and res.get("ok") is False:
        raise HTTPException(status_code=400, detail=str(res.get("error") or "交互动作执行失败"))
    return {"ok": True, "result": res, "snapshot": session.snapshot()}


@router.post("/{session_id}/stop")
async def stop_recording(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            snapshot = await _wr.remote_manager.stop(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        session = _wr._session_from_snapshot(snapshot, user.id)
        return await _wr._persist_terminal_recording(db, session, user.id, force_record_upsert=True)
    session = _wr.manager.get(session_id, user.id)
    await session.stop()
    return await _wr._persist_terminal_recording(db, session, user.id, force_record_upsert=True)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording(
    session_id: str,
    user: User = Depends(get_current_user),
) -> None:
    """终止并清理当前用户的实时 Web 录制会话。"""
    if _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            await _wr.remote_manager.delete(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        return None
    await _wr.manager.delete(session_id, user.id)
    return None


async def close_all_recordings() -> None:
    await _wr.manager.close_all()
