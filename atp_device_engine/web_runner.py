"""Standalone local Playwright Web UI lowcode runner for ATP-Desktop."""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
import time
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

from atp_device_engine.web_locators import locator_action, web_locator
from atp_device_engine.lowcode_runner import replace_vars_in_params, resolve_device_step
from atp_device_engine.models import RunSummary, StepEvent
from atp_device_engine.sink import ExecutionSink
from atp_device_engine.step_screenshot import screenshot_address

logger = logging.getLogger(__name__)

_SERVER_ONLY_ACTIONS = frozenset(
    {"visual_assert", "assert_visual_element", "upload", "download", "save_storage_state", "page_object"}
)
_WAIT_SLICE_MS = 250
# 与独立部署的 web_lowcode_executor 保持一致，只为导航首帧留出绘制时间。
_NAVIGATION_RETRY_SECONDS = 2.0
_NAVIGATION_RETRY_DELAYS = (0.08, 0.16, 0.25, 0.25, 0.25, 0.25, 0.25)


class LocalWebUnavailableError(RuntimeError):
    """Raised before execution when local Playwright/Chromium cannot run the job."""


class WebRunCancelledError(Exception):
    """Raised when cooperative run cancellation is signaled."""


def _frozen_resources_dir() -> Path | None:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent.parent
    return None


def _chromium_executable_candidates(browser_root: Path) -> list[Path]:
    """Return possible Chromium executable paths inside one ``ms-playwright`` root."""
    if not browser_root.is_dir():
        return []
    candidates: list[Path] = []
    if sys.platform.startswith("win"):
        patterns = ("chromium-*/chrome-win64/chrome.exe", "chromium-*/chrome-win/chrome.exe")
    elif sys.platform == "darwin":
        patterns = (
            "chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
            "chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium",
        )
    else:
        patterns = ("chromium-*/chrome-linux*/chrome",)
    for pattern in patterns:
        candidates.extend(sorted(browser_root.glob(pattern), reverse=True))
    return [path for path in candidates if path.is_file()]


def resolve_playwright_browsers_dir(explicit_path: str | Path | None = None) -> Path | None:
    """Resolve directory containing Playwright Chromium binaries (bundled first, then user cache)."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    for env_key in ("ATP_DESKTOP_PLAYWRIGHT_BROWSERS_PATH", "PLAYWRIGHT_BROWSERS_PATH"):
        raw = (os.environ.get(env_key) or "").strip()
        if raw:
            candidates.append(Path(raw))

    frozen_res = _frozen_resources_dir()
    if frozen_res is not None:
        candidates.append(frozen_res / "playwright-browsers")
        candidates.append(Path(sys.executable).resolve().parent / "playwright-browsers")

    repo_res = Path(__file__).resolve().parent.parent / "desktop" / "resources" / "playwright-browsers"
    candidates.append(repo_res)

    if sys.platform.startswith("win"):
        local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        candidates.append(local_app / "ms-playwright")
    elif sys.platform == "darwin":
        candidates.append(Path.home() / "Library" / "Caches" / "ms-playwright")
    else:
        xdg_cache = (os.environ.get("XDG_CACHE_HOME") or "").strip()
        candidates.append((Path(xdg_cache) if xdg_cache else (Path.home() / ".cache")) / "ms-playwright")

    for candidate in candidates:
        if _chromium_executable_candidates(candidate):
            return candidate
    return None


def resolve_chromium_executable(browsers_dir: str | Path | None = None) -> Path | None:
    """Locate a concrete bundled or cached Chromium executable."""
    root = resolve_playwright_browsers_dir(browsers_dir)
    if root is None:
        return None
    matches = _chromium_executable_candidates(root)
    return matches[0] if matches else None


def check_playwright_runtime(browsers_dir: str | Path | None = None) -> tuple[bool, str | None, str | None]:
    """Check whether local ``playwright`` package and Chromium binary are usable."""
    if importlib.util.find_spec("playwright") is None:
        return False, None, "未检测到本地 Playwright 运行时"
    exe = resolve_chromium_executable(browsers_dir)
    if exe is None:
        return False, None, "未检测到内置或本地 Chromium 浏览器内核"
    return True, str(exe), None


def _resolve_web_goto_url(raw_url: str, context_vars: dict[str, Any]) -> str:
    candidate = str(raw_url or "").strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        base = (
            str(
                context_vars.get("web_base_url")
                or context_vars.get("WEB_BASE_URL")
                or context_vars.get("base_url")
                or context_vars.get("BASE_URL")
                or ""
            )
            .strip()
            .rstrip("/")
        )
        if base:
            return f"{base}{candidate}"
    return candidate


def _execute_single_web_step(
    page: Any,
    *,
    action: str,
    params: dict[str, Any],
    timeout_ms: int,
    cancel_check: Callable[[], bool] | None,
) -> dict[str, Any]:
    if action == "goto":
        url = str(params.get("url") or "").strip()
        if not url:
            return {"success": False, "error": "缺少跳转 URL"}
        page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
        return {"success": True, "data": {"url": page.url}}

    if action == "click":
        selector = str(params.get("selector") or "").strip()
        if not selector:
            return {"success": False, "error": "点击步骤缺少选择器"}
        locator_action(page, params, "click", timeout=timeout_ms)
        return {"success": True}

    if action == "fill":
        selector = str(params.get("selector") or "").strip()
        value = str(params.get("value") or "")
        if not selector:
            return {"success": False, "error": "输入步骤缺少选择器"}
        locator_action(page, params, "fill", value, timeout=timeout_ms)
        return {"success": True}

    if action == "assert_text":
        text = params.get("text")
        if not isinstance(text, str) or not text.strip():
            return {"success": False, "error": "文本断言不能为空"}
        try:
            page.locator(f"text={text}").wait_for(state="visible", timeout=timeout_ms)
            return {"success": True}
        except Exception:
            body_text = page.inner_text("body")
            if text in body_text:
                return {"success": True}
            return {"success": False, "error": f"页面中未找到文本: {text}"}

    if action == "assert_visible":
        selector = str(params.get("selector") or "").strip()
        if not selector:
            return {"success": False, "error": "可见断言步骤缺少选择器"}
        try:
            web_locator(page, params).wait_for(state="visible", timeout=timeout_ms)
            return {"success": True}
        except Exception:
            return {"success": False, "error": f"元素不可见: {selector}"}

    if action == "wait":
        try:
            total_ms = max(0, int(params.get("ms", 1000)))
        except (TypeError, ValueError):
            total_ms = 1000
        remaining = total_ms
        while remaining > 0:
            if cancel_check is not None and cancel_check():
                raise WebRunCancelledError("用户取消执行")
            chunk = min(remaining, _WAIT_SLICE_MS)
            time.sleep(chunk / 1000.0)
            remaining -= chunk
        return {"success": True}

    if action == "screenshot":
        return {"success": True, "data": {"manual_screenshot": True}}

    if action == "select":
        value = str(params.get("value") or "")
        locator_action(page, params, "select_option", value, timeout=timeout_ms)
        return {"success": True}

    if action == "press":
        key = str(params.get("key") or "Enter")
        selector = str(params.get("selector") or "").strip()
        if selector:
            locator_action(page, params, "press", key, timeout=timeout_ms)
        else:
            page.keyboard.press(key)
        return {"success": True}

    if action == "hover":
        selector = str(params.get("selector") or "").strip()
        if not selector:
            return {"success": False, "error": "悬停步骤缺少选择器"}
        locator_action(page, params, "hover", timeout=timeout_ms)
        return {"success": True}

    return {"success": False, "error": f"未知操作类型: {action}"}


def _asset_ready(params: dict[str, Any]) -> bool:
    if params.get("element_asset_id") is None:
        return True
    selectors = params.get("_asset_selectors")
    return bool(
        params.get("element_asset_version")
        and isinstance(selectors, list)
        and selectors
        and all(isinstance(item, str) and item.strip() for item in selectors)
        and params.get("selector") == selectors[0]
    )


def _execute_step_with_fallbacks(
    page: Any,
    *,
    action: str,
    params: dict[str, Any],
    timeout_ms: int,
    cancel_check: Callable[[], bool] | None,
) -> dict[str, Any]:
    if not _asset_ready(params):
        return {"success": False, "error": "元素资产缺少有效的定位器快照"}
    selectors = params.get("_asset_selectors")
    try:
        first_res = _execute_single_web_step(
            page,
            action=action,
            params=params,
            timeout_ms=timeout_ms,
            cancel_check=cancel_check,
        )
    except WebRunCancelledError:
        raise
    except Exception as exc:
        first_res = {"success": False, "error": str(exc).strip() or type(exc).__name__}

    if first_res.get("success") or not isinstance(selectors, list) or len(selectors) <= 1:
        return first_res

    for idx, fallback_sel in enumerate(selectors[1:], start=1):
        if cancel_check is not None and cancel_check():
            raise WebRunCancelledError("用户取消执行")
        retry_params = {**params, "selector": fallback_sel}
        try:
            retry_res = _execute_single_web_step(
                page,
                action=action,
                params=retry_params,
                timeout_ms=timeout_ms,
                cancel_check=cancel_check,
            )
        except WebRunCancelledError:
            raise
        except Exception as exc:
            retry_res = {"success": False, "error": str(exc).strip() or type(exc).__name__}
        if retry_res.get("success"):
            retry_res["data"] = {**(retry_res.get("data") or {}), "fallback_locator_index": idx}
            return retry_res
    return first_res


def _validate_local_web_capability(
    steps: list[dict[str, Any]], cfg: dict[str, Any], browsers_dir: str | Path | None
) -> Path:
    browser_name = str(cfg.get("browser") or "chromium").strip().lower()
    if browser_name != "chromium":
        raise LocalWebUnavailableError(f"桌面端仅内置 Chromium，{browser_name} 自动切换回服务端执行")
    if cfg.get("browser_matrix") is not None or cfg.get("parameterized_matrix") or cfg.get("dataset_id"):
        raise LocalWebUnavailableError("矩阵用例由服务端执行")
    if cfg.get("save_storage_state"):
        raise LocalWebUnavailableError("保存登录态需服务端执行")
    storage_state = cfg.get("_resolved_storage_state")
    if cfg.get("use_storage_state") and (not isinstance(storage_state, dict) or not storage_state):
        raise LocalWebUnavailableError("登录态快照需由服务端加载，已切换回服务端执行")
    for step in steps:
        action = str(step.get("action") or "").strip()
        if action in _SERVER_ONLY_ACTIONS:
            raise LocalWebUnavailableError(f"步骤动作 {action} 依赖服务端资源，已切换回服务端执行")
        raw_step_params = step.get("params")
        step_params: dict[str, Any] = raw_step_params if isinstance(raw_step_params, dict) else {}
        if not _asset_ready(step_params):
            raise LocalWebUnavailableError("未展开的元素资产步骤需由服务端解析，已切换回服务端执行")

    available, exe_path, reason = check_playwright_runtime(browsers_dir)
    if not available or not exe_path:
        raise LocalWebUnavailableError(reason or "本地 Playwright Chromium 不可用")
    return Path(exe_path)


def _looks_unpainted(data: bytes) -> bool:
    """单色背景或仅有细加载条时再取一帧。遇到复杂图像就停止统计颜色。"""
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as frame:
            colors = frame.getcolors(maxcolors=256)
            return colors is not None and any(count >= frame.width * frame.height * 0.995 for count, _ in colors)
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def _take_screenshot(
    page: Any,
    run_id: int,
    step_index: int,
    uploader: Callable[[int, bytes], str | None],
    *,
    after_navigation: bool,
    cancel_check: Callable[[], bool] | None,
) -> str | None:
    """导航后仅重取未绘制的帧，上传重试复用原图和步骤编号。"""

    def capture(**options: Any) -> bytes | None:
        try:
            frame = page.screenshot(type="png", **options)
            if frame:
                return frame
            logger.warning("Empty screenshot for run %s step %s", run_id, step_index)
        except Exception as exc:
            logger.warning("Screenshot capture failed for run %s step %s: %s", run_id, step_index, type(exc).__name__)
        return None

    # 首次采集保留 Playwright 本身的超时，冷启动和字体加载不占用补拍时间。
    screenshot_bytes = capture()
    if after_navigation:
        deadline = time.monotonic() + _NAVIGATION_RETRY_SECONDS
        for delay in _NAVIGATION_RETRY_DELAYS:
            if screenshot_bytes and not _looks_unpainted(screenshot_bytes):
                break
            if time.monotonic() + delay >= deadline:
                break
            time.sleep(delay)
            if cancel_check is not None and cancel_check():
                return None
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms <= 0:
                break
            screenshot_bytes = capture(timeout=remaining_ms) or screenshot_bytes

    if not screenshot_bytes:
        return None
    upload_deadline = time.monotonic() + _NAVIGATION_RETRY_SECONDS
    for attempt in range(2 if after_navigation else 1):
        if attempt and (time.monotonic() >= upload_deadline or (cancel_check is not None and cancel_check())):
            break
        try:
            url = screenshot_address(uploader(step_index, screenshot_bytes))
            if url:
                return url
            logger.warning("Screenshot upload returned no URL for run %s step %s", run_id, step_index)
        except Exception as exc:
            logger.warning("Screenshot upload failed for run %s step %s: %s", run_id, step_index, type(exc).__name__)
    return None


def execute_web_lowcode_case(
    *,
    run_id: int,
    steps: list[dict[str, Any]],
    config: dict[str, Any],
    sink: ExecutionSink,
    extra_vars: dict[str, Any] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    screenshot_uploader: Callable[[int, bytes], str | None] | None = None,
    browsers_path: str | Path | None = None,
    playwright_factory: Callable[[], Any] | None = None,
) -> RunSummary:
    """Execute a Web UI lowcode case locally using bundled Playwright Chromium."""
    cfg = dict(config or {})
    if cancel_check is not None and cancel_check():
        summary = RunSummary(status="cancelled", duration_ms=0, error_message="用户取消执行")
        sink.on_finish(run_id, summary)
        return summary
    planned = [resolve_device_step(step, "web") for step in steps]
    active = [step for step in planned if step is not None]

    def skip(index: int) -> None:
        sink.on_step(
            run_id,
            StepEvent(
                step_index=index,
                name=str(steps[index].get("name") or f"step_{index}"),
                status="skipped",
                error_message="步骤已禁用或未选择 Web 平台",
                duration_ms=0,
                idempotency_key=f"client-step:{run_id}:{index}",
            ),
        )

    if not active:
        for i in range(len(steps)):
            skip(i)
        summary = RunSummary(
            status="skipped" if steps else "error",
            duration_ms=0,
            error_message="全部步骤已跳过，没有执行有效步骤" if steps else "低代码用例未配置任何步骤",
            summary={
                "executed_steps": 0,
                "total_steps": len(steps),
                **({"warning": "all_steps_skipped"} if steps else {}),
            },
        )
        sink.on_finish(run_id, summary)
        return summary
    exe_path = _validate_local_web_capability(active, cfg, browsers_path)

    raw_viewport = cfg.get("viewport")
    viewport_cfg: dict[str, Any] = raw_viewport if isinstance(raw_viewport, dict) else {}
    viewport_w = int(viewport_cfg.get("width") or 1280)
    viewport_h = int(viewport_cfg.get("height") or 720)
    try:
        timeout_sec = max(1, int(cfg.get("timeout", 60)))
    except (TypeError, ValueError):
        timeout_sec = 60
    step_timeout_ms = timeout_sec * 1000
    headless = bool(cfg.get("headless", True))
    context_vars = {str(k): v for k, v in (extra_vars or {}).items()}

    if playwright_factory is None:
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise LocalWebUnavailableError(f"无法加载本地 Playwright: {exc}") from exc
        playwright_factory = sync_playwright

    total_start = time.monotonic()
    network_events: list[dict[str, Any]] = []
    console_events: list[dict[str, Any]] = []
    all_passed = True
    was_cancelled = False
    error_message: str | None = None

    try:
        pw_cm = playwright_factory()
        pw = pw_cm.__enter__()
    except Exception as exc:
        raise LocalWebUnavailableError(f"初始化本地 Playwright 引擎失败: {exc}") from exc

    browser = None
    context = None
    try:
        launch_kwargs: dict[str, Any] = {
            "executable_path": str(exe_path),
            "headless": headless,
            "args": ["--no-sandbox"],
        }
        try:
            browser = pw.chromium.launch(**launch_kwargs)
            ctx_kwargs: dict[str, Any] = {
                "viewport": {"width": viewport_w, "height": viewport_h},
                "ignore_https_errors": bool(cfg.get("ignore_https_errors", True)),
            }
            if cfg.get("locale"):
                ctx_kwargs["locale"] = str(cfg["locale"])
            if cfg.get("user_agent"):
                ctx_kwargs["user_agent"] = str(cfg["user_agent"])
            if cfg.get("device_scale_factor") is not None:
                ctx_kwargs["device_scale_factor"] = float(cfg["device_scale_factor"])
            if cfg.get("use_storage_state"):
                ctx_kwargs["storage_state"] = cfg["_resolved_storage_state"]
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()
        except Exception as exc:
            raise LocalWebUnavailableError(f"启动本地 Chromium 浏览器失败: {exc}") from exc

        if hasattr(page, "on"):

            def _on_response(resp: Any) -> None:
                if len(network_events) < 200:
                    network_events.append({"type": "response", "status": resp.status, "url": resp.url})

            def _on_console(msg: Any) -> None:
                if len(console_events) < 200:
                    console_events.append({"type": msg.type, "text": msg.text})

            page.on("response", _on_response)
            page.on("console", _on_console)

        for idx, step_def in enumerate(planned):
            if cancel_check is not None and cancel_check():
                was_cancelled = True
                all_passed = False
                error_message = "用户取消执行"
                break

            if step_def is None:
                skip(idx)
                continue
            step_start = time.monotonic()
            action = str(step_def.get("action") or "").strip()
            step_name = str(step_def.get("name") or f"{action}_{idx}")
            raw_params = dict(step_def.get("params") or {})
            params = replace_vars_in_params(raw_params, context_vars)
            if action == "goto" and isinstance(params.get("url"), str):
                params["url"] = _resolve_web_goto_url(params["url"], context_vars)
            persisted_params = {k: v for k, v in params.items() if not str(k).startswith("_")}

            step_status = "passed"
            step_error: str | None = None
            response_data: dict[str, Any] | None = None
            try:
                res = _execute_step_with_fallbacks(
                    page,
                    action=action,
                    params=params,
                    timeout_ms=step_timeout_ms,
                    cancel_check=cancel_check,
                )
                response_data = res.get("data") if isinstance(res.get("data"), dict) else None
                if not res.get("success"):
                    step_status = "failed"
                    step_error = str(res.get("error") or "步骤执行失败")[:2000]
                    all_passed = False
            except WebRunCancelledError as exc:
                step_status = "error"
                step_error = str(exc)
                was_cancelled = True
                all_passed = False
                error_message = str(exc)
            except Exception as exc:
                step_status = "failed"
                step_error = (str(exc).strip() or type(exc).__name__)[:2000]
                all_passed = False

            screenshot_url: str | None = None
            if screenshot_uploader is not None:
                screenshot_url = _take_screenshot(
                    page,
                    run_id,
                    idx,
                    screenshot_uploader,
                    after_navigation=action == "goto" and step_status == "passed",
                    cancel_check=cancel_check,
                )
            if action == "screenshot" and step_status == "passed" and not screenshot_url:
                step_status = "failed"
                step_error = "截图生成或保存失败"
                all_passed = False

            step_duration_ms = int((time.monotonic() - step_start) * 1000)
            sink.on_step(
                run_id,
                StepEvent(
                    step_index=idx,
                    name=step_name,
                    status=step_status,
                    duration_ms=step_duration_ms,
                    request_data={"action": action, "params": persisted_params},
                    response_data=response_data,
                    screenshot_url=screenshot_url,
                    error_message=step_error,
                    idempotency_key=f"client-step:{run_id}:{idx}",
                ),
            )
            if was_cancelled or step_status in {"failed", "error"}:
                if step_status in {"failed", "error"} and not error_message:
                    error_message = step_error
                break
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        try:
            pw_cm.__exit__(None, None, None)
        except Exception:
            pass

    if not was_cancelled and cancel_check is not None and cancel_check():
        was_cancelled = True
        error_message = "用户取消执行"
    duration_ms = int((time.monotonic() - total_start) * 1000)
    final_status = "cancelled" if was_cancelled else ("passed" if all_passed else "failed")
    summary = RunSummary(
        status=final_status,
        duration_ms=duration_ms,
        error_message=error_message,
        summary={
            "execution_target": "client",
            "browser": "chromium",
            "chromium_executable": str(exe_path),
            "network_events": network_events,
            "console_events": console_events,
        },
    )
    sink.on_finish(run_id, summary)
    return summary
