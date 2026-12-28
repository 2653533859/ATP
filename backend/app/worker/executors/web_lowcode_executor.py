"""
Web UI 低代码执行器（Playwright 直接 API 调用）

支持的操作类型：
  - goto: 跳转 URL
  - click: 点击元素
  - fill: 输入文本
  - assert_text: 断言页面包含文本
  - assert_visible: 断言元素可见
  - wait: 等待指定时间（毫秒）
  - screenshot: 手动截图
  - select: 下拉选择
  - press: 按下键盘按键
  - hover: 鼠标悬停

步骤数据结构（存储在 config.steps 数组中）:
  {
    "action": "goto",
    "name": "打开首页",
    "params": { "url": "https://example.com" }
  }
"""

import asyncio
import copy
import json
import logging
import re
import shutil
import tempfile
import time
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PIL import Image
from playwright.async_api import async_playwright, Page, Browser, BrowserContext
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.minio_client import download_file, read_bytes, upload_bytes, upload_file, presigned_url
from app.services.gif_recorder import generate_and_upload_run_gif
from app.services.web_locators import locator_action, web_locator
from app.services.step_variables import render_step_params, render_step_text
from app.models.case import RunStatus, StepResult, TestCase, TestRun
from app.services.execution_run_leases import check_case_action
from app.models.project import Module
from app.models.web_assets import WebElementAsset, WebPageObject, WebVisualBaseline
from app.services.web_element_resolution import (
    asset_selectors as _asset_selectors,  # noqa: F401 - 兼容原执行器的工具入口
    locator_to_selector as _locator_to_selector,  # noqa: F401
    bind_web_element,
    parse_web_asset_id,
)
from app.services.web_visuals import VisualCompareError, compare_png_bytes
from app.services.web_matrix import WebMatrixError, build_web_matrix
from app.services.dataset_execution import redact_execution_evidence
from app.services.web_network_guard import (
    guard_browser_request,
    sanitize_network_url,
)
from app.services.web_run_control import clear_cancel_request, is_cancel_requested
from app.services.step_result_collector import StepResultBatchCollector
from app.services.browser_pool import acquire_browser_context, release_browser_context
from app.services.runtime_locator_healer import is_locator_failure, runtime_locator_healer
from app.services.url_resolver import resolve_relative_url
from app.worker.executors.events import safe_publish_run_event as _safe_publish

logger = logging.getLogger(__name__)

WEB_FILE_PROJECT_PREFIX = "web-files/projects/"
SAFE_FILE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
# 与独立打包的 atp_device_engine.web_runner 保持一致，只为导航首帧留出绘制时间。
_NAVIGATION_RETRY_SECONDS = 2.0
_NAVIGATION_RETRY_DELAYS = (0.08, 0.16, 0.25, 0.25, 0.25, 0.25, 0.25)


class WebRunCancelled(Exception):
    """The user requested cooperative cancellation of a Web run."""


async def _raise_if_cancel_requested(run_id: int) -> None:
    await check_case_action()
    if await asyncio.to_thread(is_cancel_requested, run_id):
        raise WebRunCancelled("用户取消执行")


async def _await_with_cancel(
    run_id: int,
    operation: Coroutine[Any, Any, Any],
    browser: Browser | None = None,
    *,
    on_wait: Callable[[], Awaitable[None]] | None = None,
) -> Any:
    try:
        await _raise_if_cancel_requested(run_id)
    except BaseException:
        operation.close()
        raise
    task = asyncio.create_task(operation)
    try:
        while not task.done():
            done, _pending = await asyncio.wait({task}, timeout=0.25)
            if done:
                break
            is_connected = getattr(browser, "is_connected", None)
            if callable(is_connected) and not is_connected():
                raise RuntimeError("浏览器进程已断开")
            await _raise_if_cancel_requested(run_id)
            # 复用首次慢操作轮询，避免为每一步启动并发使用同一会话的定时器。
            if on_wait is not None:
                await on_wait()
                on_wait = None
        return await task
    except BaseException:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise


def _sanitize_network_url(url: str) -> str:
    return sanitize_network_url(url)


def _format_exception_message(exc: Exception) -> str:
    message = str(exc).strip()
    return message if message else type(exc).__name__


def _replace_vars(text: str, context: dict[str, Any]) -> str:
    return render_step_text(text, context)


def _replace_vars_in_params(params: dict, context: dict[str, Any]) -> dict:
    return render_step_params(params, context)


async def _resolve_element_asset(
    db: AsyncSession, case: TestCase, params: dict
) -> tuple[dict, WebElementAsset | None, str | None]:
    """Resolve an optional project-scoped element asset without exposing internal fields."""
    raw_asset_id = params.get("element_asset_id")
    if raw_asset_id is None:
        if "_asset_selectors" in params or "_asset_locators" in params:
            params = {k: v for k, v in params.items() if k not in {"_asset_selectors", "_asset_locators"}}
        return params, None, None
    try:
        asset_id = parse_web_asset_id(raw_asset_id)
    except (TypeError, ValueError):
        return params, None, "元素资产 ID 无效"

    asset = await db.get(WebElementAsset, asset_id)
    if asset is None:
        return params, None, "元素资产不存在"
    module = await db.get(Module, case.module_id)
    if module is None or module.project_id != asset.project_id:
        return params, None, "元素资产不属于当前项目"
    try:
        return bind_web_element(params, asset), asset, None
    except ValueError as exc:
        return params, asset, str(exc)


async def _prepare_web_params(db: AsyncSession, case: TestCase, raw_params: dict, context: dict):
    """先查当前项目的资产，再一次性渲染原始输入和资产的定位文本。"""
    asset_id = raw_params.get("element_asset_id")
    if isinstance(asset_id, str):
        raw_params = {**raw_params, "element_asset_id": _replace_vars(asset_id, context)}
    bound, asset, error = await _resolve_element_asset(db, case, raw_params)
    return _replace_vars_in_params(bound, context), asset, error


_STORAGE_STATE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _sanitize_storage_state_name(raw_name: Any) -> str:
    name = str(raw_name or "").strip()
    if name.lower() in {"true", "1", ""}:
        return "default"
    if not _STORAGE_STATE_NAME_RE.match(name) or ".." in name:
        raise ValueError("登录态凭证名称格式非法")
    return name


def _decode_storage_state(data: bytes) -> dict[str, Any]:
    state = json.loads(data)
    fields = ("cookies", "origins")
    if (
        not isinstance(state, dict)
        or not any(field in state for field in fields)
        or not all(isinstance(state.get(field, []), list) for field in fields)
    ):
        raise ValueError("登录态内容格式无效")
    return state


async def _mark_element_asset_failed(db: AsyncSession, asset: WebElementAsset | None, reason: str | None) -> None:
    if asset is None or not reason:
        return
    asset.last_failed_at = datetime.now(timezone.utc)
    asset.last_failure_reason = reason[:2000]
    await db.commit()


async def _clear_element_asset_failure(db: AsyncSession, asset: WebElementAsset | None) -> None:
    if asset is None or (asset.last_failed_at is None and asset.last_failure_reason is None):
        return
    asset.last_failed_at = None
    asset.last_failure_reason = None
    await db.commit()


def _looks_unpainted(data: bytes) -> bool:
    """单色背景或仅有细加载条时再取一帧。遇到复杂图像就停止统计颜色。"""
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as frame:
            colors = frame.getcolors(maxcolors=256)
            return colors is not None and any(count >= frame.width * frame.height * 0.995 for count, _ in colors)
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


async def _take_screenshot(
    page: Page, run_id: int, step_index: int, *, after_navigation: bool = False
) -> tuple[str | None, bytes | None]:
    """导航后仅重取未绘制的帧。页面本身为纯色时仍保留最后一张有效截图。"""

    async def capture(**options: Any) -> bytes | None:
        try:
            frame = await page.screenshot(type="png", **options)
            if frame:
                return frame
            logger.warning("Empty screenshot for run %s step %s", run_id, step_index)
        except Exception as exc:
            logger.warning("Screenshot capture failed for run %s step %s: %s", run_id, step_index, type(exc).__name__)
        return None

    # 首次采集保留 Playwright 本身的超时，冷启动和字体加载不占用补拍时间。
    screenshot_bytes = await capture()
    if after_navigation:
        deadline = time.monotonic() + _NAVIGATION_RETRY_SECONDS
        for delay in _NAVIGATION_RETRY_DELAYS:
            if screenshot_bytes and not await asyncio.to_thread(_looks_unpainted, screenshot_bytes):
                break
            if time.monotonic() + delay >= deadline:
                break
            await asyncio.sleep(delay)
            await _raise_if_cancel_requested(run_id)
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms <= 0:
                break
            screenshot_bytes = await capture(timeout=remaining_ms) or screenshot_bytes

    if not screenshot_bytes:
        return None, None
    obj_name = f"screenshots/runs/{run_id}/step_{step_index}.png"
    upload_deadline = time.monotonic() + _NAVIGATION_RETRY_SECONDS
    for attempt in range(2 if after_navigation else 1):
        if attempt:
            if time.monotonic() >= upload_deadline:
                break
            await _raise_if_cancel_requested(run_id)
        try:
            await asyncio.to_thread(upload_bytes, obj_name, screenshot_bytes, "image/png")
            return presigned_url(obj_name), screenshot_bytes
        except Exception as exc:
            logger.warning("Screenshot upload failed for run %s step %s: %s", run_id, step_index, type(exc).__name__)
    return None, screenshot_bytes


async def _execute_step(
    page: Page,
    action: str,
    params: dict,
    timeout_ms: int,
) -> dict[str, Any]:
    """执行单个步骤，返回 {success, error, data}"""
    if action == "goto":
        url = params.get("url", "")
        await page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
        return {"success": True, "data": {"url": page.url}}

    elif action == "click":
        await locator_action(page, params, "click", timeout=timeout_ms)
        return {"success": True}

    elif action == "fill":
        value = params.get("value", "")
        await locator_action(page, params, "fill", value, timeout=timeout_ms)
        return {"success": True}

    elif action == "assert_text":
        text = params.get("text")
        if not isinstance(text, str) or not text.strip():
            return {"success": False, "error": "文本断言不能为空"}
        try:
            locator = page.locator(f"text={text}")
            await locator.wait_for(state="visible", timeout=timeout_ms)
            return {"success": True}
        except Exception:
            page_text = await page.inner_text("body")
            if text in page_text:
                return {"success": True}
            return {"success": False, "error": f"页面中未找到文本: {text}"}

    elif action == "assert_visible":
        selector = params.get("selector", "")
        try:
            await web_locator(page, params).wait_for(state="visible", timeout=timeout_ms)
            return {"success": True}
        except Exception:
            return {"success": False, "error": f"元素不可见: {selector}"}
    elif action == "assert_visual_element":
        selector = params.get("selector", "")
        expected_text = params.get("expected_text") or params.get("text")
        image_template = params.get("image_template") or params.get("template_image")
        if isinstance(expected_text, str) and not expected_text.strip():
            expected_text = None
        if isinstance(image_template, str) and not image_template.strip():
            image_template = None
        if not expected_text and not image_template:
            return {"success": False, "error": "视觉断言缺少预期文本或图像模板"}
        threshold = float(params.get("threshold", 0.85))

        if expected_text:
            try:
                locator = web_locator(page, params) if selector else page.locator("body")
                await locator.wait_for(state="visible", timeout=timeout_ms)
                txt = await locator.inner_text()
                if expected_text not in txt:
                    return {"success": False, "error": f"视觉断言未匹配到预期文本: {expected_text}"}
            except Exception as exc:
                return {"success": False, "error": f"视觉元素定位异常: {exc}"}

        if image_template:
            from app.services.visual_assertion import evaluate_visual_assertion

            try:
                if selector:
                    loc = web_locator(page, params)
                    await loc.wait_for(state="visible", timeout=timeout_ms)
                    screenshot_bytes = await loc.screenshot(timeout=timeout_ms)
                else:
                    screenshot_bytes = await page.screenshot(timeout=timeout_ms)

                passed, similarity, err = evaluate_visual_assertion(
                    screenshot_bytes, image_template, threshold=threshold
                )
                if not passed:
                    return {"success": False, "error": err, "data": {"similarity": similarity, "threshold": threshold}}
                return {"success": True, "data": {"similarity": similarity, "threshold": threshold}}
            except Exception as exc:
                return {"success": False, "error": f"视觉截图与比对异常: {exc}"}

        return {"success": True}

    elif action == "wait":
        ms = int(params.get("ms", 1000))
        await asyncio.sleep(ms / 1000)
        return {"success": True}

    elif action == "screenshot":
        return {"success": True, "data": {"manual_screenshot": True}}

    elif action == "select":
        value = params.get("value", "")
        await locator_action(page, params, "select_option", value, timeout=timeout_ms)
        return {"success": True}

    elif action == "press":
        key = params.get("key", "Enter")
        selector = params.get("selector", "")
        if selector:
            await locator_action(page, params, "press", key, timeout=timeout_ms)
        else:
            await page.keyboard.press(key)
        return {"success": True}

    elif action == "hover":
        await locator_action(page, params, "hover", timeout=timeout_ms)
        return {"success": True}

    elif action == "save_storage_state":
        try:
            name = _sanitize_storage_state_name(params.get("name"))
        except ValueError as exc:
            return {"success": False, "error": str(exc)}
        project_id = params.get("_project_id")
        if project_id and page.context:
            try:
                state_dict = await page.context.storage_state()
                obj_name = f"storage-states/projects/{project_id}/{name}.json"
                data = json.dumps(state_dict, ensure_ascii=False).encode("utf-8")
                await asyncio.get_event_loop().run_in_executor(None, upload_bytes, obj_name, data, "application/json")
                return {"success": True, "data": {"saved_name": name, "bytes": len(data)}}
            except Exception as exc:
                return {"success": False, "error": f"保存登录态失败: {exc}"}
        return {"success": True}

    else:
        return {"success": False, "error": f"未知操作类型: {action}"}


async def _execute_step_with_asset_fallback(
    page: Page,
    action: str,
    params: dict,
    timeout_ms: int,
) -> dict[str, Any]:
    """Run an element-backed step and try its stored fallback locators in order."""
    selectors = params.get("_asset_selectors")
    if not isinstance(selectors, list) or len(selectors) <= 1:
        return await _execute_step(page, action, params, timeout_ms)

    try:
        result = await _execute_step(page, action, params, timeout_ms)
    except Exception as exc:
        result = {"success": False, "error": _format_exception_message(exc)}
    if result.get("success"):
        return result
    for index, selector in enumerate(selectors[1:], start=1):
        await check_case_action()
        retry_params = {**params, "selector": selector}
        try:
            retry_result = await _execute_step(page, action, retry_params, timeout_ms)
        except Exception as exc:
            retry_result = {"success": False, "error": _format_exception_message(exc)}
        if retry_result.get("success"):
            retry_result["data"] = {**(retry_result.get("data") or {}), "fallback_locator_index": index}
            return retry_result
    return result


def _project_file_object(project_id: int | None, object_name: object) -> str | None:
    value = str(object_name or "")
    prefix = f"{WEB_FILE_PROJECT_PREFIX}{project_id}/" if project_id else ""
    return value if prefix and value.startswith(prefix) and len(value) > len(prefix) else None


async def _execute_web_file_step(
    page: Page,
    action: str,
    params: dict,
    timeout_ms: int,
    project_id: int | None,
    run_id: int,
) -> dict[str, Any]:
    """Handle project-scoped upload and download actions with bounded temp files."""
    selector = str(params.get("selector", "")).strip()
    if not selector:
        return {"success": False, "error": "文件步骤缺少选择器"}

    if action == "upload":
        object_name = _project_file_object(project_id, params.get("object_name"))
        if object_name is None:
            return {"success": False, "error": "上传文件引用必须属于当前项目"}
        temp_file = tempfile.NamedTemporaryFile(prefix="atp-web-upload-", delete=False)
        temp_file.close()
        temp_path = Path(temp_file.name)
        try:
            await asyncio.to_thread(download_file, object_name, temp_path)
            await locator_action(page, params, "set_input_files", str(temp_path), timeout=timeout_ms)
            return {"success": True, "data": {"object_name": object_name}}
        except Exception as exc:
            return {"success": False, "error": _format_exception_message(exc)}
        finally:
            temp_path.unlink(missing_ok=True)

    if action == "download":
        expect_download = getattr(page, "expect_download", None)
        if expect_download is None:
            return {"success": False, "error": "当前浏览器页面不支持下载事件监听"}
        try:
            async with expect_download(timeout=timeout_ms) as download_info:
                await locator_action(page, params, "click", timeout=timeout_ms)
            download = await download_info.value
            downloaded_path = await download.path()
            if not downloaded_path:
                return {"success": False, "error": "下载未生成本地文件"}
            suggested_name = str(getattr(download, "suggested_filename", "download.bin"))
            safe_name = SAFE_FILE_NAME.sub("_", suggested_name).strip("._") or "download.bin"
            object_name = f"web-files/runs/{run_id}/{uuid.uuid4().hex}_{safe_name}"
            await asyncio.to_thread(upload_file, object_name, downloaded_path, "application/octet-stream")
            return {"success": True, "data": {"object_name": object_name, "filename": safe_name}}
        except Exception as exc:
            return {"success": False, "error": _format_exception_message(exc)}

    return {"success": False, "error": f"未知文件操作类型: {action}"}


async def _execute_visual_assert(
    db: AsyncSession,
    page: Page,
    params: dict,
    project_id: int | None,
    run_id: int,
    step_index: int,
) -> dict[str, Any]:
    try:
        baseline_id = int(params.get("baseline_id"))
    except (TypeError, ValueError):
        return {"success": False, "error": "视觉断言缺少有效基线 ID"}
    baseline = await db.get(WebVisualBaseline, baseline_id)
    if baseline is None:
        return {"success": False, "error": "视觉基线不存在"}
    if project_id is None or baseline.project_id != project_id:
        return {"success": False, "error": "视觉基线不属于当前项目"}
    try:
        current_bytes = await page.screenshot(type="png")
        baseline_bytes = await asyncio.to_thread(read_bytes, baseline.object_name)
        raw_threshold = params.get("threshold")
        raw_pixel_threshold = params.get("pixel_threshold")
        raw_ignore_regions = params.get("ignore_regions")
        result = compare_png_bytes(
            baseline_bytes,
            current_bytes,
            threshold=float(baseline.threshold if raw_threshold is None else raw_threshold),
            pixel_threshold=int(baseline.pixel_threshold if raw_pixel_threshold is None else raw_pixel_threshold),
            ignore_regions=baseline.ignore_regions or [] if raw_ignore_regions is None else raw_ignore_regions,
        )
    except (VisualCompareError, OSError, ValueError, TypeError) as exc:
        return {"success": False, "error": str(exc)}
    diff_png = result.pop("diff_png", None)
    if diff_png and not result.get("match"):
        object_name = f"visual-diffs/runs/{run_id}/step_{step_index}.png"
        await asyncio.to_thread(upload_bytes, object_name, diff_png, "image/png")
        result["diff_url"] = presigned_url(object_name)
    return {
        "success": bool(result.get("match")),
        "data": result,
        "error": None if result.get("match") else "视觉差异超过阈值",
    }


async def _expand_page_object_steps(
    db: AsyncSession,
    steps: list[dict],
    project_id: int | None,
) -> tuple[list[dict], str | None]:
    """Expand a page-object step into the object's reusable low-code actions."""
    expanded: list[dict] = []
    for step in steps:
        if step.get("action") != "page_object":
            expanded.append(step)
            continue
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        try:
            object_id = int(params.get("page_object_id"))
        except (TypeError, ValueError):
            return [], "页面对象步骤缺少有效页面对象 ID"
        page_object = await db.get(WebPageObject, object_id)
        if page_object is None:
            return [], "页面对象不存在"
        if project_id is None or page_object.project_id != project_id:
            return [], "页面对象不属于当前项目"
        refs = {}
        for item in page_object.element_refs or []:
            if isinstance(item, dict) and item.get("alias") is not None:
                refs[str(item["alias"])] = item.get("asset_id")
        actions = page_object.actions or []
        if not actions:
            return [], "页面对象未配置公共动作"
        start_count = len(expanded)
        for action_index, action_def in enumerate(actions):
            if not isinstance(action_def, dict):
                continue
            action = str(action_def.get("step") or action_def.get("action") or "").strip()
            if not action or action == "page_object":
                return [], "页面对象包含无效公共动作"
            action_params = dict(action_def.get("params") or {})
            alias = action_def.get("alias") or action_def.get("element")
            asset_id = action_def.get("asset_id")
            if asset_id is None and alias is not None:
                asset_id = refs.get(str(alias))
            if asset_id is not None:
                action_params["element_asset_id"] = asset_id
            expanded.append(
                _plan_web_step(
                    {
                        **{
                            k: action_def[k]
                            for k in ("disabled", "execute_on", "platform_overrides")
                            if k in action_def
                        },
                        "action": action,
                        "name": f"{step.get('name', '页面对象')} / {action_def.get('name', f'动作_{action_index + 1}')}",
                        "params": action_params,
                    }
                )
            )
        if len(expanded) == start_count:
            return [], "页面对象未配置有效公共动作"
    return expanded, None


async def _run_web_matrix(
    db: AsyncSession,
    parent_run: TestRun,
    case: TestCase,
    extra_vars: dict,
    matrix: list[dict[str, Any]],
) -> None:
    """Run each validated matrix variant in an isolated session and browser context."""
    from app.services.web_run_control import request_cancel

    matrix_start = time.monotonic()
    parent_run.status = RunStatus.running
    parent_run.result_summary = {
        **(parent_run.result_summary or {}),
        "matrix_total": len(matrix),
        "matrix_variants": [],
    }
    await db.commit()
    child_specs: list[tuple[int, int, dict[str, Any]]] = []
    for index, variant in enumerate(matrix):
        child = TestRun(
            case_id=case.id,
            triggered_by=parent_run.triggered_by,
            trace_id=parent_run.trace_id,
            status=RunStatus.pending,
            environment=parent_run.environment,
            iteration_index=index,
            iteration_data={"matrix": variant},
            parent_run_id=parent_run.id,
        )
        db.add(child)
        await db.flush()
        child_specs.append((child.id, index, variant))
    await db.commit()

    cancel_propagated = False
    monitor_stop = asyncio.Event()

    async def _propagate_parent_cancel() -> None:
        nonlocal cancel_propagated
        cancel_propagated = True
        for cid, _, _ in child_specs:
            await asyncio.to_thread(request_cancel, cid)

    async def _watch_parent_cancel() -> None:
        while not monitor_stop.is_set():
            if await asyncio.to_thread(is_cancel_requested, parent_run.id):
                await _propagate_parent_cancel()
                return
            await asyncio.sleep(0.25)

    if await asyncio.to_thread(is_cancel_requested, parent_run.id):
        await _propagate_parent_cancel()

    watcher = asyncio.create_task(_watch_parent_cancel())
    semaphore = asyncio.Semaphore(max(1, int(settings.MATRIX_MAX_CONCURRENCY)))

    async def _bounded(coro):
        async with semaphore:
            return await coro

    try:
        matrix_results = await asyncio.gather(
            *(
                _bounded(
                    _run_web_matrix_variant(
                        child_id=child_id,
                        case_id=case.id,
                        module_id=case.module_id,
                        base_config=case.config or {},
                        extra_vars=extra_vars,
                        index=index,
                        variant=variant,
                    )
                )
                for child_id, index, variant in child_specs
            )
        )
    finally:
        monitor_stop.set()
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        await asyncio.to_thread(clear_cancel_request, parent_run.id)

    total_ms = int((time.monotonic() - matrix_start) * 1000)
    parent_run.duration_ms = total_ms
    parent_run.result_summary = {
        **(parent_run.result_summary or {}),
        "matrix_variants": matrix_results,
        "matrix_passed": sum(item["status"] == RunStatus.passed.value for item in matrix_results),
        "matrix_failed": sum(item["status"] == RunStatus.failed.value for item in matrix_results),
        "matrix_error": sum(item["status"] == RunStatus.error.value for item in matrix_results),
        "matrix_skipped": sum(item["status"] == RunStatus.skipped.value for item in matrix_results),
    }
    if cancel_propagated or all(item["status"] == RunStatus.cancelled.value for item in matrix_results):
        parent_run.status = RunStatus.cancelled
        parent_run.error_message = "用户取消执行"
    elif all(item["status"] == RunStatus.skipped.value for item in matrix_results):
        parent_run.status = RunStatus.skipped
    elif all(item["status"] in {RunStatus.passed.value, RunStatus.skipped.value} for item in matrix_results):
        parent_run.status = RunStatus.passed
    else:
        parent_run.status = RunStatus.failed
    await db.commit()
    await _safe_publish(
        parent_run.id,
        {
            "type": "completed",
            "run_id": parent_run.id,
            "status": parent_run.status.value,
            "duration_ms": total_ms,
            "matrix": matrix_results,
        },
    )


async def _run_web_matrix_variant(
    *,
    child_id: int,
    case_id: int,
    module_id: int,
    base_config: dict[str, Any],
    extra_vars: dict,
    index: int,
    variant: dict[str, Any],
) -> dict[str, Any]:
    """Execute one matrix child with an independent DB session and browser context."""
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as child_db:
        child = await child_db.get(TestRun, child_id)
        if child is None:
            return {
                "run_id": child_id,
                "index": index,
                "label": variant.get("label"),
                "browser": variant.get("browser"),
                "viewport": variant.get("viewport"),
                "status": RunStatus.error.value,
                "duration_ms": None,
                "error": "矩阵子运行不存在",
            }
        child.status = RunStatus.running
        await child_db.commit()
        try:
            # 独立会话可能排队等待并发名额，在打开浏览器前重新核对主体和资产。
            if getattr(child, "parent_run_id", None) is not None:
                from app.services.case_execution_binding import execution_case

                case_variant = await execution_case(child_db, child)
            else:
                case_variant = SimpleNamespace(id=case_id, module_id=module_id, config=base_config)
            variant_config = copy.deepcopy(case_variant.config)
            variant_config.pop("browser_matrix", None)
            variant_config.update(variant)
            variant_config["_web_matrix_variant"] = True
            case_variant.config = variant_config
            await run_web_lowcode(child_db, child, case_variant, extra_vars)
        except Exception as exc:
            child.status = RunStatus.error
            child.error_message = str(exc)[:1000]
            await child_db.commit()
        status = child.status.value if hasattr(child.status, "value") else str(child.status)
        return {
            "run_id": child.id,
            "index": index,
            "label": variant.get("label"),
            "browser": variant.get("browser"),
            "viewport": variant.get("viewport"),
            "status": status,
            "duration_ms": child.duration_ms,
        }


def _plan_web_step(step: dict[str, Any]) -> dict[str, Any]:
    from app.services.ios_step_autofill import resolve_step_for_platform

    enabled, resolved = resolve_step_for_platform(step, "web")
    if (
        not enabled
        or step.get("disabled")
        or resolved.get("disabled")
        or (step.get("params") or {}).get("disabled")
        or (resolved.get("params") or {}).get("disabled")
    ):
        return {"action": "", "name": step.get("name"), "_skip": True}
    resolved.pop("_skip", None)
    return resolved


async def _record_web_skip(collector, run_id, idx, step):
    fields = dict(
        step_index=idx,
        name=step.get("name") or f"step_{idx}",
        duration_ms=0,
        error_message="步骤已禁用或未选择 Web 平台",
    )
    await collector.add(StepResult(run_id=run_id, status=RunStatus.skipped, **fields))
    await _safe_publish(run_id, {"type": "step_result", "run_id": run_id, "step": {**fields, "status": "skipped"}})


async def run_web_lowcode(
    db: AsyncSession,
    run: TestRun,
    case: TestCase,
    extra_vars: dict,
) -> None:
    """低代码模式执行入口"""
    cfg = case.config or {}
    evidence_redact_fields = cfg.get("dataset_redact_fields") or []
    if not cfg.get("_web_matrix_variant"):
        try:
            matrix = build_web_matrix(cfg)
        except WebMatrixError as exc:
            run.status = RunStatus.error
            run.error_message = str(exc)
            await db.commit()
            await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "error"})
            return
        if len(matrix) > 1:
            await _run_web_matrix(db, run, case, extra_vars, matrix)
            return
        cfg = copy.deepcopy(cfg)
        cfg.pop("browser_matrix", None)
        cfg.update(matrix[0])
        cfg["_web_matrix_variant"] = True
    steps = [_plan_web_step(step) for step in (cfg.get("steps") or [])]
    if not steps:
        run.status = RunStatus.error
        run.error_message = "低代码用例未配置任何步骤"
        await db.commit()
        await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "error"})
        return

    headless = cfg.get("headless", True)
    browser_name = cfg.get("browser", "chromium")
    if browser_name not in {"chromium", "firefox", "webkit"}:
        run.status = RunStatus.error
        run.error_message = f"不支持的浏览器: {browser_name}，可选 chromium、firefox、webkit"
        await db.commit()
        await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "error"})
        return
    viewport_w = cfg.get("viewport", {}).get("width", 1280)
    viewport_h = cfg.get("viewport", {}).get("height", 720)
    timeout_sec = max(1, int(cfg.get("timeout", 60)))
    step_timeout_ms = timeout_sec * 1000

    # 变量上下文
    context_vars: dict[str, Any] = {**extra_vars}

    total_start = time.monotonic()
    all_passed = True
    was_cancelled = False
    browser: Browser | None = None
    browser_context: BrowserContext | None = None
    pw = None
    video_url: str | None = None
    trace_url: str | None = None
    file_actions = {"upload", "download"}
    visual_actions = {"visual_assert"}
    page_object_actions = {"page_object"}
    storage_state_actions = {"save_storage_state"}
    requires_project = bool(cfg.get("use_storage_state") or cfg.get("save_storage_state")) or any(
        isinstance(step.get("params"), dict)
        and (
            step.get("action") in file_actions
            or step.get("action") in visual_actions
            or step.get("action") in page_object_actions
            or step.get("action") in storage_state_actions
            or step["params"].get("element_asset_id") is not None
        )
        for step in steps
    )
    case_project_id: int | None = None
    if requires_project:
        module = await db.get(Module, case.module_id)
        case_project_id = getattr(module, "project_id", None)
    if page_object_actions.intersection({step.get("action") for step in steps}):
        steps, expansion_error = await _expand_page_object_steps(db, steps, case_project_id)
        if expansion_error:
            run.status = RunStatus.error
            run.error_message = expansion_error
            await db.commit()
            await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "error"})
            return

    if all(step.get("_skip") for step in steps):
        async with StepResultBatchCollector(db) as collector:
            for idx, step in enumerate(steps):
                await _record_web_skip(collector, run.id, idx, step)
        run.status = RunStatus.skipped
        run.duration_ms = 0
        run.error_message = "全部步骤已跳过，没有执行有效步骤"
        run.result_summary = {
            **(getattr(run, "result_summary", None) or {}),
            "warning": "all_steps_skipped",
            "executed_steps": 0,
        }
        await db.commit()
        await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "skipped", "duration_ms": 0})
        return

    video_dir = Path(tempfile.mkdtemp(prefix=f"atp_video_{run.id}_"))
    trace_path = video_dir / "trace.zip"
    network_events: list[dict] = []
    console_events: list[dict] = []
    blocked_requests: list[dict] = []
    gif_frames: list[tuple[bytes, str | None]] = []
    browser_context: Any | None = None
    browser: Any | None = None
    pw: Any | None = None
    is_pooled: bool = False
    trace_enabled: bool = False
    storage_state_error: str | None = None

    try:
        await _raise_if_cancel_requested(run.id)
        context_options: dict[str, Any] = {
            "viewport": {"width": viewport_w, "height": viewport_h},
            "record_video_dir": str(video_dir),
            "record_video_size": {"width": viewport_w, "height": viewport_h},
        }
        if cfg.get("device_scale_factor") is not None:
            context_options["device_scale_factor"] = float(cfg["device_scale_factor"])
        if cfg.get("locale"):
            context_options["locale"] = str(cfg["locale"])
        if cfg.get("user_agent"):
            context_options["user_agent"] = str(cfg["user_agent"])
        if cfg.get("use_storage_state"):
            storage_error = None
            try:
                storage_name = _sanitize_storage_state_name(cfg["use_storage_state"])
            except ValueError as exc:
                storage_error = str(exc)
            else:
                if not case_project_id:
                    storage_error = "无法加载登录态：用例所属项目不存在"
                else:
                    obj_name = f"storage-states/projects/{case_project_id}/{storage_name}.json"
                    try:
                        state_bytes = await asyncio.to_thread(read_bytes, obj_name)
                        if not state_bytes:
                            raise ValueError("登录态内容为空")
                        context_options["storage_state"] = _decode_storage_state(state_bytes)
                    except Exception as exc:
                        logger.warning("Failed to load Web storage state '%s': %s", storage_name, exc)
                        storage_error = f"无法加载登录态「{storage_name}」，请确认登录态存在且可读取"
            await _raise_if_cancel_requested(run.id)
            if storage_error:
                run.status = RunStatus.error
                run.error_message = storage_error
                await db.commit()
                await asyncio.to_thread(clear_cancel_request, run.id)
                await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "error"})
                return

        browser_context, browser, pw, is_pooled = await acquire_browser_context(
            browser_name=browser_name,
            headless=headless,
            context_options=context_options,
            async_playwright_fn=async_playwright,
        )

        async def _guard_route(route: Any) -> bool:
            return await guard_browser_request(route, blocked_requests)

        await browser_context.route("**/*", _guard_route)
        page: Page = await browser_context.new_page()

        tracing = getattr(browser_context, "tracing", None)
        trace_enabled = bool(cfg.get("collect_trace", True)) and tracing is not None
        if trace_enabled:
            await tracing.start(screenshots=True, snapshots=True, sources=False)

        if hasattr(page, "on"):
            page.on(
                "request",
                lambda request: network_events.append(
                    {
                        "type": "request",
                        "method": request.method,
                        "url": _sanitize_network_url(request.url),
                        "resource_type": request.resource_type,
                    }
                )
                if len(network_events) < 500
                else None,
            )
            page.on(
                "response",
                lambda response: network_events.append(
                    {
                        "type": "response",
                        "status": response.status,
                        "url": _sanitize_network_url(response.url),
                    }
                )
                if len(network_events) < 500
                else None,
            )
            page.on(
                "console",
                lambda message: console_events.append({"type": message.type, "text": message.text})
                if len(console_events) < 500
                else None,
            )

        step_collector = StepResultBatchCollector(db)
        for idx, step_def in enumerate(steps):
            if step_def.get("_skip"):
                await _record_web_skip(step_collector, run.id, idx, step_def)
                continue
            step_start = time.monotonic()
            action = step_def.get("action", "")
            step_name = step_def.get("name", f"{action}_{idx}")
            raw_params = step_def.get("params", {})
            params, asset, asset_error = await _prepare_web_params(db, case, raw_params, context_vars)
            if action == "goto" and isinstance(params.get("url"), str):
                params["url"] = resolve_relative_url(
                    params["url"],
                    context_vars.get("web_base_url")
                    or context_vars.get("WEB_BASE_URL")
                    or context_vars.get("base_url")
                    or context_vars.get("BASE_URL"),
                )
            if case_project_id:
                params["_project_id"] = case_project_id
            persisted_params = {key: value for key, value in params.items() if not key.startswith("_")}

            status = RunStatus.passed
            error_message = None
            screenshot_url = None
            response_data: dict | None = None

            # 显式等待前让详情轮询能读到已完成步骤。视觉断言自身也使用 db，须串行提交。
            if action == "wait" or action in visual_actions:
                await step_collector.flush()

            try:
                if asset_error:
                    result = {"success": False, "error": asset_error}
                elif action in file_actions:
                    result = await _await_with_cancel(
                        run.id,
                        _execute_web_file_step(page, action, params, step_timeout_ms, case_project_id, run.id),
                        browser,
                        on_wait=step_collector.flush,
                    )
                elif action in visual_actions:
                    result = await _await_with_cancel(
                        run.id, _execute_visual_assert(db, page, params, case_project_id, run.id, idx), browser
                    )
                else:
                    result = await _await_with_cancel(
                        run.id,
                        _execute_step_with_asset_fallback(page, action, params, step_timeout_ms),
                        browser,
                        on_wait=step_collector.flush,
                    )
                is_connected = getattr(browser, "is_connected", None)
                if callable(is_connected) and not is_connected():
                    result = {"success": False, "error": "浏览器进程已断开"}
                if not result.get("success"):
                    is_conn = getattr(browser, "is_connected", None)
                    if callable(is_conn):
                        browser_live = bool(is_conn())
                    else:
                        browser_live = bool(getattr(browser, "connected", True))
                    if (
                        browser_live
                        and params.get("element_asset_id") is None
                        and is_locator_failure(result.get("error"))
                    ):
                        await step_collector.flush()
                        healed_res = await _await_with_cancel(
                            run.id,
                            runtime_locator_healer.attempt_heal_and_retry(
                                page,
                                action,
                                params,
                                step_timeout_ms,
                                run_id=run.id,
                                step_index=idx,
                                execute_step_fn=_execute_step,
                            ),
                            browser,
                        )
                        if healed_res and healed_res.get("success"):
                            result = healed_res
                    if not result.get("success"):
                        status = RunStatus.failed
                        error_message = result.get("error")
                        all_passed = False
                        await _mark_element_asset_failed(db, asset, error_message)
                elif asset is not None and "fallback_locator_index" not in (result.get("data") or {}):
                    await _clear_element_asset_failure(db, asset)
                response_data = result.get("data")
            except WebRunCancelled:
                raise
            except Exception as e:
                status = RunStatus.failed
                error_message = str(e)[:2000]
                all_passed = False
                await _mark_element_asset_failed(db, asset, error_message)

            # 每步都截图（失败时特别重要）
            screenshot_url, screenshot_bytes = await _take_screenshot(
                page, run.id, idx, after_navigation=action == "goto" and status == RunStatus.passed
            )
            if action == "screenshot" and status == RunStatus.passed and not screenshot_url:
                status = RunStatus.failed
                error_message = "截图生成或保存失败"
                all_passed = False
            if screenshot_bytes:
                status_tag = f" [{status.value}]"
                gif_frames.append((screenshot_bytes, f"步骤 {idx + 1}: {step_name}{status_tag}"))

            duration_ms = int((time.monotonic() - step_start) * 1000)
            persisted_request_data = redact_execution_evidence(
                {"action": action, "params": persisted_params}, evidence_redact_fields
            )
            persisted_response_data = redact_execution_evidence(response_data, evidence_redact_fields)

            step_result = StepResult(
                run_id=run.id,
                step_index=idx,
                name=step_name,
                status=status,
                duration_ms=duration_ms,
                request_data=persisted_request_data,
                response_data=persisted_response_data,
                error_message=error_message,
                screenshot_url=screenshot_url,
            )
            await step_collector.add(step_result)

            await _safe_publish(
                run.id,
                {
                    "type": "step_result",
                    "run_id": run.id,
                    "step": {
                        "step_index": idx,
                        "name": step_name,
                        "status": status.value,
                        "duration_ms": duration_ms,
                        "request_data": step_result.request_data,
                        "response_data": persisted_response_data,
                        "error_message": error_message,
                        "screenshot_url": screenshot_url,
                    },
                },
            )

            # 失败后停止后续步骤
            if status == RunStatus.failed:
                break

        await _raise_if_cancel_requested(run.id)
    except WebRunCancelled as e:
        all_passed = False
        was_cancelled = True
        run.error_message = str(e)
    except Exception as e:
        logger.exception("web_lowcode run %s error: %s", run.id, e)
        all_passed = False
        run.error_message = _format_exception_message(e)[:500]

    finally:
        if "step_collector" in locals():
            try:
                await step_collector.flush()
            except Exception as e:
                logger.warning("Step collector flush failed in finally for run %s: %s", run.id, e)
        # Trace 必须在 context close 前停止，否则 trace.zip 可能不完整。
        tracing = getattr(browser_context, "tracing", None) if browser_context else None
        if trace_enabled and tracing is not None:
            try:
                await tracing.stop(path=str(trace_path))
            except Exception as e:
                logger.warning("Trace export failed for run %s: %s", run.id, e)
        # 如果用例执行成功且配置了保存登录态，在 release_browser_context 前提取并保存 storage_state
        if all_passed and browser_context and cfg.get("save_storage_state"):
            if case_project_id:
                try:
                    storage_name = _sanitize_storage_state_name(cfg["save_storage_state"])
                    state_dict = await browser_context.storage_state()
                    obj_name = f"storage-states/projects/{case_project_id}/{storage_name}.json"
                    data = json.dumps(state_dict, ensure_ascii=False).encode("utf-8")
                    await asyncio.get_event_loop().run_in_executor(
                        None, upload_bytes, obj_name, data, "application/json"
                    )
                    logger.info(
                        "Successfully saved Web storage state '%s' for project %s (%d bytes)",
                        storage_name,
                        case_project_id,
                        len(data),
                    )
                except Exception as exc:
                    logger.warning("Failed to save Web storage state '%s': %s", cfg.get("save_storage_state"), exc)
                    storage_state_error = f"保存登录态「{cfg.get('save_storage_state')}」失败: {exc}"[:500]
            else:
                storage_state_error = "保存登录态失败：用例所属项目不存在"
        # 释放 BrowserContext，池化状态下复用 Browser 进程
        await release_browser_context(browser_context, browser, pw, is_pooled)
        # 运行结束即释放该 run 的自愈配额计数，避免长生命周期 worker 里字典无界增长
        runtime_locator_healer.reset_run(run.id)
        gif_url = None
        if gif_frames:
            try:
                gif_url = await asyncio.get_event_loop().run_in_executor(
                    None, generate_and_upload_run_gif, run.id, gif_frames
                )
            except Exception as e:
                logger.warning("GIF recording generation failed for run %s: %s", run.id, e)

        # 上传录像到 MinIO
        try:
            video_files = list(video_dir.glob("*.webm"))
            if video_files:
                video_path = video_files[0]
                obj_name = f"videos/runs/{run.id}/recording.webm"
                await asyncio.get_event_loop().run_in_executor(
                    None, upload_file, obj_name, str(video_path), "video/webm"
                )
                video_url = presigned_url(obj_name)
        except Exception as e:
            logger.warning("Video upload failed for run %s: %s", run.id, e)
        try:
            if trace_path.exists():
                obj_name = f"traces/runs/{run.id}/trace.zip"
                await asyncio.get_event_loop().run_in_executor(
                    None, upload_file, obj_name, str(trace_path), "application/zip"
                )
                trace_url = presigned_url(obj_name)
        except Exception as e:
            logger.warning("Trace upload failed for run %s: %s", run.id, e)
        finally:
            shutil.rmtree(video_dir, ignore_errors=True)

    if not was_cancelled and await asyncio.to_thread(is_cancel_requested, run.id):
        all_passed = False
        was_cancelled = True
        run.error_message = "用户取消执行"
    total_ms = int((time.monotonic() - total_start) * 1000)
    if blocked_requests and all_passed:
        all_passed = False
        run.error_message = "浏览器请求被网络安全策略阻止"
    run.status = RunStatus.cancelled if was_cancelled else RunStatus.passed if all_passed else RunStatus.failed
    run.duration_ms = total_ms
    run.result_summary = {
        **(run.result_summary or {}),
        **({"video_url": video_url} if video_url else {}),
        **({"gif_url": gif_url} if gif_url else {}),
        **({"trace_url": trace_url} if trace_url else {}),
        **({"storage_state_error": storage_state_error} if storage_state_error else {}),
        "network_events": network_events[-500:],
        "console_events": console_events[-500:],
        "blocked_requests": blocked_requests[-100:],
    }
    await db.commit()
    await asyncio.to_thread(clear_cancel_request, run.id)

    await _safe_publish(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": total_ms,
            **({"video_url": video_url} if video_url else {}),
            **({"gif_url": gif_url} if gif_url else {}),
            **({"trace_url": trace_url} if trace_url else {}),
        },
    )
