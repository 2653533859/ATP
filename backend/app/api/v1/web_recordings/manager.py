"""Web 录制包 - 本地会话注册与回收管理器。

可被测试 monkeypatch 的符号通过 ``app.api.v1.web_recordings`` 模块访问。
"""

from __future__ import annotations

import asyncio
import uuid

from fastapi import HTTPException

import app.api.v1.web_recordings as _wr
from app.services.web_recording_transport import RemoteWebRecordingManager

from .sanitize import WebRecordingStart, _safe_text
from .session import WebRecordingSession


class WebRecordingManager:
    retention_seconds = 300.0

    def __init__(self) -> None:
        self.sessions: dict[str, WebRecordingSession] = {}
        self.lock = asyncio.Lock()

    def _prune_finished(self) -> None:
        cutoff = _wr.time.monotonic() - self.retention_seconds
        expired = [
            session_id
            for session_id, session in self.sessions.items()
            if session.finished_at is not None and session.finished_at < cutoff
        ]
        for session_id in expired:
            self.sessions.pop(session_id, None)

    async def start(self, payload: WebRecordingStart, owner_id: int) -> WebRecordingSession:
        async with self.lock:
            self._prune_finished()
            if any(
                session.owner_id == owner_id and session.status in {"starting", "recording", "stopping"}
                for session in self.sessions.values()
            ):
                raise HTTPException(status_code=409, detail="当前用户已有一个正在进行的录制会话")
            session = _wr.WebRecordingSession(
                session_id=uuid.uuid4().hex,
                owner_id=owner_id,
                start_url=payload.start_url,
                viewport_width=payload.viewport_width,
                viewport_height=payload.viewport_height,
                project_id=payload.project_id,
                browser_name=payload.browser,
                replay_steps=payload.replay_steps,
                auto_assert=payload.auto_assert,
                source=payload.source,
                trial_only=payload.trial_only,
                use_storage_state=payload.use_storage_state,
                save_storage_state=payload.save_storage_state,
            )
            self.sessions[session.session_id] = session
        try:
            await session.start()
        except asyncio.CancelledError:
            self.sessions.pop(session.session_id, None)
            raise
        except Exception as exc:
            self.sessions.pop(session.session_id, None)
            raise HTTPException(status_code=400, detail=f"无法启动录制浏览器: {_safe_text(exc, 500)}") from exc
        return session

    def get(self, session_id: str, owner_id: int) -> WebRecordingSession:
        self._prune_finished()
        session = self.sessions.get(session_id)
        if not session or session.owner_id != owner_id:
            raise HTTPException(status_code=404, detail="录制会话不存在")
        return session

    async def delete(self, session_id: str, owner_id: int) -> None:
        session = self.get(session_id, owner_id)
        await session.stop()
        self.sessions.pop(session_id, None)

    async def close_all(self) -> None:
        sessions = list(self.sessions.values())
        await asyncio.gather(*(session.stop() for session in sessions), return_exceptions=True)
        self.sessions.clear()


manager = WebRecordingManager()
remote_manager = RemoteWebRecordingManager()
