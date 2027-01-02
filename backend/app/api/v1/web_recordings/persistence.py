"""Web 录制包 - 快照重建、分布式持久化锁与录制资产落库。

可被测试 monkeypatch 的符号通过 ``app.api.v1.web_recordings`` 模块访问。
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
import weakref
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.web_recordings as _wr
from app.models.web_assets import WebElementAsset

from .session import WebRecordingSession


def _session_from_snapshot(snapshot: dict[str, Any], owner_id: int) -> WebRecordingSession:
    """Rebuild the persistence-only part of a remote session on the API side."""
    return _wr.WebRecordingSession(
        session_id=str(snapshot.get("id") or ""),
        trial_only=bool(snapshot.get("trial_only")),
        owner_id=owner_id,
        start_url=str(snapshot.get("start_url") or ""),
        viewport_width=int(snapshot.get("viewport_width") or 1280),
        viewport_height=int(snapshot.get("viewport_height") or 720),
        project_id=int(snapshot["project_id"]) if snapshot.get("project_id") is not None else None,
        browser_name=str(snapshot.get("browser") or "chromium"),
        status=str(snapshot.get("status") or "stopped"),
        error=str(snapshot["error"]) if snapshot.get("error") else None,
        steps=list(snapshot.get("steps") or []),
        blocked_requests=list(snapshot.get("blocked_requests") or []),
        console_messages=list(snapshot.get("console_messages") or []),
        page_errors=list(snapshot.get("page_errors") or []),
        network_events=list(snapshot.get("network_events") or []),
        failed_requests=list(snapshot.get("failed_requests") or []),
        error_responses=list(snapshot.get("error_responses") or []),
        asset_ids=[int(value) for value in snapshot.get("asset_ids") or [] if str(value).isdigit()],
        artifacts=dict(snapshot.get("artifacts") or {}),
        artifact_error=str(snapshot["artifact_error"]) if snapshot.get("artifact_error") else None,
        replayed_step_count=int(snapshot.get("replayed_step_count") or 0),
        is_resuming=bool(snapshot.get("is_resuming")),
        auto_assert=bool(snapshot.get("auto_assert", True)),
        source=str(snapshot.get("source") or "workbench"),
        use_storage_state=str(snapshot["use_storage_state"]) if snapshot.get("use_storage_state") else None,
        save_storage_state=str(snapshot["save_storage_state"]) if snapshot.get("save_storage_state") else None,
        saved_storage_state=str(snapshot["saved_storage_state"]) if snapshot.get("saved_storage_state") else None,
        recording_record_id=(
            int(snapshot["recording_record_id"]) if snapshot.get("recording_record_id") is not None else None
        ),
        assets_persisted=bool(snapshot.get("assets_persisted")),
        last_page_title=str(snapshot.get("page_title") or "")[:120],
        last_dom_summary=str(snapshot.get("dom_summary") or "")[:1200],
    )


async def _persist_recorded_assets(db: AsyncSession, session: WebRecordingSession) -> None:
    """Persist unique recorded selectors and link the returned steps to them."""
    if session.project_id is None or session.assets_persisted:
        return
    selectors = []
    seen: set[str] = set()
    for step in session.steps:
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        selector = str(params.get("selector") or "").strip()
        if (
            selector
            and selector not in seen
            and step.get("action") in {"click", "fill", "select", "press", "assert_visible"}
        ):
            seen.add(selector)
            selectors.append(selector)
    if not selectors:
        session.assets_persisted = True
        return

    existing_result = await db.execute(
        select(WebElementAsset.name).where(WebElementAsset.project_id == session.project_id)
    )
    used_names = {str(name) for name in existing_result.scalars().all()}
    selector_to_asset: dict[str, WebElementAsset] = {}
    for index, selector in enumerate(selectors, start=1):
        base_name = f"录制元素_{index}"
        name = base_name
        suffix = 2
        while name in used_names:
            name = f"{base_name}_{suffix}"
            suffix += 1
        used_names.add(name)
        asset = WebElementAsset(
            project_id=session.project_id,
            owner_id=session.owner_id,
            name=name,
            page_url=session.start_url,
            locator={"strategy": "css", "value": selector},
            fallback_locators=[],
            description="Web 录制自动生成，可在元素库中继续维护",
        )
        db.add(asset)
        selector_to_asset[selector] = asset
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        session.error = "录制步骤已生成，但元素资产名称发生冲突，请稍后重试"
        return

    for step in session.steps:
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        selector = str(params.get("selector") or "").strip()
        asset = selector_to_asset.get(selector)
        if asset is not None:
            params["element_asset_id"] = asset.id
    await db.commit()
    session.asset_ids = [asset.id for asset in selector_to_asset.values() if asset.id is not None]
    session.assets_persisted = True


_PERSIST_LOCKS: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
_RELEASE_REDIS_LOCK_LUA = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
)


def _get_persist_lock(session_id: str) -> asyncio.Lock:
    """Serialize concurrent GET poll and POST /stop finalization for the same session."""
    lock = _PERSIST_LOCKS.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _PERSIST_LOCKS[session_id] = lock
    return lock


@contextlib.asynccontextmanager
async def _acquire_persist_lock(session_id: str, *, ttl_seconds: int = 30, wait_seconds: float = 5.0):
    """Serialize terminal persistence across both in-process tasks and multi-replica workers via Redis."""
    local_lock = _get_persist_lock(session_id)
    async with local_lock:
        redis_client_obj = None
        lock_key = f"atp:web_recording:persist_lock:{session_id}"
        token = uuid.uuid4().hex
        acquired_remote = False
        try:
            from app.core.redis_client import close_async_redis, get_async_redis

            redis_client_obj = get_async_redis(socket_timeout=0.5)
            deadline = time.monotonic() + wait_seconds
            while True:
                if await redis_client_obj.set(lock_key, token, nx=True, ex=ttl_seconds):
                    acquired_remote = True
                    break
                if time.monotonic() >= deadline:
                    break
                await asyncio.sleep(0.05)
        except Exception:
            redis_client_obj = None
            acquired_remote = False
        try:
            yield
        finally:
            if redis_client_obj is not None:
                try:
                    if acquired_remote:
                        await redis_client_obj.eval(_RELEASE_REDIS_LOCK_LUA, 1, lock_key, token)
                except Exception:
                    pass
                try:
                    from app.core.redis_client import close_async_redis

                    await close_async_redis(redis_client_obj)
                except Exception:
                    pass


def _is_async_db_session(db: Any) -> bool:
    """Ignore FastAPI Depends placeholders or minimal mock DBs used in unit tests."""
    return all(callable(getattr(db, attr, None)) for attr in ("execute", "add", "commit"))


async def _persist_terminal_recording(
    db: AsyncSession,
    session: WebRecordingSession,
    owner_id: int,
    *,
    force_record_upsert: bool = False,
) -> dict[str, Any]:
    """Persist assets + durable RecordingRecord idempotently once a session reaches a terminal state."""
    if session.trial_only:
        return session.snapshot()
    async with _acquire_persist_lock(session.session_id):
        if session.status not in {"stopped", "error"}:
            return session.snapshot()
        if session.recording_record_id is not None and session.assets_persisted and not force_record_upsert:
            return session.snapshot()
        if _is_async_db_session(db):
            existing = await _wr.get_recording_record_by_session(
                db, "web", session.session_id, project_id=session.project_id
            )
            if existing is not None:
                session.recording_record_id = existing.id
                if existing.asset_ids and not session.asset_ids:
                    session.asset_ids = list(existing.asset_ids)
                if isinstance(existing.steps, list) and len(existing.steps) == len(session.steps):
                    for cur_step, prev_step in zip(session.steps, existing.steps):
                        cur_params = cur_step.get("params") if isinstance(cur_step.get("params"), dict) else None
                        prev_params = prev_step.get("params") if isinstance(prev_step.get("params"), dict) else None
                        if (
                            cur_params is not None
                            and prev_params is not None
                            and "element_asset_id" in prev_params
                            and "element_asset_id" not in cur_params
                        ):
                            cur_params["element_asset_id"] = prev_params["element_asset_id"]
                if existing.asset_ids or not any(
                    isinstance(step.get("params"), dict) and str(step["params"].get("selector") or "").strip()
                    for step in session.steps
                ):
                    session.assets_persisted = True
                if not force_record_upsert:
                    return session.snapshot()
        if not session.assets_persisted:
            await _wr._persist_recorded_assets(db, session)
        snapshot = session.snapshot()
        if _is_async_db_session(db):
            try:
                record = await _wr.upsert_web_recording_record(db, snapshot, owner_id=owner_id)
                if record is not None:
                    session.recording_record_id = record.id
                    snapshot = {**snapshot, "recording_record_id": record.id}
            except Exception as exc:
                _wr.logger.warning("持久化 Web 录制记录失败 (session=%s): %s", session.session_id, exc)
        return snapshot
