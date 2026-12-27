"""Standalone local Playwright Web UI interactive recorder for ATP-Desktop."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit

from atp_device_engine.web_locators import locator_action, web_locator
from atp_device_engine.web_runner import check_playwright_runtime, resolve_chromium_executable

# Keep the standalone engine and server in sync via test_web_recording_replay_limits.
_REPLAY_MAX_WAIT_MS = 60_000
_REPLAY_MAX_STEP_TIMEOUT_MS = 60_000
_REPLAY_TOTAL_BUDGET_S = 25.0

_RECORDING_SCRIPT = (Path(__file__).resolve().parent / "web_recorder_injected.js").read_text(encoding="utf-8").strip()

_PAGE_ASSERTION_SCRIPT = (
    (Path(__file__).resolve().parent / "web_recorder_assertion.js").read_text(encoding="utf-8").strip()
)


class LocalWebRecorderUnavailableError(RuntimeError):
    """Raised when local desktop Playwright Chromium cannot start Web recording."""


class LocalWebRecordingStartError(RuntimeError):
    """Raised when the browser starts but the requested page cannot be prepared."""


def _sanitize_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return raw[:500]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    except Exception:
        return raw[:500]


@dataclass
class LocalWebRecordingSession:
    session_id: str
    start_url: str
    project_id: int | None = None
    browser_name: str = "chromium"
    viewport_width: int = 1280
    viewport_height: int = 720
    replay_steps: list[dict[str, Any]] = field(default_factory=list)
    auto_assert: bool = True
    source: str = "workbench"
    headless: bool = False
    storage_state: dict[str, Any] | None = None
    save_storage_state: str | None = None
    captured_storage_state: dict[str, Any] | None = None
    saved_storage_state: str | None = None
    browsers_path: str | Path | None = None
    playwright_factory: Callable[[], Any] | None = None

    status: str = "starting"
    error: str | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    blocked_requests: list[dict[str, Any]] = field(default_factory=list)
    console_messages: list[dict[str, Any]] = field(default_factory=list)
    page_errors: list[dict[str, Any]] = field(default_factory=list)
    network_events: list[dict[str, Any]] = field(default_factory=list)
    failed_requests: list[dict[str, Any]] = field(default_factory=list)
    error_responses: list[dict[str, Any]] = field(default_factory=list)
    asset_ids: list[int] = field(default_factory=list)
    assets_persisted: bool = False
    artifacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    artifact_error: str | None = None
    replayed_step_count: int = 0
    is_resuming: bool = False
    recording_record_id: int | None = None
    last_page_title: str = ""
    last_dom_summary: str = ""
    finished_at: float | None = None

    _playwright_cm: Any = field(default=None, repr=False)
    _playwright: Any = field(default=None, repr=False)
    _browser: Any = field(default=None, repr=False)
    _context: Any = field(default=None, repr=False)
    _page: Any = field(default=None, repr=False)
    _lifecycle_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _assert_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    trial_only: bool = False
    _trial_timer: asyncio.TimerHandle | None = field(default=None, repr=False)
    _trial_stop_task: asyncio.Task[Any] | None = field(default=None, repr=False)
    _replaying_prefix: bool = False

    def _schedule_trial_stop(self) -> asyncio.Task[Any]:
        task = asyncio.create_task(self.stop())
        self._trial_stop_task = task
        task.add_done_callback(
            lambda done: setattr(self, "_trial_stop_task", None) if self._trial_stop_task is done else None
        )
        return task

    def _renew_trial_timeout(self) -> None:
        if self._trial_timer:
            self._trial_timer.cancel()
            self._trial_timer = None
        if self.trial_only and self.status == "recording":
            # 浏览器异常关闭或退出请求丢失时也能回收资源。普通录制不启用此计时器。
            self._trial_timer = asyncio.get_running_loop().call_later(300, self._schedule_trial_stop)

    async def start(self) -> None:
        repeated = re.match(r"^((?:https?:?//)+)(.+)$", self.start_url.strip(), re.IGNORECASE)
        if repeated:
            tokens = re.findall(r"(https?):?//", repeated.group(1), re.IGNORECASE)
            if tokens:
                self.start_url = f"{tokens[-1].lower()}://{repeated.group(2)}"
        else:
            self.start_url = self.start_url.strip()
        if self.trial_only:
            self.auto_assert = False
            self.save_storage_state = None
        if self.browser_name.strip().lower() != "chromium":
            raise LocalWebRecorderUnavailableError(f"桌面端仅内置 Chromium，{self.browser_name} 自动切换回服务端录制")
        if self.playwright_factory is None:
            available, exe_path, reason = check_playwright_runtime(self.browsers_path)
            if not available or not exe_path:
                raise LocalWebRecorderUnavailableError(reason or "本地 Playwright Chromium 不可用")
        else:
            resolved_exe = resolve_chromium_executable(self.browsers_path)
            exe_path = str(resolved_exe) if resolved_exe else ""

        try:
            if self.playwright_factory is not None:
                self._playwright_cm = self.playwright_factory()
            else:
                from playwright.async_api import async_playwright

                self._playwright_cm = async_playwright()
            self._playwright = await self._playwright_cm.start()
            launch_kwargs: dict[str, Any] = {
                "headless": bool(self.headless),
                "args": ["--no-sandbox"],
            }
            if exe_path:
                launch_kwargs["executable_path"] = exe_path
            self._browser = await self._playwright.chromium.launch(**launch_kwargs)
            ctx_kwargs: dict[str, Any] = {
                "viewport": {"width": self.viewport_width, "height": self.viewport_height},
                "ignore_https_errors": True,
            }
            if isinstance(self.storage_state, dict) and self.storage_state:
                ctx_kwargs["storage_state"] = self.storage_state
            self._context = await self._browser.new_context(**ctx_kwargs)
            if not self.trial_only:
                if hasattr(self._context, "expose_binding"):
                    await self._context.expose_binding("atpRecordEvent", self._handle_binding)
                if hasattr(self._context, "add_init_script"):
                    await self._context.add_init_script(_RECORDING_SCRIPT)
            self._page = await self._context.new_page()
        except asyncio.CancelledError:
            await self.close()
            raise
        except Exception as exc:
            await self.close()
            raise LocalWebRecorderUnavailableError(f"启动本地录制浏览器失败: {exc}") from exc

        try:
            if self.replay_steps:
                self.is_resuming = True
                self._replaying_prefix = True
                try:
                    await self._replay_recorded_prefix()
                finally:
                    self._replaying_prefix = False
            else:
                from playwright.async_api import TimeoutError

                try:
                    await self._page.goto(self.start_url, wait_until="domcontentloaded", timeout=12_000)
                except TimeoutError:
                    await self._page.goto(self.start_url, wait_until="commit", timeout=10_000)
                if not self.trial_only:
                    self._append_step("goto", f"打开 {self.start_url}", {"url": self.start_url})
                if self.auto_assert:
                    await self._capture_page_assertions()

            if not self.trial_only:
                if not hasattr(self._context, "expose_binding"):
                    await self._page.expose_binding("atpRecordEvent", self._handle_binding)
                if not hasattr(self._context, "add_init_script"):
                    await self._page.add_init_script(_RECORDING_SCRIPT)
                with contextlib.suppress(Exception):
                    await self._page.evaluate(_RECORDING_SCRIPT)
                for frame in getattr(self._page, "frames", []):
                    if frame is not getattr(self._page, "main_frame", None):
                        with contextlib.suppress(Exception):
                            await frame.evaluate(_RECORDING_SCRIPT)
            self._attach_page_listeners(self._page)
            if hasattr(self._context, "on"):
                self._context.on("page", self._handle_new_page)
                self._context.on("close", self._handle_context_close)
            if hasattr(self._browser, "on"):
                self._browser.on("disconnected", self._handle_browser_disconnect)
            if self.save_storage_state:
                await self._capture_storage_state()
            self.status = "recording"
            self._renew_trial_timeout()
        except asyncio.CancelledError:
            self.finished_at = time.monotonic()
            await self.close()
            raise
        except Exception as exc:
            self.status = "error"
            self.error = str(exc)[:500]
            self.finished_at = time.monotonic()
            await self.close()
            raise LocalWebRecordingStartError(self.error) from exc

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
                raise RuntimeError(f"续录第 {index} 步（{action}）失败：{str(exc)[:300]}") from exc
            self.replayed_step_count += 1

    async def _replay_single_step(self, action: str, params: dict[str, Any]) -> None:
        page = self._page
        if page is None:
            raise RuntimeError("续录浏览器尚未打开")
        timeout_ms = min(max(int(params.get("timeout_ms") or 15_000), 1_000), _REPLAY_MAX_STEP_TIMEOUT_MS)
        selector = str(params.get("selector") or "").strip()

        if action == "goto" and (url := str(params.get("url") or "").strip()):
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        elif action == "click" and selector:
            await locator_action(page, params, "click", timeout=timeout_ms)
        elif action == "fill" and selector:
            await locator_action(page, params, "fill", str(params.get("value") or ""), timeout=timeout_ms)
        elif action == "select" and selector:
            await locator_action(
                page, params, "select_option", value=str(params.get("value") or ""), timeout=timeout_ms
            )
        elif action == "wait":
            ms = min(max(int(params.get("ms", 1000)), 0), _REPLAY_MAX_WAIT_MS)
            await asyncio.sleep(ms / 1000)
        elif action == "hover" and selector:
            await locator_action(page, params, "hover", timeout=timeout_ms)
        elif action == "press" and (key := str(params.get("key") or "").strip()):
            if selector:
                await locator_action(page, params, "press", key, timeout=timeout_ms)
            else:
                await page.keyboard.press(key)
        elif action == "assert_visible" and selector:
            await web_locator(page, params).wait_for(state="visible", timeout=min(timeout_ms, 5_000))
        elif action == "assert_text" and (value := str(params.get("text") or "").strip()):
            await page.get_by_text(value).first.wait_for(state="visible", timeout=min(timeout_ms, 5_000))
        else:
            raise ValueError(f"续录不支持该动作或缺少参数：{action or '空动作'}")

    async def screenshot(self) -> bytes:
        if (
            self._page is None
            or getattr(self._page, "is_closed", lambda: False)()
            or self.status
            not in {
                "starting",
                "recording",
                "stopping",
            }
        ):
            raise RuntimeError("本地录制浏览器当前不可截图")
        return await self._page.screenshot(type="png")

    async def interact(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if (
            self._page is None
            or getattr(self._page, "is_closed", lambda: False)()
            or self.status
            not in {
                "starting",
                "recording",
            }
        ):
            raise RuntimeError("本地录制浏览器当前不可交互")
        p = params or {}
        act = str(action or "").strip().lower()
        try:
            if self.trial_only and act != "trial_step":
                return {"ok": False, "error": "试跑会话不支持录制操作"}
            if act == "insert_assertion":
                kind = p.get("kind")
                value = p.get("value")
                if kind not in ("assert_text", "assert_visible") or not isinstance(value, str):
                    return {"ok": False, "error": "不支持的断言"}
                value = value.strip()
                if not value or len(value) > 1024 or self.status != "recording":
                    return {"ok": False, "error": "请在录制期间填写有效的断言内容"}
                field_name = "text" if kind == "assert_text" else "selector"
                label = "断言文本" if field_name == "text" else "断言可见"
                self._append_step(kind, f"{label} {value[:80]}", {field_name: value})
                return {"ok": True}
            if act == "trial_step":
                step_action = p.get("action")
                step_params = p.get("params")
                if not isinstance(step_action, str) or not isinstance(step_params, dict):
                    return {"ok": False, "error": "请提供有效的步骤和参数"}
                if self.status != "recording" or self._replaying_prefix:
                    return {"ok": False, "error": "当前浏览器尚未就绪"}
                self._replaying_prefix = True
                self._renew_trial_timeout()
                try:
                    if step_action == "goto":
                        url = str(step_params.get("url") or "").strip()
                        parsed = urlsplit(url)
                        if parsed.scheme not in ("http", "https") or not parsed.hostname:
                            return {"ok": False, "error": "请使用 HTTP 或 HTTPS 网址"}
                    if step_action == "wait":
                        # 试跑与编辑器一致，独立于续录前缀的时间预算。
                        ms = int(step_params.get("ms", 1000))
                        if not 100 <= ms <= 30_000:
                            return {"ok": False, "error": "试跑等待时间应为 100 至 30000 毫秒"}
                        await asyncio.sleep(ms / 1000)
                    else:
                        await self._replay_single_step(step_action, step_params)
                except Exception:
                    # Playwright 报错可能包含输入值，避免把表单内容写入日志或回传。
                    return {"ok": False, "error": "试跑失败，请检查页面状态、定位符和步骤参数"}
                finally:
                    self._replaying_prefix = False
                    self._renew_trial_timeout()
                return {"ok": True}
            if act == "click":
                x = float(p.get("x", 0))
                y = float(p.get("y", 0))
                btn = str(p.get("button") or "left").lower()
                if btn not in {"left", "right", "middle"}:
                    btn = "left"
                await self._page.mouse.click(x, y, button=btn)
            elif act == "type":
                text = str(p.get("text") or "")
                if text:
                    await self._page.keyboard.type(text)
            elif act == "press":
                key = str(p.get("key") or "").strip()
                if key:
                    await self._page.keyboard.press(key)
            elif act == "scroll":
                await self._page.mouse.wheel(float(p.get("delta_x", 0)), float(p.get("delta_y", 0)))
            elif act in {"goto", "navigate"}:
                url = str(p.get("url") or "").strip()
                if url:
                    with contextlib.suppress(Exception):
                        await self._page.goto(url, wait_until="commit", timeout=12_000)
            elif act == "reload":
                with contextlib.suppress(Exception):
                    await self._page.reload(wait_until="commit", timeout=12_000)
            else:
                return {"ok": False, "error": f"不支持的交互动作: {action}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:200]}
        return {"ok": True}

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            if self.status not in {"stopped", "error"}:
                self.status = "stopping"
                if not self.trial_only:
                    if self.auto_assert and (not self.is_resuming or self.steps):
                        await self._capture_page_assertions()
                    await self._capture_page_context()
                    await self._capture_storage_state()
                await self._close_unlocked()
                self.status = "stopped"
                self.finished_at = time.monotonic()

    async def _capture_storage_state(self) -> None:
        if not self.save_storage_state or self._context is None:
            return
        with contextlib.suppress(Exception):
            state_dict = await self._context.storage_state()
            if isinstance(state_dict, dict):
                self.captured_storage_state = state_dict

    async def close(self) -> None:
        async with self._lifecycle_lock:
            await self._close_unlocked()

    async def _close_unlocked(self) -> None:
        if self._trial_timer:
            self._trial_timer.cancel()
            self._trial_timer = None
        if self._context is not None:
            with contextlib.suppress(Exception):
                await self._context.close()
            self._context = None
        if self._browser is not None:
            with contextlib.suppress(Exception):
                await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            with contextlib.suppress(Exception):
                await self._playwright.stop()
            self._playwright = None
        self._page = None

    async def _capture_page_assertions(self) -> None:
        if not self.auto_assert or self._page is None or getattr(self._page, "is_closed", lambda: False)():
            return
        async with self._assert_lock:
            with contextlib.suppress(Exception):
                res = await self._page.evaluate(_PAGE_ASSERTION_SCRIPT)
                if isinstance(res, dict):
                    sel = str(res.get("anchorSelector") or "").strip()
                    txt = str(res.get("anchorText") or "").strip()
                    if sel:
                        self._append_assertion("assert_visible", f"断言可见 {sel}", {"selector": sel})
                    if txt:
                        self._append_assertion("assert_text", f"断言文本 {txt}", {"text": txt})

    async def _capture_page_context(self) -> None:
        if self._page is None or getattr(self._page, "is_closed", lambda: False)():
            return
        with contextlib.suppress(Exception):
            ctx = await self._page.evaluate(
                """() => ({
                    title: (document.title || '').trim(),
                    summary: ((document.body && document.body.innerText) || '').slice(0, 1200)
                })"""
            )
            if isinstance(ctx, dict):
                self.last_page_title = str(ctx.get("title") or "").strip()[:120]
                self.last_dom_summary = str(ctx.get("summary") or "").strip()[:1200]

    def _attach_page_listeners(self, page: Any) -> None:
        if page is None or not hasattr(page, "on"):
            return
        if not self.trial_only:
            page.on("framenavigated", lambda frame: self._handle_navigation(frame, page))
            page.on("console", self._handle_console)
            page.on("pageerror", self._handle_page_error)
            page.on("response", self._handle_response)
            page.on("requestfailed", self._handle_request_failed)
        page.on("close", lambda _p=None: self._handle_page_close(page))

    def _handle_new_page(self, page: Any) -> None:
        self._page = page
        self._attach_page_listeners(page)
        if self.trial_only:
            return
        with contextlib.suppress(RuntimeError):
            loop = asyncio.get_running_loop()
            loop.create_task(self._inject_script_on_page(page))

    async def _inject_script_on_page(self, page: Any) -> None:
        with contextlib.suppress(Exception):
            await page.evaluate(_RECORDING_SCRIPT)

    def _schedule_stop_on_window_close(self) -> None:
        if self.status not in {"starting", "recording"}:
            return
        with contextlib.suppress(RuntimeError):
            loop = asyncio.get_running_loop()
            loop.create_task(self.stop())

    def _handle_page_close(self, closed_page: Any = None) -> None:
        if self._context is not None and hasattr(self._context, "pages"):
            remaining = [
                p for p in self._context.pages if p is not closed_page and not getattr(p, "is_closed", lambda: False)()
            ]
            if remaining:
                self._page = remaining[-1]
                return
        self._schedule_stop_on_window_close()

    def _handle_context_close(self, _context: Any = None) -> None:
        self._schedule_stop_on_window_close()

    def _handle_browser_disconnect(self, _browser: Any = None) -> None:
        self._schedule_stop_on_window_close()

    def _handle_navigation(self, frame: Any, page: Any = None) -> None:
        if self.trial_only or self._replaying_prefix:
            return
        target_page = page or self._page
        if target_page is None or frame != getattr(target_page, "main_frame", None):
            return
        url = str(getattr(frame, "url", "") or "")
        if not url.startswith(("http://", "https://")):
            return
        if self.steps and self.steps[-1].get("action") == "goto" and self.steps[-1].get("params", {}).get("url") == url:
            return
        self._append_step("goto", f"打开 {url}", {"url": url})
        if self.save_storage_state:
            with contextlib.suppress(RuntimeError):
                loop = asyncio.get_running_loop()
                loop.create_task(self._capture_storage_state())

    def _handle_binding(self, _source: object, payload: Any) -> None:
        if self.trial_only or self._replaying_prefix:
            return
        if not isinstance(payload, dict):
            return
        etype = str(payload.get("type") or "")
        sel = str(payload.get("selector") or "").strip()
        if etype == "click" and sel:
            self._append_step("click", f"点击 {sel}", {"selector": sel})
        elif etype == "input" and sel:
            is_pwd = bool(payload.get("is_password") or payload.get("sensitive"))
            val = "" if is_pwd else str(payload.get("value") or "")
            name = "输入敏感值（请手动填写）" if is_pwd else f"输入 {sel}"
            params = {"selector": sel, "value": val}
            if (
                self.steps
                and self.steps[-1].get("action") == "fill"
                and self.steps[-1].get("params", {}).get("selector") == sel
            ):
                self.steps[-1]["params"] = params
                self.steps[-1]["name"] = name
            else:
                self._append_step("fill", name, params)
        elif etype == "select" and sel:
            self._append_step("select", f"选择 {sel}", {"selector": sel, "value": str(payload.get("value") or "")})
        elif etype == "press":
            key = str(payload.get("key") or "Enter")
            self._append_step("press", f"按键 {key}", {"key": key, "selector": sel})

    def _handle_console(self, message: Any) -> None:
        if len(self.console_messages) < 100:
            self.console_messages.append(
                {
                    "type": str(getattr(message, "type", "log"))[:32],
                    "text": str(getattr(message, "text", ""))[:500],
                }
            )

    def _handle_page_error(self, error: Any) -> None:
        if len(self.page_errors) < 100:
            self.page_errors.append({"message": str(getattr(error, "message", error))[:500]})

    def _handle_request_failed(self, request: Any) -> None:
        if len(self.failed_requests) < 100:
            self.failed_requests.append(
                {
                    "method": str(getattr(request, "method", "GET"))[:16],
                    "url": _sanitize_url(str(getattr(request, "url", ""))),
                }
            )

    def _handle_response(self, response: Any) -> None:
        request = getattr(response, "request", None)
        if request is None:
            return
        try:
            st = int(getattr(response, "status", 0))
        except (TypeError, ValueError):
            st = 0
        event = {
            "type": "response",
            "method": str(getattr(request, "method", "GET"))[:16],
            "url": _sanitize_url(str(getattr(request, "url", ""))),
            "status": st,
        }
        if len(self.network_events) < 200:
            self.network_events.append(event)
        if st >= 400 and len(self.error_responses) < 100:
            self.error_responses.append(event)

    def _append_step(self, action: str, name: str, params: dict[str, Any]) -> None:
        self.steps.append({"action": action, "name": name, "params": params})

    def _append_assertion(self, action: str, name: str, params: dict[str, Any]) -> None:
        for existing in reversed(self.steps):
            if existing.get("action") in {"goto", "click", "fill", "select", "press"}:
                break
            if existing.get("action") == action and existing.get("params") == params:
                return
        self._append_step(action, name, params)

    def current_url(self) -> str:
        if self._page is not None and not getattr(self._page, "is_closed", lambda: False)():
            try:
                u = str(self._page.url or "")
                if u.startswith(("http://", "https://")):
                    return u
            except Exception:
                pass
        return self.start_url

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.session_id,
            "trial_only": self.trial_only,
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
            "save_storage_state": self.save_storage_state,
            "saved_storage_state": self.saved_storage_state,
            "recording_record_id": self.recording_record_id,
            "page_title": self.last_page_title,
            "dom_summary": self.last_dom_summary,
            "recorder_mode": "desktop_local",
            "headless": bool(self.headless),
        }


class LocalWebRecorderManager:
    """In-process Playwright recording session manager hosted by ATP-Desktop gateway."""

    retention_seconds = 300.0

    def __init__(
        self,
        *,
        browsers_path: str | Path | None = None,
        capacity: int = 2,
        playwright_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.browsers_path = browsers_path
        self.capacity = max(1, int(capacity))
        self.playwright_factory = playwright_factory
        self.sessions: dict[str, LocalWebRecordingSession] = {}
        self.lock = asyncio.Lock()

    def _prune_finished(self) -> None:
        cutoff = time.monotonic() - self.retention_seconds
        expired = [
            sid for sid, sess in self.sessions.items() if sess.finished_at is not None and sess.finished_at < cutoff
        ]
        for sid in expired:
            self.sessions.pop(sid, None)

    def active_count(self) -> int:
        self._prune_finished()
        return sum(1 for sess in self.sessions.values() if sess.status in {"starting", "recording", "stopping"})

    def has_session(self, session_id: str) -> bool:
        self._prune_finished()
        return session_id in self.sessions

    def get(self, session_id: str) -> LocalWebRecordingSession:
        self._prune_finished()
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError(f"录制会话不存在: {session_id}")
        return session

    async def start(
        self,
        *,
        start_url: str,
        project_id: int | None = None,
        browser: str = "chromium",
        viewport_width: int = 1280,
        viewport_height: int = 720,
        replay_steps: list[dict[str, Any]] | None = None,
        auto_assert: bool = True,
        source: str = "workbench",
        trial_only: bool = False,
        headless: bool | None = None,
        storage_state: dict[str, Any] | None = None,
        save_storage_state: str | None = None,
    ) -> LocalWebRecordingSession:
        resolved_headless = (
            bool(headless)
            if headless is not None
            else (os.environ.get("ATP_DESKTOP_RECORDER_HEADLESS") or "").strip().lower() in {"1", "true", "yes", "on"}
        )
        async with self.lock:
            self._prune_finished()
            if self.active_count() >= self.capacity:
                raise LocalWebRecorderUnavailableError("桌面本机录制会话已达上限，已切换回服务端执行")
            session = LocalWebRecordingSession(
                session_id=f"local-{uuid.uuid4().hex}",
                start_url=start_url,
                project_id=project_id,
                browser_name=browser,
                viewport_width=viewport_width,
                viewport_height=viewport_height,
                replay_steps=list(replay_steps or []),
                auto_assert=auto_assert,
                source=source,
                trial_only=trial_only,
                headless=resolved_headless,
                storage_state=storage_state,
                save_storage_state=save_storage_state,
                browsers_path=self.browsers_path,
                playwright_factory=self.playwright_factory,
            )
            self.sessions[session.session_id] = session
        try:
            await session.start()
        except (asyncio.CancelledError, Exception):
            self.sessions.pop(session.session_id, None)
            raise
        return session

    async def delete(self, session_id: str) -> None:
        session = self.get(session_id)
        await session.stop()
        self.sessions.pop(session_id, None)

    async def close_all(self) -> None:
        sessions = list(self.sessions.values())
        await asyncio.gather(*(s.stop() for s in sessions), return_exceptions=True)
        self.sessions.clear()
