"""Web 录制包 - 脱敏工具、回放预算常量、注入脚本与请求 Schema。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.url_security import validate_http_url_syntax
from app.services.web_network_guard import sanitize_network_url

# 断点续录回放的请求体完全由调用方可控，必须限制单步等待/超时与回放总时长，
# 否则一个超大的 wait 或超时会话会长期卡在 starting 状态，占用浏览器与 worker 槽位。
_REPLAY_MAX_WAIT_MS = 60_000
_REPLAY_MAX_STEP_TIMEOUT_MS = 60_000
_REPLAY_TOTAL_BUDGET_S = 25.0


_SENSITIVE_TEXT_RE = re.compile(
    r"(?i)(?P<key>[\"']?(?:token|secret|password|passwd|api[_-]?key|authorization|cookie|credential)[\"']?)"
    r"(?P<sep>\s*[:=]\s*)[\"']?[^,;\s}\]\\\"']+[\"']?"
)
_SENSITIVE_HEADER_RE = re.compile(r"(?i)^(authorization|cookie|set-cookie|proxy-authorization|x-api-key|x-auth-token)$")
_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)


def _safe_text(value: Any, max_length: int = 800) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ").replace("\x00", " ").strip()
    text = _URL_RE.sub(lambda match: sanitize_network_url(match.group(0)), text)
    text = _SENSITIVE_TEXT_RE.sub(lambda match: f"{match.group('key')}{match.group('sep')}<redacted>", text)
    return text[:max_length]


def _safe_headers(headers: Any) -> list[dict[str, str]]:
    if not isinstance(headers, list):
        return []
    result: list[dict[str, str]] = []
    for item in headers:
        if not isinstance(item, dict):
            continue
        name = _safe_text(item.get("name"), 128)
        if not name:
            continue
        value = "<redacted>" if _SENSITIVE_HEADER_RE.match(name) else _safe_text(item.get("value"), 512)
        result.append({"name": name, "value": value})
    return result[:100]


def _sanitize_har(data: bytes) -> bytes:
    """Remove credentials, cookies and request bodies before HAR persistence."""
    payload = json.loads(data.decode("utf-8"))
    log = payload.get("log") if isinstance(payload, dict) else None
    entries = log.get("entries") if isinstance(log, dict) else None
    if not isinstance(entries, list):
        raise ValueError("HAR 文件缺少 entries")
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        request = entry.get("request")
        if isinstance(request, dict):
            request["url"] = sanitize_network_url(str(request.get("url") or ""))
            request["headers"] = _safe_headers(request.get("headers"))
            request["cookies"] = []
            request.pop("postData", None)
        response = entry.get("response")
        if isinstance(response, dict):
            response["headers"] = _safe_headers(response.get("headers"))
            response["cookies"] = []
            response.pop("content", None)
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


_RECORDING_SCRIPT = (
    (Path(__file__).resolve().parent.parent / "web_recording_injected.js").read_text(encoding="utf-8").strip()
)


_PAGE_ASSERTION_SCRIPT = (
    (Path(__file__).resolve().parent.parent / "web_recording_assertion.js").read_text(encoding="utf-8").strip()
)


WebRecordingBrowser = Literal["chromium", "firefox", "webkit"]
WebRecordingSource = Literal["workbench", "case_drawer", "resume", "assets"]


class WebRecordingStart(BaseModel):
    start_url: str = Field(min_length=1, max_length=2048)
    project_id: int = Field(ge=1)
    browser: WebRecordingBrowser = "chromium"
    viewport_width: int = Field(default=1280, ge=320, le=3840)
    viewport_height: int = Field(default=720, ge=240, le=2160)
    replay_steps: list[dict[str, Any]] = Field(default_factory=list)
    auto_assert: bool = True
    source: WebRecordingSource = "workbench"
    trial_only: bool = False
    worker_id: str | None = None
    use_storage_state: str | None = Field(default=None, max_length=128)
    save_storage_state: str | None = Field(default=None, max_length=128)

    @field_validator("start_url")
    @classmethod
    def validate_start_url(cls, value: str) -> str:
        return validate_http_url_syntax(value)


class WebRecordingInteractIn(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
