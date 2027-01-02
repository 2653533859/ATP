"""Web 录制包 - Playwright 录制会话生命周期、前缀回放与产物持久化。

可被测试 monkeypatch 的符号通过 ``app.api.v1.web_recordings`` 模块访问。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.async_api import Browser, BrowserContext, Frame, Page, Playwright
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

import app.api.v1.web_recordings as _wr
from app.core.minio_client import read_bytes, upload_bytes
from app.core.url_security import validate_http_url_syntax
from app.services.web_locators import locator_action, web_locator
from app.services.web_network_guard import guard_browser_request, sanitize_network_url

from .sanitize import (
    _PAGE_ASSERTION_SCRIPT,
    _RECORDING_SCRIPT,
    _safe_text,
    _sanitize_har,
)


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
    trial_only: bool = False
    _trial_timer: asyncio.TimerHandle | None = field(default=None, repr=False)
    _trial_stop_task: asyncio.Task[Any] | None = field(default=None, repr=False)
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
        if self.trial_only:
            self.auto_assert = False
            self.save_storage_state = None
        try:
            self.playwright = await _wr.async_playwright().start()
            display = _wr.settings.WEB_RECORDER_DISPLAY.strip() or os.environ.get("DISPLAY", "").strip()
            if _wr.sys.platform.startswith("linux") and not display:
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
                and _wr.sys.platform.startswith("linux")
                and _wr.settings.WEB_RECORDER_MODE.strip().lower() == "worker"
            )
            self.browser = await browser_launcher.launch(headless=headless, env=launch_env)
            if not self.trial_only:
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
                **({"ignore_https_errors": True} if _wr.settings.OUTBOUND_ALLOW_PRIVATE_NETWORKS else {}),
            }
            if not self.trial_only:
                context_kwargs.update(
                    record_har_path=str(self.har_path), record_har_content="omit", record_har_mode="minimal"
                )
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
            if tracing is not None and not self.trial_only:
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
                if not self.trial_only:
                    self._append_step("goto", f"打开 {self.start_url}", {"url": self.start_url})
                if self.auto_assert:
                    with contextlib.suppress(Exception):
                        await self._capture_page_assertions()

            if not self.trial_only:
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
            self._renew_trial_timeout()
        except asyncio.CancelledError:
            self.finished_at = _wr.time.monotonic()
            await self.close()
            raise
        except Exception as exc:
            self.status = "error"
            self.error = _safe_text(exc, 500)
            self.finished_at = _wr.time.monotonic()
            await self.close()
            raise

    async def _replay_recorded_prefix(self) -> None:
        deadline = _wr.time.monotonic() + _wr._REPLAY_TOTAL_BUDGET_S
        for index, step in enumerate(self.replay_steps, start=1):
            action = str(step.get("action") or "").strip()
            try:
                remaining = deadline - _wr.time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                async with _wr.asyncio.timeout(remaining):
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
        timeout_ms = min(max(int(params.get("timeout_ms") or 15_000), 1_000), _wr._REPLAY_MAX_STEP_TIMEOUT_MS)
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
            ms = min(max(int(params.get("ms", 1000)), 0), _wr._REPLAY_MAX_WAIT_MS)
            await _wr.asyncio.sleep(ms / 1000)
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

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            if self.status not in {"stopped", "error"}:
                self.status = "stopping"
                if not self.trial_only:
                    await self._flush_pending_assertions()
                    if self.auto_assert and (not self.is_resuming or self.steps):
                        await self._capture_page_assertions()
                    await self._capture_page_context()
                    await self._capture_and_save_storage_state()
                await self._close_unlocked()
                self.status = "stopped"
                self.finished_at = _wr.time.monotonic()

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
            _wr.logger.warning("保存录制登录态 '%s' 失败: %s", self.save_storage_state, exc)

    async def _close_unlocked(self) -> None:
        if self._trial_timer:
            self._trial_timer.cancel()
            self._trial_timer = None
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
        if self.status == "stopping" and not self.trial_only:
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
            if self.trial_only and act != "trial_step":
                return {"ok": False, "error": "试跑会话不支持录制操作"}
            if act == "insert_assertion":
                kind = params.get("kind")
                value = params.get("value")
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
                step_action = params.get("action")
                step_params = params.get("params")
                if not isinstance(step_action, str) or not isinstance(step_params, dict):
                    return {"ok": False, "error": "请提供有效的步骤和参数"}
                if self.status != "recording" or self._replaying_prefix:
                    return {"ok": False, "error": "当前浏览器尚未就绪"}
                self._replaying_prefix = True
                self._renew_trial_timeout()
                try:
                    if step_action == "goto":
                        url = str(step_params.get("url") or "").strip()
                        validate_http_url_syntax(url)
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
                if not url:
                    return {"ok": False, "error": "缺少导航 URL"}
                validate_http_url_syntax(url)
                await self.page.goto(url, wait_until="commit", timeout=12_000)
            elif act == "reload":
                await self.page.reload(wait_until="commit", timeout=12_000)
            else:
                return {"ok": False, "error": f"不支持的交互动作: {action}"}
        except Exception as exc:
            _wr.logger.warning("页面交互动作执行失败 (action=%s): %s", action, exc)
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
            _wr.logger.info("录制页面被外部或用户关闭，自动收敛状态: session_id=%s", self.session_id)
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.stop())
            except RuntimeError:
                pass

    def _handle_context_close(self, _context: Any = None) -> None:
        if self.status in {"starting", "recording"}:
            _wr.logger.info("录制上下文被外部或用户关闭，自动收敛状态: session_id=%s", self.session_id)
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.stop())
            except RuntimeError:
                pass

    def _handle_browser_disconnect(self, _browser: Any = None) -> None:
        if self.status in {"starting", "recording"}:
            _wr.logger.info("录制浏览器连接断开，自动收敛状态: session_id=%s", self.session_id)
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
                await asyncio.to_thread(_wr.upload_file, object_name, path, content_type)
                url = await asyncio.to_thread(_wr.presigned_url, object_name)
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
                await asyncio.to_thread(_wr.upload_file, object_name, self.report_path, "application/json")
                url = await asyncio.to_thread(_wr.presigned_url, object_name)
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
        if self.is_resuming and not self.steps:
            return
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
        if self.trial_only or self._replaying_prefix:
            return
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
        if self.trial_only or self._replaying_prefix:
            return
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
