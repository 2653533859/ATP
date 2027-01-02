"""Web UI 交互录制 API 包。

录制会话运行在后端所在机器上，并通过 Playwright 启动可见 Chromium。
页面内的交互事件由初始化脚本采集后回传，最终转换成低代码步骤。

import 顺序设计：先把所有可被 monkeypatch 的外部依赖与 stdlib 句柄挂到包命名空间，
再 import 子模块；子模块通过 ``import app.api.v1.web_recordings as _wr`` 引用它们，
确保原有 ``monkeypatch.setattr(web_recordings, "X", fake)`` 100% 兼容。
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time

from playwright.async_api import async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from app.api.deps import assert_project_access, get_current_user
from app.core.config import settings
from app.core.minio_client import presigned_url, read_bytes, upload_bytes, upload_file
from app.core.url_security import validate_http_url_syntax, validate_public_http_url
from app.services.recording_records import get_recording_record_by_session, upsert_web_recording_record
from app.services.web_recording_transport import (
    RemoteWebRecordingManager,
    WebRecordingTransportError,
    list_recording_workers,
)

logger = logging.getLogger("app.api.v1.web_recordings")

from .sanitize import (  # noqa: E402
    WebRecordingBrowser,
    WebRecordingInteractIn,
    WebRecordingSource,
    WebRecordingStart,
    _PAGE_ASSERTION_SCRIPT,
    _RECORDING_SCRIPT,
    _REPLAY_MAX_STEP_TIMEOUT_MS,
    _REPLAY_MAX_WAIT_MS,
    _REPLAY_TOTAL_BUDGET_S,
    _SENSITIVE_HEADER_RE,
    _SENSITIVE_TEXT_RE,
    _URL_RE,
    _safe_headers,
    _safe_text,
    _sanitize_har,
)
from .session import WebRecordingSession  # noqa: E402
from .manager import WebRecordingManager, manager, remote_manager  # noqa: E402
from .persistence import (  # noqa: E402
    _PERSIST_LOCKS,
    _RELEASE_REDIS_LOCK_LUA,
    _acquire_persist_lock,
    _get_persist_lock,
    _is_async_db_session,
    _persist_recorded_assets,
    _persist_terminal_recording,
    _session_from_snapshot,
)
from .routes import (  # noqa: E402
    _recording_http_error,
    _recording_worker_status,
    capture_recording_screenshot,
    close_all_recordings,
    delete_recording,
    get_recording,
    get_recording_workers,
    import_local_recording,
    interact_recording_page,
    router,
    start_recording,
    stop_recording,
)

__all__ = [
    "asyncio",
    "logger",
    "sys",
    "time",
    "async_playwright",
    "PlaywrightTimeoutError",
    "assert_project_access",
    "get_current_user",
    "settings",
    "presigned_url",
    "read_bytes",
    "upload_bytes",
    "upload_file",
    "validate_http_url_syntax",
    "validate_public_http_url",
    "get_recording_record_by_session",
    "upsert_web_recording_record",
    "RemoteWebRecordingManager",
    "WebRecordingTransportError",
    "list_recording_workers",
    "WebRecordingBrowser",
    "WebRecordingInteractIn",
    "WebRecordingSource",
    "WebRecordingStart",
    "_PAGE_ASSERTION_SCRIPT",
    "_RECORDING_SCRIPT",
    "_REPLAY_MAX_STEP_TIMEOUT_MS",
    "_REPLAY_MAX_WAIT_MS",
    "_REPLAY_TOTAL_BUDGET_S",
    "_SENSITIVE_HEADER_RE",
    "_SENSITIVE_TEXT_RE",
    "_URL_RE",
    "_safe_headers",
    "_safe_text",
    "_sanitize_har",
    "WebRecordingSession",
    "WebRecordingManager",
    "manager",
    "remote_manager",
    "_PERSIST_LOCKS",
    "_RELEASE_REDIS_LOCK_LUA",
    "_acquire_persist_lock",
    "_get_persist_lock",
    "_is_async_db_session",
    "_persist_recorded_assets",
    "_persist_terminal_recording",
    "_session_from_snapshot",
    "_recording_http_error",
    "_recording_worker_status",
    "capture_recording_screenshot",
    "close_all_recordings",
    "delete_recording",
    "get_recording",
    "get_recording_workers",
    "import_local_recording",
    "interact_recording_page",
    "router",
    "start_recording",
    "stop_recording",
]
