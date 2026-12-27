"""Standalone cross-platform Android lowcode step execution engine."""

from __future__ import annotations

import math
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Callable

from atp_device_engine.adb_driver import AdbDriver, parse_wm_size_output, sanitize_adb_input_text
from atp_device_engine.mirror import capture_screenshot, dump_ui_hierarchy_xml, extract_hierarchy_xml, parse_bounds
from atp_device_engine.models import RunSummary, StepEvent
from atp_device_engine.sink import ExecutionSink
from atp_device_engine.visible_nodes import assert_count, assert_text, visible_nodes

_VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")
_SAFE_KEY_RE = re.compile(r"^(?:[A-Z0-9_]{1,32}|\d{1,4})$")
_SAFE_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+$")
_SAFE_ACTIVITY_RE = re.compile(r"^[A-Za-z0-9_.$/]+$")
_SAFE_PERMISSION_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.]*$")
_WAIT_SLICE_MS = 500
_KEY_MAP = {
    "HOME": "3",
    "BACK": "4",
    "ENTER": "66",
    "DELETE": "67",
    "MENU": "82",
    "POWER": "26",
    "VOLUME_UP": "24",
    "VOLUME_DOWN": "25",
    "TAB": "61",
    "ESCAPE": "111",
    "RECENT": "187",
}


class AndroidRunCancelledError(Exception):
    """Raised when collaborative run cancellation is signaled."""


def _replace_vars(text: str, context: dict[str, str]) -> str:
    if not text:
        return text
    return _VAR_PATTERN.sub(lambda m: context.get(m.group(1), m.group(0)), text)


def replace_vars_in_params(params: dict[str, Any], context: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in params.items():
        if isinstance(val, str):
            out[key] = _replace_vars(val, context)
        elif isinstance(val, dict):
            out[key] = replace_vars_in_params(val, context)
        else:
            out[key] = val
    return out


def resolve_device_step(step: dict[str, Any], platform: str) -> dict[str, Any] | None:
    """Resolve the same per-platform overrides as the server, without mutating the case."""
    targets = step.get("execute_on")
    if isinstance(targets, list) and targets and platform not in {str(item).strip().lower() for item in targets}:
        return None
    params = dict(step.get("params") or {})
    if step.get("disabled") or params.get("disabled"):
        return None
    overrides = step.get("platform_overrides")
    override = overrides.get(platform) if isinstance(overrides, dict) else None
    if not isinstance(override, dict):
        return step
    if override.get("disabled"):
        return None
    params.update({key: value for key, value in override.items() if key != "_action" and value is not None})
    return {**step, "action": override.get("_action") or step.get("action"), "params": params}


def _bounded_int(val: Any, default: int, *, minimum: int, maximum: int) -> int:
    try:
        if isinstance(val, bool):
            return default
        ival = int(val)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, ival))


def _device_screen_size(driver: AdbDriver, serial: str) -> tuple[int, int] | None:
    wm = driver.run("-s", serial, "shell", "wm", "size", timeout=10)
    size_str = parse_wm_size_output(wm or "")
    if not size_str:
        return None
    w_s, h_s = size_str.split("x", 1)
    return int(w_s), int(h_s)


def _iter_matching_nodes(root: ET.Element, params: dict[str, Any]) -> list[ET.Element]:
    """Return visible UI nodes matching all specified locator attributes (AND logic)."""
    resource_id = str(params.get("resourceId") or params.get("resource_id") or "").strip()
    text = str(params.get("text") or "").strip()
    content_desc = str(params.get("contentDesc") or params.get("content_desc") or "").strip()
    class_name = str(params.get("className") or params.get("class_name") or "").strip()
    if not any((resource_id, text, content_desc, class_name)):
        return []

    matches: list[ET.Element] = []
    for node in visible_nodes(root):
        if node.tag != "node":
            continue
        if resource_id and node.attrib.get("resource-id", "").strip() != resource_id:
            continue
        if text and node.attrib.get("text", "").strip() != text:
            continue
        if content_desc and node.attrib.get("content-desc", "").strip() != content_desc:
            continue
        if class_name and node.attrib.get("class", "").strip() != class_name:
            continue
        matches.append(node)
    return matches


def _parse_hierarchy_root(driver: AdbDriver, serial: str) -> ET.Element | None:
    raw_xml, _diag = dump_ui_hierarchy_xml(driver, serial, timeout=10)
    if not raw_xml:
        return None
    xml_text = extract_hierarchy_xml(raw_xml)
    if not xml_text:
        return None
    try:
        return ET.fromstring(xml_text)
    except ET.ParseError:
        return None


def _find_ui_center(driver: AdbDriver, serial: str, params: dict[str, Any]) -> tuple[int, int] | None:
    root = _parse_hierarchy_root(driver, serial)
    if root is None:
        return None
    for node in _iter_matching_nodes(root, params):
        bounds = parse_bounds(node.attrib.get("bounds"))
        if bounds:
            left, top, right, bottom = bounds
            return (left + right) // 2, (top + bottom) // 2
    return None


def _execute_adb_step(
    driver: AdbDriver,
    serial: str,
    action: str,
    params: dict[str, Any],
    *,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    if action == "click":
        center = _find_ui_center(driver, serial, params)
        if center is not None:
            ok = driver.run("-s", serial, "shell", "input", "tap", str(center[0]), str(center[1])) is not None
            return {"success": ok, "error": None if ok else "ADB 点击执行失败"}
        x = params.get("x")
        y = params.get("y")
        if x is not None and y is not None:
            ix = _bounded_int(x, -1, minimum=0, maximum=10000)
            iy = _bounded_int(y, -1, minimum=0, maximum=10000)
            if ix >= 0 and iy >= 0:
                ok = driver.run("-s", serial, "shell", "input", "tap", str(ix), str(iy)) is not None
                return {"success": ok, "error": None if ok else "ADB 坐标点击失败"}
        return {"success": False, "error": "未找到目标控件且缺少有效坐标"}

    if action == "long_click":
        duration = _bounded_int(params.get("duration", 1000), 1000, minimum=100, maximum=10000)
        center = _find_ui_center(driver, serial, params)
        if center is None and params.get("x") is not None and params.get("y") is not None:
            ix = _bounded_int(params.get("x"), -1, minimum=0, maximum=10000)
            iy = _bounded_int(params.get("y"), -1, minimum=0, maximum=10000)
            if ix >= 0 and iy >= 0:
                center = (ix, iy)
        if center is None:
            return {"success": False, "error": "未找到长按目标元素或坐标"}
        ok = (
            driver.run(
                "-s",
                serial,
                "shell",
                "input",
                "swipe",
                str(center[0]),
                str(center[1]),
                str(center[0]),
                str(center[1]),
                str(duration),
            )
            is not None
        )
        return {"success": ok, "error": None if ok else "ADB 长按失败"}

    if action == "swipe":
        duration_str = str(_bounded_int(params.get("duration", 300), 300, minimum=50, maximum=10000))
        direction = str(params.get("direction") or "").lower().strip()
        swipe_coords: tuple[int, int, int, int]
        if direction:
            w, h = _device_screen_size(driver, serial) or (1080, 1920)
            cx, cy = w // 2, h // 2
            presets = {
                "up": (cx, int(h * 0.75), cx, int(h * 0.25)),
                "down": (cx, int(h * 0.25), cx, int(h * 0.75)),
                "left": (int(w * 0.8), cy, int(w * 0.2), cy),
                "right": (int(w * 0.2), cy, int(w * 0.8), cy),
            }
            maybe_coords = presets.get(direction)
            if maybe_coords is None:
                return {"success": False, "error": f"未知滑动方向: {direction}"}
            swipe_coords = maybe_coords
        else:
            x1 = params.get("x1", params.get("startX"))
            y1 = params.get("y1", params.get("startY"))
            x2 = params.get("x2", params.get("endX"))
            y2 = params.get("y2", params.get("endY"))
            if any(v is None or isinstance(v, bool) for v in (x1, y1, x2, y2)):
                return {"success": False, "error": "滑动缺少 direction 或有效坐标"}
            try:
                floats = [float(x1), float(y1), float(x2), float(y2)]
            except (TypeError, ValueError):
                return {"success": False, "error": "滑动坐标必须为数值"}
            if not all(math.isfinite(val) for val in floats):
                return {"success": False, "error": "滑动坐标不能为 NaN/Inf"}
            src_w = params.get("screenWidth", params.get("screen_width"))
            src_h = params.get("screenHeight", params.get("screen_height"))
            try:
                src_w_val = float(src_w) if src_w is not None and not isinstance(src_w, bool) else 0.0
                src_h_val = float(src_h) if src_h is not None and not isinstance(src_h, bool) else 0.0
            except (TypeError, ValueError):
                src_w_val = 0.0
                src_h_val = 0.0
            if src_w_val > 0 and src_h_val > 0:
                target_size = _device_screen_size(driver, serial)
                if target_size and target_size[0] > 0 and target_size[1] > 0:
                    sx = target_size[0] / src_w_val
                    sy = target_size[1] / src_h_val
                    floats = [floats[0] * sx, floats[1] * sy, floats[2] * sx, floats[3] * sy]
            swipe_coords = (
                int(round(floats[0])),
                int(round(floats[1])),
                int(round(floats[2])),
                int(round(floats[3])),
            )
        ok = (
            driver.run("-s", serial, "shell", "input", "swipe", *(str(v) for v in swipe_coords), duration_str)
            is not None
        )
        return {"success": ok, "error": None if ok else "ADB 滑动失败"}

    if action == "input":
        raw_text = str(params.get("text", params.get("value", "")) or "")
        target_params = {
            "text": params.get("targetText") or params.get("target_text"),
            "resourceId": params.get("resourceId") or params.get("resource_id"),
            "contentDesc": params.get("contentDesc") or params.get("content_desc"),
            "className": params.get("className") or params.get("class_name"),
        }
        if any(target_params.values()):
            click_res = _execute_adb_step(driver, serial, "click", target_params, cancel_check=cancel_check)
            if not click_res.get("success"):
                return click_res
            time.sleep(0.2)
        if params.get("clear"):
            driver.run("-s", serial, "shell", "input", "keyevent", "123", timeout=5)
            # 选中全部后删除，若设备不支持 keycombination 则退回长按退格
            if driver.run("-s", serial, "shell", "input", "keycombination", "113", "29", timeout=5) is None:
                driver.run("-s", serial, "shell", "input", "keyevent", "--longpress", "67", timeout=5)
            else:
                driver.run("-s", serial, "shell", "input", "keyevent", "67", timeout=5)
            time.sleep(0.1)
        escaped = sanitize_adb_input_text(raw_text)
        ok = driver.run("-s", serial, "shell", "input", "text", escaped, timeout=10) is not None
        return {"success": ok, "error": None if ok else "ADB 输入文本失败"}

    if action == "press_key":
        key = str(params.get("key", "") or "").strip().upper()
        keycode = _KEY_MAP.get(key, key)
        if not keycode or not _SAFE_KEY_RE.match(keycode):
            return {"success": False, "error": f"按键参数非法: {key or '-'}"}
        ok = driver.run("-s", serial, "shell", "input", "keyevent", keycode) is not None
        return {"success": ok, "error": None if ok else "ADB 按键执行失败"}

    if action == "start_app":
        package = str(params.get("package", "") or "").strip()
        activity = str(params.get("activity", "") or "").strip()
        if not package or not _SAFE_PACKAGE_RE.match(package):
            return {"success": False, "error": f"启动应用包名非法: {package or '-'}"}
        if activity:
            if not _SAFE_ACTIVITY_RE.match(activity):
                return {"success": False, "error": f"Activity 名称非法: {activity}"}
            ok = driver.run("-s", serial, "shell", "am", "start", "-n", f"{package}/{activity}") is not None
        else:
            ok = (
                driver.run(
                    "-s", serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"
                )
                is not None
            )
        return {"success": ok, "error": None if ok else "启动应用失败"}

    if action == "stop_app":
        package = str(params.get("package", "") or "").strip()
        if not package or not _SAFE_PACKAGE_RE.match(package):
            return {"success": False, "error": f"停止应用包名非法: {package or '-'}"}
        ok = driver.run("-s", serial, "shell", "am", "force-stop", package) is not None
        return {"success": ok, "error": None if ok else "停止应用失败"}

    if action == "rotate":
        orientation = str(params.get("orientation", "portrait")).lower()
        rotation = {"portrait": "0", "landscape": "1", "reverse_portrait": "2", "reverse_landscape": "3"}.get(
            orientation
        )
        if rotation is None:
            return {"success": False, "error": f"未知屏幕方向: {orientation}"}
        driver.run("-s", serial, "shell", "settings", "put", "system", "accelerometer_rotation", "0")
        ok = driver.run("-s", serial, "shell", "settings", "put", "system", "user_rotation", rotation) is not None
        return {"success": ok, "error": None if ok else "旋转屏幕失败"}

    if action in {"grant_permission", "revoke_permission"}:
        package = str(params.get("package", "") or "").strip()
        permission = str(params.get("permission", "") or "").strip()
        if not _SAFE_PACKAGE_RE.match(package) or not _SAFE_PERMISSION_RE.match(permission):
            return {"success": False, "error": "权限步骤 package 或 permission 格式非法"}
        subcmd = "grant" if action == "grant_permission" else "revoke"
        ok = driver.run("-s", serial, "shell", "pm", subcmd, package, permission) is not None
        return {"success": ok, "error": None if ok else "权限操作失败"}

    if action == "network_profile":
        profile = str(params.get("profile", "normal")).lower()
        cmds = {
            "normal": [("shell", "svc", "wifi", "enable"), ("shell", "svc", "data", "enable")],
            "wifi_off": [("shell", "svc", "wifi", "disable")],
            "data_off": [("shell", "svc", "data", "disable")],
            "offline": [("shell", "svc", "wifi", "disable"), ("shell", "svc", "data", "disable")],
        }.get(profile)
        if cmds is None:
            return {"success": False, "error": f"未知网络配置: {profile}"}
        for args in cmds:
            if driver.run("-s", serial, *args) is None:
                return {"success": False, "error": f"网络切换命令失败: {' '.join(args)}"}
        return {"success": True}

    if action == "background":
        ok = driver.run("-s", serial, "shell", "input", "keyevent", "3") is not None
        return {"success": ok, "error": None if ok else "切后台失败"}

    if action == "foreground":
        package = str(params.get("package", "") or "").strip()
        if not _SAFE_PACKAGE_RE.match(package):
            return {"success": False, "error": f"包名非法: {package or '-'}"}
        ok = (
            driver.run("-s", serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")
            is not None
        )
        return {"success": ok, "error": None if ok else "切前台失败"}

    if action == "assert_text":
        root = _parse_hierarchy_root(driver, serial)
        if root is None:
            return {"success": False, "error": "无法解析当前界面层级 XML"}
        return assert_text(root, params)

    if action == "assert_element":
        has_locator = any(
            str(params.get(k) or "").strip()
            for k in ("resourceId", "resource_id", "text", "contentDesc", "content_desc", "className", "class_name")
        )
        if not has_locator:
            return {"success": False, "error": "元素断言缺少定位条件"}
        root = _parse_hierarchy_root(driver, serial)
        if root is None:
            return {"success": False, "error": "无法解析当前界面层级 XML"}
        return assert_count(len(_iter_matching_nodes(root, params)), params)

    if action == "wait_until":
        has_locator = any(
            str(params.get(k) or "").strip()
            for k in ("resourceId", "resource_id", "text", "contentDesc", "content_desc", "className", "class_name")
        )
        if not has_locator:
            return {"success": False, "error": "条件等待缺少定位条件"}
        condition = str(params.get("condition") or "visible").strip().lower()
        timeout_ms = _bounded_int(params.get("timeout_ms", 10000), 10000, minimum=100, maximum=60000)
        interval_ms = _bounded_int(params.get("interval_ms", 500), 500, minimum=100, maximum=5000)
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while True:
            if cancel_check and cancel_check():
                raise AndroidRunCancelledError("用户取消条件等待")
            root = _parse_hierarchy_root(driver, serial)
            matches = _iter_matching_nodes(root, params) if root is not None else []
            satisfied = (len(matches) == 0) if condition == "absent" else (len(matches) > 0)
            if satisfied:
                return {"success": True, "data": {"condition": condition, "matched_count": len(matches)}}
            remaining_sec = deadline - time.monotonic()
            if remaining_sec <= 0:
                desc = "消失" if condition == "absent" else "出现"
                return {"success": False, "error": f"等待目标元素{desc}超时（{timeout_ms}ms）"}
            sleep_sec = min(interval_ms / 1000.0, remaining_sec)
            slice_sec = min(sleep_sec, _WAIT_SLICE_MS / 1000.0)
            time.sleep(max(0.01, slice_sec))

    if action == "wait":
        remaining = _bounded_int(params.get("ms", 1000), 1000, minimum=0, maximum=60000)
        while remaining > 0:
            if cancel_check and cancel_check():
                raise AndroidRunCancelledError("用户取消等待")
            chunk = min(_WAIT_SLICE_MS, remaining)
            time.sleep(chunk / 1000.0)
            remaining -= chunk
        return {"success": True}

    if action == "screenshot":
        return {"success": True, "data": {"manual_screenshot": True}}

    return {"success": False, "error": f"桌面端本地引擎暂不支持该操作: {action}"}


def execute_lowcode_case(
    driver: AdbDriver,
    *,
    serial: str,
    run_id: int,
    steps: list[dict[str, Any]],
    sink: ExecutionSink,
    extra_vars: dict[str, Any] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    screenshot_uploader: Callable[[int, bytes], str | None] | None = None,
    custom_step_executor: Callable[[str, str, dict[str, Any]], dict[str, Any]] | None = None,
    config: dict[str, Any] | None = None,
) -> RunSummary:
    """Execute Android UI lowcode steps locally and report progress/results via ``ExecutionSink``."""
    context_vars = {**{str(k): str(v) for k, v in (extra_vars or {}).items()}, "DEVICE_SERIAL": serial}
    started = time.monotonic()
    all_passed = True
    cancelled_at: int | None = None
    reported_steps = 0
    executed_steps = 0

    # 旧服务端或离线任务可能未校验这些前置条件，不能静默使用旧 APK 或重放前置动作。
    cfg = config or {}
    start = (extra_vars or {}).get("start_step_index")
    if start is None:
        start = cfg.get("start_step_index")
    if isinstance(start, str) and start.strip().isascii() and start.strip().isdigit() and len(start.strip()) <= 10:
        start = int(start)
    error = None
    if cfg.get("apk_id") is not None or cfg.get("apk_object_name") or cfg.get("install_apk"):
        error = "桌面直连尚不支持安装和校验指定 APK，已停止执行"
    elif start is not None and (type(start) is not int or not 0 <= start < len(steps)):
        error = "start_step_index 必须是用例范围内从 0 开始的整数，已停止执行"
    if error:
        summary = RunSummary(
            status="error",
            duration_ms=0,
            error_message=error,
            summary={"device_serial": serial, "executed_steps": 0, "total_steps": len(steps)},
            idempotency_key=f"client-finish:{run_id}:error",
        )
        sink.on_finish(run_id, summary)
        return summary
    start = start or 0

    for idx, step_def in enumerate(steps):
        if cancel_check and cancel_check():
            cancelled_at = idx
            break

        resolved = None if idx < start else resolve_device_step(step_def, "android")
        if resolved is None:
            sink.on_step(
                run_id,
                StepEvent(
                    step_index=idx,
                    name=str(step_def.get("name") or f"step_{idx}"),
                    status="skipped",
                    duration_ms=0,
                    error_message=f"从第 {start + 1} 步续跑，跳过前置步骤" if idx < start else None,
                    idempotency_key=f"client-step:{run_id}:{idx}",
                ),
            )
            reported_steps += 1
            continue
        step_def = resolved
        action = str(step_def.get("action") or "").strip().lower()
        step_name = str(step_def.get("name") or f"{action or 'step'}_{idx}")
        params = replace_vars_in_params(dict(step_def.get("params") or {}), context_vars)
        error_strategy = str(step_def.get("on_error") or step_def.get("error_strategy") or "abort").strip().lower()
        retry_count = _bounded_int(step_def.get("retry_count", 0), 0, minimum=0, maximum=3)
        step_start = time.monotonic()

        step_status = "passed"
        error_msg: str | None = None
        response_data: dict[str, Any] | None = None
        should_abort = False

        for attempt in range(retry_count + 1):
            if attempt > 0 and cancel_check and cancel_check():
                step_status = "cancelled"
                error_msg = "用户取消执行，本步骤未完成"
                cancelled_at = idx
                should_abort = True
                break
            try:
                if custom_step_executor is not None:
                    res = custom_step_executor(serial, action, params)
                else:
                    res = _execute_adb_step(driver, serial, action, params, cancel_check=cancel_check)
                if cancel_check and cancel_check():
                    raise AndroidRunCancelledError("用户取消执行")
                if res.get("success"):
                    raw_data = res.get("data")
                    response_data = dict(raw_data) if isinstance(raw_data, dict) else None
                    step_status = "passed"
                    error_msg = None
                    should_abort = False
                    break
                error_msg = str(res.get("error") or "步骤执行失败")
                if attempt < retry_count:
                    time.sleep(0.3)
                    continue
                if error_strategy in {"ignore", "skip"}:
                    step_status = "skipped"
                    should_abort = False
                else:
                    step_status = "failed"
                    all_passed = False
                    should_abort = error_strategy != "continue"
            except AndroidRunCancelledError:
                step_status = "cancelled"
                error_msg = "用户取消执行，本步骤未完成"
                cancelled_at = idx
                should_abort = True
                break
            except Exception as exc:
                error_msg = str(exc)[:1000]
                if attempt < retry_count:
                    time.sleep(0.3)
                    continue
                step_status = "error"
                all_passed = False
                should_abort = error_strategy != "continue"

        reported_steps += 1
        if step_status != "skipped":
            executed_steps += 1
        screenshot_url: str | None = None
        if screenshot_uploader is not None:
            captured = capture_screenshot(driver, serial, max_width=720, fmt="png")
            if captured is not None:
                try:
                    screenshot_url = screenshot_uploader(idx, captured[0])
                except Exception:
                    screenshot_url = None

        duration_ms = max(0, int((time.monotonic() - step_start) * 1000))
        sink.on_step(
            run_id,
            StepEvent(
                step_index=idx,
                name=step_name,
                status=step_status,
                duration_ms=duration_ms,
                request_data={"action": action, "params": params},
                response_data=response_data,
                screenshot_url=screenshot_url,
                error_message=error_msg,
                idempotency_key=f"client-step:{run_id}:{idx}",
            ),
        )
        if should_abort:
            break

    if cancelled_at is not None:
        start_skip = cancelled_at if reported_steps <= cancelled_at else cancelled_at + 1
        for skip_idx in range(start_skip, len(steps)):
            sdef = steps[skip_idx]
            sname = str(sdef.get("name") or f"{sdef.get('action', 'step')}_{skip_idx}")
            sink.on_step(
                run_id,
                StepEvent(
                    step_index=skip_idx,
                    name=sname,
                    status="skipped",
                    duration_ms=0,
                    error_message="用户取消执行",
                    idempotency_key=f"client-step:{run_id}:{skip_idx}",
                ),
            )

    total_ms = max(0, int((time.monotonic() - started) * 1000))
    if cancelled_at is not None:
        final_status = "cancelled"
        final_error = f"用户取消执行（共 {len(steps)} 步，停止于第 {cancelled_at + 1} 步）"
    elif not steps:
        final_status = "error"
        final_error = "低代码用例未配置任何步骤"
    elif not executed_steps:
        final_status = "skipped"
        final_error = "全部步骤已跳过，没有执行有效步骤"
    else:
        final_status = "passed" if all_passed else "failed"
        final_error = None

    summary = RunSummary(
        status=final_status,
        duration_ms=total_ms,
        error_message=final_error,
        summary={
            "device_serial": serial,
            "executed_steps": executed_steps,
            **({"warning": "all_steps_skipped"} if final_status == "skipped" else {}),
            "total_steps": len(steps),
            "cancelled": cancelled_at is not None,
            "execution_mode": "desktop_usb_local",
        },
        idempotency_key=f"client-finish:{run_id}:{final_status}",
    )
    sink.on_finish(run_id, summary)
    return summary
