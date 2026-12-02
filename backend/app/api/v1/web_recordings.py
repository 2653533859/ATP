"""Web UI 交互录制 API。

录制会话运行在后端所在机器上，并通过 Playwright 启动可见 Chromium。
页面内的交互事件由初始化脚本采集后回传，最终转换成低代码步骤。
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from playwright.async_api import Browser, BrowserContext, Frame, Page, Playwright, async_playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.minio_client import presigned_url, read_bytes, upload_bytes, upload_file
from app.core.url_security import validate_http_url_syntax, validate_public_http_url
from app.models.project import Project
from app.models.user import User
from app.models.user_project import ProjectRole
from app.models.web_assets import WebElementAsset
from app.services.recording_records import get_recording_record_by_session, upsert_web_recording_record
from app.services.web_network_guard import guard_browser_request, sanitize_network_url, validate_browser_request_url
from app.services.web_recording_transport import (
    RemoteWebRecordingManager,
    WebRecordingTransportError,
    list_recording_workers,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/web-recordings", tags=["Web 用例录制"])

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


_RECORDING_SCRIPT = r"""
(() => {
  if (window.__atpRecorderInstalled) return;
  window.__atpRecorderInstalled = true;
  const quote = (value) => String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"');

  function isDynamicId(id) {
    if (!id || typeof id !== 'string') return true;
    if (/^el-(?:id|tooltip|popper)-/i.test(id)) return true;
    if (/^(?:rc[_-]|ant-|_|:r[0-9a-z]+:)/i.test(id)) return true;
    if (/^[0-9a-f]{8}-[0-9a-f]{4}/i.test(id) || /^[a-z]+[-_][0-9]{4,}/i.test(id)) return true;
    return false;
  }

  function selectorFor(element) {
    if (!(element instanceof Element)) return '';
    const tag = element.tagName.toLowerCase();

    for (const attr of ['data-testid', 'data-test-id']) {
      const testId = element.getAttribute(attr);
      if (testId) return `[${attr}="${quote(testId)}"]`;
    }

    if (element.id && !isDynamicId(element.id)) return `#${CSS.escape(element.id)}`;

    const name = element.getAttribute('name');
    if (name) return `${tag}[name="${quote(name)}"]`;

    const placeholder = element.getAttribute('placeholder');
    if (placeholder) return `${tag}[placeholder="${quote(placeholder)}"]`;

    const autocomplete = element.getAttribute('autocomplete');
    if (autocomplete && autocomplete !== 'off') return `${tag}[autocomplete="${quote(autocomplete)}"]`;

    const ariaLabel = element.getAttribute('aria-label');
    if (ariaLabel) return `${tag}[aria-label="${quote(ariaLabel)}"]`;

    if (tag === 'button' && element.className && typeof element.className === 'string') {
      const cls = element.className.split(/\s+/);
      if (cls.includes('submit-btn')) return 'button.submit-btn';
    }

    const type = element.getAttribute('type');
    if (tag === 'input' && type && ['submit', 'button', 'checkbox', 'radio'].includes(type)) {
      return `${tag}[type="${quote(type)}"]`;
    }
    const parts = [];
    let node = element;
    while (node && node !== document.body && parts.length < 6) {
      let part = node.tagName.toLowerCase();
      const parent = node.parentElement;
      if (parent) {
        const siblings = Array.from(parent.children).filter((item) => item.tagName === node.tagName);
        if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
      }
      parts.unshift(part);
      node = parent;
    }
    return parts.join(' > ');
  }

  function targetFor(event) {
    const raw = event.target;
    if (!(raw instanceof Element)) return null;
    return raw.closest('input, textarea, select, button, a, [role="button"], [contenteditable="true"]') || raw;
  }

  function send(payload) {
    if (typeof window.atpRecordEvent === 'function') {
      window.atpRecordEvent(payload).catch(() => {});
    }
  }
  function handleInputTarget(target) {
    if (!target) return;
    if (
      !(target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target.isContentEditable)
    ) return;
    const isPassword = target instanceof HTMLInputElement && target.type === 'password';
    const val = isPassword ? '' : (target.isContentEditable ? target.textContent || '' : target.value);
    const selector = selectorFor(target);
    if (selector) {
      send({
        type: 'input',
        selector,
        value: val,
        is_password: isPassword,
        sensitive: isPassword,
      });
    }
  }

  // 当用户点击登录按钮或提交表单前，预先扫描表单内带有非空值的输入项（捕获浏览器自动填充）
  document.addEventListener('click', (event) => {
    const target = targetFor(event);
    if (target && (target.tagName.toLowerCase() === 'button' || target.getAttribute('type') === 'submit' || target.getAttribute('role') === 'button')) {
      const form = target.closest('form');
      if (form) {
        const inputs = form.querySelectorAll('input, textarea');
        inputs.forEach((inp) => {
          if (inp.value) {
            handleInputTarget(inp);
          }
        });
      }
    }
    const selector = target ? selectorFor(target) : '';
    if (selector) send({ type: 'click', selector });
  }, true);

  document.addEventListener('input', (event) => {
    handleInputTarget(targetFor(event));
  }, true);

  document.addEventListener('paste', (event) => {
    setTimeout(() => {
      handleInputTarget(targetFor(event));
    }, 20);
  }, true);

  document.addEventListener('change', (event) => {
    const target = targetFor(event);
    if (target instanceof HTMLSelectElement) {
      send({ type: 'select', selector: selectorFor(target), value: target.value });
    } else {
      handleInputTarget(target);
    }
  }, true);
  document.addEventListener('keydown', (event) => {
    const key = event.key;
    if (!['Enter', 'Tab', 'Escape'].includes(key)) return;
    const target = targetFor(event);
    send({ type: 'press', selector: target ? selectorFor(target) : '', key });
  }, true);
})();
"""


_PAGE_ASSERTION_SCRIPT = r"""
(() => {
  const isVisible = (el) => {
    if (!(el instanceof Element)) return false;
    const style = window.getComputedStyle(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width >= 4 && rect.height >= 4;
  };

  const isUnique = (selector) => {
    if (!selector) return false;
    try {
      const matches = document.querySelectorAll(selector);
      return matches.length === 1 && isVisible(matches[0]);
    } catch {
      return false;
    }
  };

  const quote = (value) => String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  const isDynamicId = (id) => {
    if (!id || typeof id !== 'string') return true;
    if (/^el-(?:id|tooltip|popper)-/i.test(id)) return true;
    if (/^(?:rc[_-]|ant-|_|:r[0-9a-z]+:)/i.test(id)) return true;
    if (/^[0-9a-f]{8}-[0-9a-f]{4}/i.test(id) || /^[a-z]+[-_][0-9]{4,}/i.test(id)) return true;
    return false;
  };

  const buildUniqueSelector = (el) => {
    if (!(el instanceof Element)) return '';
    const tag = el.tagName.toLowerCase();
    for (const attr of ['data-testid', 'data-test-id']) {
      const testId = el.getAttribute(attr);
      if (testId) {
        const s = `[${attr}="${quote(testId)}"]`;
        if (isUnique(s)) return s;
      }
    }
    if (el.id && !isDynamicId(el.id)) {
      const s = `#${CSS.escape(el.id)}`;
      if (isUnique(s)) return s;
    }
    const ariaLabel = el.getAttribute('aria-label');
    if (ariaLabel) {
      const s = `${tag}[aria-label="${quote(ariaLabel)}"]`;
      if (isUnique(s)) return s;
    }
    const parts = [];
    let node = el;
    while (node && node !== document.body && parts.length < 5) {
      let part = node.tagName.toLowerCase();
      if (node.id && !isDynamicId(node.id)) {
        parts.unshift(`#${CSS.escape(node.id)}`);
        const candidate = parts.join(' > ');
        if (isUnique(candidate)) return candidate;
      } else {
        const parent = node.parentElement;
        if (parent) {
          const siblings = Array.from(parent.children).filter((item) => item.tagName === node.tagName);
          if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
        }
        parts.unshift(part);
        const candidate = parts.join(' > ');
        if (isUnique(candidate)) return candidate;
      }
      node = node.parentElement;
    }
    const full = parts.join(' > ');
    return isUnique(full) ? full : '';
  };

  const cleanText = (el) => {
    if (!el) return '';
    const raw = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    if (raw.length < 2 || raw.length > 48) return '';
    if (!/\p{L}/u.test(raw)) return '';
    return raw;
  };

  const anchorCandidates = Array.from(
    document.querySelectorAll(
      '[data-testid], [data-test-id], main h1, [role="main"] h1, h1, main h2, [role="main"] h2, h2, [role="heading"], [role="alert"], main, form'
    )
  );
  let anchorSelector = '';
  for (const el of anchorCandidates) {
    if (!isVisible(el)) continue;
    const sel = buildUniqueSelector(el);
    if (sel) {
      anchorSelector = sel;
      break;
    }
  }

  const textCandidates = Array.from(
    document.querySelectorAll(
      'main h1, [role="main"] h1, main h2, [role="main"] h2, main h3, [role="heading"], h1, h2, [role="alert"], .ant-message-notice, .el-message, h3'
    )
  );
  let anchorText = '';
  for (const el of textCandidates) {
    if (!isVisible(el)) continue;
    const txt = cleanText(el);
    if (txt) {
      anchorText = txt;
      break;
    }
  }

  return {
    url: window.location.href || '',
    anchorSelector,
    anchorText,
  };
})()
"""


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
    worker_id: str | None = None
    use_storage_state: str | None = Field(default=None, max_length=128)
    save_storage_state: str | None = Field(default=None, max_length=128)

    @field_validator("start_url")
    @classmethod
    def validate_start_url(cls, value: str) -> str:
        if settings.ATP_LOCAL_MODE:
            from urllib.parse import urlsplit

            if urlsplit(value.strip()).scheme not in {"http", "https"}:
                raise ValueError("地址必须是 http 或 https URL")
            return validate_browser_request_url(value)
        return validate_http_url_syntax(value)


@dataclass
class WebRecordingSession:
    session_id: str
    owner_id: int
    start_url: str
    viewport_width: int
    viewport_height: int
    project_id: int | None = None
    browser_name: str = "chromium"
    status: str = "starting"
    error: str | None = None
    replay_steps: list[dict[str, Any]] = field(default_factory=list)
    auto_assert: bool = True
    source: str = "workbench"
    use_storage_state: str | None = None
    save_storage_state: str | None = None
    saved_storage_state: str | None = None
    recording_record_id: int | None = None
    replayed_step_count: int = 0
    is_resuming: bool = False
    _replaying_prefix: bool = False
    _pending_assert_tasks: set[asyncio.Task[Any]] = field(default_factory=set, repr=False)
    _assert_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _lifecycle_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    steps: list[dict[str, Any]] = field(default_factory=list)
    blocked_requests: list[dict[str, Any]] = field(default_factory=list)
    console_messages: list[dict[str, Any]] = field(default_factory=list)
    page_errors: list[dict[str, Any]] = field(default_factory=list)
    network_events: list[dict[str, Any]] = field(default_factory=list)
    failed_requests: list[dict[str, Any]] = field(default_factory=list)
    error_responses: list[dict[str, Any]] = field(default_factory=list)
    asset_ids: list[int] = field(default_factory=list)
    assets_persisted: bool = False
    last_page_title: str = ""
    last_dom_summary: str = ""
    artifacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    artifact_error: str | None = None
    playwright: Playwright | None = None
    browser: Browser | None = None
    context: BrowserContext | None = None
    page: Page | None = None
    artifact_dir: Path | None = None
    trace_path: Path | None = None
    har_path: Path | None = None
    report_path: Path | None = None
    trace_started: bool = False
    finished_at: float | None = None

    async def start(self) -> None:
        try:
            self.playwright = await async_playwright().start()
            display = settings.WEB_RECORDER_DISPLAY.strip() or os.environ.get("DISPLAY", "").strip()
            if sys.platform.startswith("linux") and not display:
                raise RuntimeError(
                    "Linux Web 录制需要可见的 X display；请在后端配置 WEB_RECORDER_DISPLAY，"
                    "或在本地带桌面环境启动后端"
                )
            launch_env = dict(os.environ)
            if display:
                launch_env["DISPLAY"] = display
            browser_launcher = getattr(self.playwright, self.browser_name)
            # Playwright WebKit can launch headless on Linux, but its headed
            # process may never finish startup inside the isolated Xvfb
            # recorder container. The independent Worker has no browser window
            # to expose to the user, so keep local/Windows recording visible
            # while using the supported headless path only in Linux Worker mode.
            headless = (
                self.browser_name == "webkit"
                and sys.platform.startswith("linux")
                and settings.WEB_RECORDER_MODE.strip().lower() == "worker"
            )
            self.browser = await browser_launcher.launch(headless=headless, env=launch_env)
            self.artifact_dir = Path(tempfile.mkdtemp(prefix=f"atp_web_recording_{self.session_id}_"))
            self.trace_path = self.artifact_dir / "trace.zip"
            self.har_path = self.artifact_dir / "network.har"
            self.report_path = self.artifact_dir / "report.json"
            user_agent = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
            )
            context_kwargs: dict[str, Any] = {
                "viewport": {"width": self.viewport_width, "height": self.viewport_height},
                "user_agent": user_agent,
                "record_har_path": str(self.har_path),
                "record_har_content": "omit",
                "record_har_mode": "minimal",
            }
            if self.use_storage_state and self.project_id:
                from app.worker.executors.web_lowcode_executor import (
                    _decode_storage_state,
                    _sanitize_storage_state_name,
                )

                safe_name = _sanitize_storage_state_name(self.use_storage_state)
                obj_name = f"storage-states/projects/{self.project_id}/{safe_name}.json"
                state_bytes = await asyncio.to_thread(read_bytes, obj_name)
                if not state_bytes:
                    raise RuntimeError(f"未找到可用登录态 '{safe_name}'")
                context_kwargs["storage_state"] = _decode_storage_state(state_bytes)
            self.context = await self.browser.new_context(**context_kwargs)
            tracing = getattr(self.context, "tracing", None)
            if tracing is not None:
                await tracing.start(screenshots=True, snapshots=True, sources=False)
                self.trace_started = True
            await self.context.route("**/*", self._guard_route)
            self.page = await self.context.new_page()
            if self.replay_steps:
                self.is_resuming = True
                self._replaying_prefix = True
                try:
                    await self._replay_recorded_prefix()
                finally:
                    self._replaying_prefix = False
            else:
                try:
                    await self.page.goto(self.start_url, wait_until="domcontentloaded", timeout=12_000)
                except PlaywrightTimeoutError:
                    await self.page.goto(self.start_url, wait_until="commit", timeout=10_000)
                self._append_step("goto", f"打开 {self.start_url}", {"url": self.start_url})
                if self.auto_assert:
                    with contextlib.suppress(Exception):
                        await self._capture_page_assertions()

            await self.page.expose_binding("atpRecordEvent", self._handle_binding)
            await self.page.add_init_script(_RECORDING_SCRIPT)
            # add_init_script only runs on subsequent navigations; inject immediately into the already-loaded start page and frames.
            with contextlib.suppress(Exception):
                await self.page.evaluate(_RECORDING_SCRIPT)
            for frame in getattr(self.page, "frames", []):
                if frame is not getattr(self.page, "main_frame", None):
                    with contextlib.suppress(Exception):
                        await frame.evaluate(_RECORDING_SCRIPT)
            self.page.on("framenavigated", self._handle_navigation)
            if hasattr(self.page, "on"):
                self.page.on("load", self._handle_load)
            self.page.on("console", self._handle_console)
            self.page.on("pageerror", self._handle_page_error)
            self.page.on("request", self._handle_request)
            self.page.on("requestfailed", self._handle_request_failed)
            self.page.on("response", self._handle_response)
            if hasattr(self.page, "on"):
                self.page.on("close", self._handle_page_close)
            if self.context and hasattr(self.context, "on"):
                self.context.on("close", self._handle_context_close)
            if self.browser and hasattr(self.browser, "on"):
                self.browser.on("disconnected", self._handle_browser_disconnect)
            self.status = "recording"
        except asyncio.CancelledError:
            self.finished_at = time.monotonic()
            await self.close()
            raise
        except Exception as exc:
            self.status = "error"
            self.error = _safe_text(exc, 500)
            self.finished_at = time.monotonic()
            await self.close()
            raise

    async def _replay_recorded_prefix(self) -> None:
        deadline = time.monotonic() + _REPLAY_TOTAL_BUDGET_S
        for index, step in enumerate(self.replay_steps, start=1):
            action = str(step.get("action") or "").strip()
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                async with asyncio.timeout(remaining):
                    await self._replay_single_step(action, dict(step.get("params") or {}))
            except TimeoutError as exc:
                raise RuntimeError(f"续录第 {index} 步（{action}）超出回放时间预算") from exc
            except Exception as exc:
                raise RuntimeError(f"续录第 {index} 步（{action}）失败：{_safe_text(exc, 300)}") from exc
            self.replayed_step_count += 1

    async def _replay_single_step(self, action: str, params: dict[str, Any]) -> None:
        page = self.page
        if page is None:
            raise RuntimeError("续录浏览器尚未打开")
        timeout_ms = min(max(int(params.get("timeout_ms") or 15_000), 1_000), _REPLAY_MAX_STEP_TIMEOUT_MS)
        selector = str(params.get("selector") or "").strip()

        if action == "goto" and (url := str(params.get("url") or "").strip()):
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        elif action == "click" and selector:
            await page.click(selector, timeout=timeout_ms)
        elif action == "fill" and selector:
            await page.fill(selector, str(params.get("value") or ""), timeout=timeout_ms)
        elif action == "select" and selector:
            await page.select_option(selector, value=str(params.get("value") or ""), timeout=timeout_ms)
        elif action == "wait":
            ms = min(max(int(params.get("ms", 1000)), 0), _REPLAY_MAX_WAIT_MS)
            await asyncio.sleep(ms / 1000)
        elif action == "hover" and selector:
            await page.hover(selector, timeout=timeout_ms)
        elif action == "press" and (key := str(params.get("key") or "").strip()):
            if selector:
                await page.press(selector, key, timeout=timeout_ms)
            else:
                await page.keyboard.press(key)
        elif action == "assert_visible" and selector:
            await page.locator(selector).wait_for(state="visible", timeout=min(timeout_ms, 5_000))
        elif action == "assert_text" and (value := str(params.get("text") or "").strip()):
            await page.get_by_text(value).first.wait_for(state="visible", timeout=min(timeout_ms, 5_000))
        else:
            raise ValueError(f"续录不支持该动作或缺少参数：{action or '空动作'}")

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            if self.status not in {"stopped", "error"}:
                self.status = "stopping"
                await self._flush_pending_assertions()
                if self.auto_assert:
                    await self._capture_page_assertions()
                await self._capture_page_context()
                await self._capture_and_save_storage_state()
                await self._close_unlocked()
                self.status = "stopped"
                self.finished_at = time.monotonic()

    async def _capture_and_save_storage_state(self) -> None:
        if not self.save_storage_state or not self.project_id or self.context is None:
            return
        try:
            from app.worker.executors.web_lowcode_executor import _sanitize_storage_state_name

            safe_name = _sanitize_storage_state_name(self.save_storage_state)
            state_dict = await self.context.storage_state()
            encoded = json.dumps(state_dict, ensure_ascii=False).encode("utf-8")
            obj_name = f"storage-states/projects/{self.project_id}/{safe_name}.json"
            await asyncio.to_thread(upload_bytes, obj_name, encoded, "application/json")
            self.saved_storage_state = safe_name
        except Exception as exc:
            logger.warning("保存录制登录态 '%s' 失败: %s", self.save_storage_state, exc)

    async def _close_unlocked(self) -> None:
        await self._stop_tracing()
        if self.context:
            with contextlib.suppress(Exception):
                await self.context.close()
            self.context = None
        if self.browser:
            with contextlib.suppress(Exception):
                await self.browser.close()
            self.browser = None
        if self.playwright:
            with contextlib.suppress(Exception):
                await self.playwright.stop()
            self.playwright = None
        self.page = None
        if self.status == "stopping":
            await self._persist_artifacts()
        self._cleanup_artifacts()

    async def close(self) -> None:
        async with self._lifecycle_lock:
            await self._close_unlocked()

    async def screenshot(self) -> bytes:
        if (
            self.page is None
            or getattr(self.page, "is_closed", lambda: False)()
            or self.status not in {"starting", "recording", "stopping"}
        ):
            raise RuntimeError("录制浏览器当前不可截图")
        try:
            return await self.page.screenshot(type="png")
        except Exception as exc:
            raise RuntimeError(f"录制浏览器当前不可截图: {exc}") from exc

    async def interact(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """向录制页面派发用户交互动作（点击、按键输入、滚动、导航），供云端内嵌浏览器交互。"""
        if (
            self.page is None
            or getattr(self.page, "is_closed", lambda: False)()
            or self.status not in {"starting", "recording"}
        ):
            raise RuntimeError("录制浏览器当前不可交互")

        params = params or {}
        act = str(action or "").strip().lower()
        try:
            if act == "click":
                x = float(params.get("x", 0))
                y = float(params.get("y", 0))
                button = str(params.get("button") or "left").lower()
                if button not in ("left", "right", "middle"):
                    button = "left"
                await self.page.mouse.click(x, y, button=button)  # type: ignore[arg-type]
            elif act == "type":
                text = str(params.get("text") or "")
                if text:
                    await self.page.keyboard.type(text)
            elif act == "press":
                key = str(params.get("key") or "").strip()
                if key:
                    await self.page.keyboard.press(key)
            elif act == "scroll":
                dx = float(params.get("delta_x", 0))
                dy = float(params.get("delta_y", 0))
                await self.page.mouse.wheel(dx, dy)
            elif act in ("goto", "navigate"):
                url = str(params.get("url") or "").strip()
                if url:
                    with contextlib.suppress(Exception):
                        await self.page.goto(url, wait_until="commit", timeout=12_000)
            elif act == "reload":
                with contextlib.suppress(Exception):
                    await self.page.reload(wait_until="commit", timeout=12_000)
            else:
                return {"ok": False, "error": f"不支持的交互动作: {action}"}
        except Exception as exc:
            logger.warning("页面交互动作执行失败 (action=%s): %s", action, exc)
            return {"ok": False, "error": str(exc)[:200]}

        return {"ok": True}

    def current_url(self) -> str:
        if self.page is not None and not getattr(self.page, "is_closed", lambda: False)():
            try:
                url = self.page.url
                if url.startswith(("http://", "https://")):
                    return url
            except Exception:
                pass
        for step in reversed(self.steps):
            params = step.get("params") if isinstance(step.get("params"), dict) else {}
            url = str(params.get("url") or "").strip()
            if url.startswith(("http://", "https://")):
                return url
        return self.start_url

    def _handle_page_close(self, _page: Any = None) -> None:
        if self.status in {"starting", "recording"}:
            logger.info("录制页面被外部或用户关闭，自动收敛状态: session_id=%s", self.session_id)
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.stop())
            except RuntimeError:
                pass

    def _handle_context_close(self, _context: Any = None) -> None:
        if self.status in {"starting", "recording"}:
            logger.info("录制上下文被外部或用户关闭，自动收敛状态: session_id=%s", self.session_id)
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.stop())
            except RuntimeError:
                pass

    def _handle_browser_disconnect(self, _browser: Any = None) -> None:
        if self.status in {"starting", "recording"}:
            logger.info("录制浏览器连接断开，自动收敛状态: session_id=%s", self.session_id)
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.stop())
            except RuntimeError:
                pass

    async def _guard_route(self, route: Any) -> bool:
        return await guard_browser_request(route, self.blocked_requests)

    def _append_capped(self, target: list[dict[str, Any]], value: dict[str, Any], limit: int = 200) -> None:
        if len(target) < limit:
            target.append(value)

    def _handle_console(self, message: Any) -> None:
        self._append_capped(
            self.console_messages,
            {
                "type": _safe_text(getattr(message, "type", "log"), 32),
                "text": _safe_text(getattr(message, "text", "")),
            },
            100,
        )

    def _handle_page_error(self, error: Any) -> None:
        self._append_capped(self.page_errors, {"message": _safe_text(getattr(error, "message", error))}, 100)

    def _handle_request(self, request: Any) -> None:
        self._append_capped(self.network_events, {"type": "request", **self._request_event(request)})

    def _request_event(self, request: Any, *, status: int | None = None, error: str | None = None) -> dict[str, Any]:
        event = {
            "method": _safe_text(getattr(request, "method", "GET"), 16),
            "url": sanitize_network_url(str(getattr(request, "url", ""))),
            "resource_type": _safe_text(getattr(request, "resource_type", "unknown"), 32),
        }
        if status is not None:
            event["status"] = int(status)
        if error:
            event["error"] = _safe_text(error)
        return event

    def _handle_request_failed(self, request: Any) -> None:
        failure = getattr(request, "failure", None)
        if callable(failure):
            failure = failure()
        event = self._request_event(request, error=str(failure or "request failed"))
        self._append_capped(self.failed_requests, event)
        self._append_capped(self.network_events, {"type": "request_failed", **event})

    def _handle_response(self, response: Any) -> None:
        request = getattr(response, "request", None)
        if request is None:
            return
        try:
            status = int(getattr(response, "status", 0))
        except (TypeError, ValueError):
            status = 0
        event = self._request_event(request, status=status)
        self._append_capped(self.network_events, {"type": "response", **event})
        if status >= 400:
            self._append_capped(self.error_responses, event)

    async def _stop_tracing(self) -> None:
        if not self.trace_started or self.context is None or self.trace_path is None:
            return
        tracing = getattr(self.context, "tracing", None)
        try:
            if tracing is not None:
                await tracing.stop(path=str(self.trace_path))
        except Exception as exc:
            self.artifact_error = _safe_text(f"Trace 保存失败: {exc}")
        finally:
            self.trace_started = False

    def _report_steps(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for step in self.steps:
            item = dict(step)
            params = dict(item.get("params") or {}) if isinstance(item.get("params"), dict) else {}
            if params.get("sensitive") or "敏感值" in str(item.get("name") or ""):
                params["value"] = "<redacted>"
            if "url" in params:
                params["url"] = sanitize_network_url(str(params["url"]))
            item["params"] = params
            result.append(item)
        return result

    @staticmethod
    def _report_events(events: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for event in events[:limit]:
            item = dict(event)
            if "url" in item:
                item["url"] = sanitize_network_url(str(item["url"]))
            if "error" in item:
                item["error"] = _safe_text(item["error"])
            result.append(item)
        return result

    def _report_payload(self) -> dict[str, Any]:
        return {
            "report_version": 1,
            "session_id": self.session_id,
            "status": "stopped",
            "project_id": self.project_id,
            "start_url": sanitize_network_url(self.start_url),
            "current_url": sanitize_network_url(self.current_url()),
            "browser": self.browser_name,
            "viewport": {"width": self.viewport_width, "height": self.viewport_height},
            "steps": self._report_steps(),
            "console_messages": self.console_messages[:100],
            "page_errors": self.page_errors[:100],
            "network_events": self._report_events(self.network_events, 200),
            "failed_requests": self._report_events(self.failed_requests, 100),
            "error_responses": self._report_events(self.error_responses, 100),
            "blocked_requests": self._report_events(self.blocked_requests, 100),
            "artifacts": self.artifacts,
        }

    async def _persist_artifacts(self) -> None:
        if self.artifact_dir is None:
            return
        failures: list[str] = []
        if self.har_path and self.har_path.exists():
            try:
                self.har_path.write_bytes(_sanitize_har(self.har_path.read_bytes()))
            except Exception as exc:
                failures.append(_safe_text(f"HAR 脱敏失败: {exc}"))
        specs = (
            (
                "trace",
                self.trace_path,
                "application/zip",
                f"traces/recordings/{self.project_id}/{self.session_id}/trace.zip",
            ),
            (
                "har",
                self.har_path,
                "application/json",
                f"reports/recordings/{self.project_id}/{self.session_id}/network.har",
            ),
        )
        for kind, path, content_type, object_name in specs:
            if path is None or not path.exists():
                continue
            try:
                await asyncio.to_thread(upload_file, object_name, path, content_type)
                url = await asyncio.to_thread(presigned_url, object_name)
                self.artifacts[kind] = {
                    "kind": kind,
                    "filename": path.name,
                    "content_type": content_type,
                    "size": path.stat().st_size,
                    "object_name": object_name,
                    "url": url,
                }
            except Exception as exc:
                failures.append(_safe_text(f"{kind} 上传失败: {exc}"))
        if self.report_path is not None:
            try:
                self.report_path.write_text(
                    json.dumps(self._report_payload(), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                object_name = f"reports/recordings/{self.project_id}/{self.session_id}/report.json"
                await asyncio.to_thread(upload_file, object_name, self.report_path, "application/json")
                url = await asyncio.to_thread(presigned_url, object_name)
                self.artifacts["report"] = {
                    "kind": "report",
                    "filename": self.report_path.name,
                    "content_type": "application/json",
                    "size": self.report_path.stat().st_size,
                    "object_name": object_name,
                    "url": url,
                }
            except Exception as exc:
                failures.append(_safe_text(f"运行报告上传失败: {exc}"))
        if failures:
            self.artifact_error = "; ".join(filter(None, [self.artifact_error, *failures]))[:1000]

    def _cleanup_artifacts(self) -> None:
        if self.artifact_dir is not None:
            shutil.rmtree(self.artifact_dir, ignore_errors=True)
            self.artifact_dir = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.session_id,
            "status": self.status,
            "start_url": self.start_url,
            "current_url": self.current_url(),
            "browser": self.browser_name,
            "project_id": self.project_id,
            "viewport_width": self.viewport_width,
            "viewport_height": self.viewport_height,
            "steps": self.steps,
            "blocked_requests": self.blocked_requests[-100:],
            "console_messages": self.console_messages[-100:],
            "page_errors": self.page_errors[-100:],
            "network_events": self.network_events[-200:],
            "failed_requests": self.failed_requests[-100:],
            "error_responses": self.error_responses[-100:],
            "asset_ids": self.asset_ids,
            "artifacts": self.artifacts,
            "artifact_error": self.artifact_error,
            "error": self.error,
            "replayed_step_count": self.replayed_step_count,
            "is_resuming": self.is_resuming,
            "auto_assert": self.auto_assert,
            "source": self.source,
            "use_storage_state": self.use_storage_state,
            "save_storage_state": self.save_storage_state,
            "saved_storage_state": self.saved_storage_state,
            "recording_record_id": self.recording_record_id,
            "assets_persisted": self.assets_persisted,
            "page_title": self.last_page_title,
            "dom_summary": self.last_dom_summary,
        }

    async def _capture_page_context(self) -> None:
        if (
            self.page is None
            or getattr(self.page, "is_closed", lambda: False)()
            or not callable(getattr(self.page, "evaluate", None))
        ):
            return
        try:
            ctx = await self.page.evaluate(
                """() => {
                    const title = (document.title || '').trim();
                    const text = (document.body && document.body.innerText) ? document.body.innerText : '';
                    const lines = text.split(/\\n+/).map(s => s.trim()).filter(s => s.length >= 2 && s.length <= 80);
                    const unique = Array.from(new Set(lines)).slice(0, 25);
                    return { title, summary: unique.join('\\n').slice(0, 1200) };
                }"""
            )
            if isinstance(ctx, dict):
                self.last_page_title = str(ctx.get("title") or "").strip()[:120]
                self.last_dom_summary = str(ctx.get("summary") or "").strip()[:1200]
        except Exception:
            pass

    def _append_assertion_step(self, action: str, name: str, params: dict[str, Any]) -> None:
        for existing in reversed(self.steps):
            if existing.get("action") in {"goto", "click", "fill", "select", "press"}:
                break
            if existing.get("action") == action and existing.get("params") == params:
                return
        self._append_step(action, name, params)

    async def _probe_dom_assertions(self) -> dict[str, str]:
        if (
            not self.auto_assert
            or self.page is None
            or getattr(self.page, "is_closed", lambda: False)()
            or not callable(getattr(self.page, "evaluate", None))
        ):
            return {}
        try:
            result = await self.page.evaluate(_PAGE_ASSERTION_SCRIPT)
        except Exception:
            return {}
        if not isinstance(result, dict):
            return {}
        return {
            "url": str(result.get("url") or "").strip(),
            "anchorSelector": str(result.get("anchorSelector") or "").strip(),
            "anchorText": str(result.get("anchorText") or "").strip(),
        }

    async def _capture_page_assertions(self) -> None:
        async with self._assert_lock:
            probed = await self._probe_dom_assertions()
            if not probed:
                return
            selector = probed.get("anchorSelector", "")
            if selector:
                self._append_assertion_step("assert_visible", f"断言可见 {selector}", {"selector": selector})
            text = probed.get("anchorText", "")
            if text:
                self._append_assertion_step("assert_text", f"断言文本 {text}", {"text": text})

    def _schedule_page_assertions(self, delay: float = 0.2) -> None:
        if not self.auto_assert or self.status != "recording" or self._replaying_prefix:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        async def _run() -> None:
            try:
                if delay > 0:
                    await asyncio.sleep(delay)
                if self.status == "recording" and not self._replaying_prefix:
                    await self._capture_page_assertions()
            except asyncio.CancelledError:
                return
            except Exception:
                return

        task = loop.create_task(_run())
        self._pending_assert_tasks.add(task)
        task.add_done_callback(self._pending_assert_tasks.discard)

    async def _flush_pending_assertions(self) -> None:
        tasks = list(self._pending_assert_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._pending_assert_tasks.clear()

    def _handle_load(self, _page: Any = None) -> None:
        self._schedule_page_assertions(delay=0.05)

    def _handle_navigation(self, frame: Frame) -> None:
        if self.page is None or frame != self.page.main_frame:
            return
        url = frame.url
        if not url.startswith(("http://", "https://")):
            return
        if self.steps and self.steps[-1].get("action") == "goto" and self.steps[-1].get("params", {}).get("url") == url:
            return
        if self.is_resuming and not self.steps:
            last_replayed_url = ""
            for step in reversed(self.replay_steps):
                if step.get("action") == "goto" or (step.get("params") or {}).get("url"):
                    last_replayed_url = str((step.get("params") or {}).get("url") or "").strip()
                    if last_replayed_url:
                        break
            if not last_replayed_url:
                last_replayed_url = self.start_url
            if url.rstrip("/") == last_replayed_url.rstrip("/"):
                return
        self._append_step("goto", f"打开 {url}", {"url": url})
        if self.auto_assert and not self._replaying_prefix:
            self._schedule_page_assertions(delay=0.25)

    def _handle_binding(self, _source: object, payload: Any) -> None:
        if isinstance(payload, dict):
            self._append_event(payload)

    def _append_event(self, event: dict[str, Any]) -> None:
        event_type = str(event.get("type") or "")
        selector = str(event.get("selector") or "").strip()
        if event_type == "click" and selector:
            self._append_step("click", f"点击 {selector}", {"selector": selector})
        elif event_type == "input" and selector:
            is_pwd = bool(event.get("is_password") or event.get("sensitive"))
            # Browser clients may be stale or bypassed; never retain a password value.
            value = "" if is_pwd else str(event.get("value") or "")
            name = "输入敏感值（请手动填写）" if is_pwd else f"输入 {selector}"
            params = {"selector": selector, "value": value}
            if (
                self.steps
                and self.steps[-1].get("action") == "fill"
                and self.steps[-1].get("params", {}).get("selector") == selector
            ):
                self.steps[-1]["params"] = params
                self.steps[-1]["name"] = name
            else:
                self._append_step("fill", name, params)
        elif event_type == "select" and selector:
            value = str(event.get("value") or "")
            self._append_step("select", f"选择 {selector}", {"selector": selector, "value": value})
        elif event_type == "press":
            key = str(event.get("key") or "Enter")
            self._append_step("press", f"按键 {key}", {"key": key, "selector": selector})

    def _append_step(self, action: str, name: str, params: dict[str, Any]) -> None:
        self.steps.append({"action": action, "name": name, "params": params})


class WebRecordingManager:
    retention_seconds = 300.0

    def __init__(self) -> None:
        self.sessions: dict[str, WebRecordingSession] = {}
        self.lock = asyncio.Lock()

    def _prune_finished(self) -> None:
        cutoff = time.monotonic() - self.retention_seconds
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
            session = WebRecordingSession(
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


def _recording_http_error(exc: WebRecordingTransportError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def _session_from_snapshot(snapshot: dict[str, Any], owner_id: int) -> WebRecordingSession:
    """Rebuild the persistence-only part of a remote session on the API side."""
    return WebRecordingSession(
        session_id=str(snapshot.get("id") or ""),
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
    configured_mode = settings.WEB_RECORDER_MODE.strip().lower()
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
            status for item in await list_recording_workers() if (status := _recording_worker_status(item)) is not None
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
        validator = validate_browser_request_url if settings.ATP_LOCAL_MODE else validate_public_http_url
        payload.start_url = await asyncio.to_thread(validator, payload.start_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await assert_project_access(db, user, payload.project_id, ProjectRole.editor)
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
    if settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            return await remote_manager.start(payload.model_dump(), user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
    session = await manager.start(payload, user.id)
    return session.snapshot()


_PERSIST_LOCKS: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def _get_persist_lock(session_id: str) -> asyncio.Lock:
    """Serialize concurrent GET poll and POST /stop finalization for the same session."""
    lock = _PERSIST_LOCKS.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _PERSIST_LOCKS[session_id] = lock
    return lock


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
    async with _get_persist_lock(session.session_id):
        if session.status not in {"stopped", "error"}:
            return session.snapshot()
        if session.recording_record_id is not None and session.assets_persisted and not force_record_upsert:
            return session.snapshot()
        if _is_async_db_session(db):
            existing = await get_recording_record_by_session(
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
            await _persist_recorded_assets(db, session)
        snapshot = session.snapshot()
        if _is_async_db_session(db):
            try:
                record = await upsert_web_recording_record(db, snapshot, owner_id=owner_id)
                if record is not None:
                    session.recording_record_id = record.id
                    snapshot = {**snapshot, "recording_record_id": record.id}
            except Exception as exc:
                logger.warning("持久化 Web 录制记录失败 (session=%s): %s", session.session_id, exc)
        return snapshot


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
    await assert_project_access(db, user, raw_pid, ProjectRole.editor)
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
            logger.warning("保存桌面端录制登录态失败: %s", exc)
    session = _session_from_snapshot(normalized, user.id)
    if _is_async_db_session(db):
        return await _persist_terminal_recording(db, session, user.id, force_record_upsert=True)
    return session.snapshot()


@router.get("/{session_id}")
async def get_recording(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            snapshot = await remote_manager.get(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        if snapshot.get("status") in {"stopped", "error"} and _is_async_db_session(db):
            session = _session_from_snapshot(snapshot, user.id)
            return await _persist_terminal_recording(db, session, user.id)
        return snapshot
    session = manager.get(session_id, user.id)
    if session.status in {"stopped", "error"} and session.recording_record_id is None and _is_async_db_session(db):
        return await _persist_terminal_recording(db, session, user.id)
    return session.snapshot()


@router.post("/{session_id}/screenshot", response_class=Response)
async def capture_recording_screenshot(session_id: str, user: User = Depends(get_current_user)):
    if settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            data = await remote_manager.screenshot(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})
    session = manager.get(session_id, user.id)
    try:
        data = await session.screenshot()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})


class WebRecordingInteractIn(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


@router.post("/{session_id}/interact")
async def interact_recording_page(
    session_id: str,
    body: WebRecordingInteractIn,
    user: User = Depends(get_current_user),
):
    """向云端录制页面下发用户交互动作（点击坐标、输入文字、按键、滚动、导航等）。"""
    if settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            return await remote_manager.interact(session_id, user.id, body.action, body.params)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
    session = manager.get(session_id, user.id)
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
    if settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            snapshot = await remote_manager.stop(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        session = _session_from_snapshot(snapshot, user.id)
        return await _persist_terminal_recording(db, session, user.id, force_record_upsert=True)
    session = manager.get(session_id, user.id)
    await session.stop()
    return await _persist_terminal_recording(db, session, user.id, force_record_upsert=True)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording(
    session_id: str,
    user: User = Depends(get_current_user),
) -> None:
    """终止并清理当前用户的实时 Web 录制会话。"""
    if settings.WEB_RECORDER_MODE.strip().lower() == "worker":
        try:
            await remote_manager.delete(session_id, user.id)
        except WebRecordingTransportError as exc:
            raise _recording_http_error(exc) from exc
        return None
    await manager.delete(session_id, user.id)
    return None


async def close_all_recordings() -> None:
    await manager.close_all()
