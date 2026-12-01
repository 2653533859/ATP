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


def _find_ui_center(driver: AdbDriver, serial: str, params: dict[str, Any]) -> tuple[int, int] | None:
    text = params.get("text")
    resource_id = params.get("resourceId") or params.get("resource_id")
    content_desc = params.get("contentDesc") or params.get("content_desc")
    if not any((text, resource_id, content_desc)):
        return None

    raw_xml, _diag = dump_ui_hierarchy_xml(driver, serial, timeout=10)
    if not raw_xml:
        return None
    xml_text = extract_hierarchy_xml(raw_xml)
    if not xml_text:
        return None
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None

    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        matched = False
        if resource_id and node.attrib.get("resource-id", "").strip() == str(resource_id).strip():
            matched = True
        elif text and node.attrib.get("text", "").strip() == str(text).strip():
            matched = True
        elif content_desc and node.attrib.get("content-desc", "").strip() == str(content_desc).strip():
            matched = True
        if not matched:
            continue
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
        }
        if any(target_params.values()):
            click_res = _execute_adb_step(driver, serial, "click", target_params, cancel_check=cancel_check)
            if not click_res.get("success"):
                return click_res
            time.sleep(0.2)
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
        expected = str(params.get("text", "") or "")
        if not expected.strip():
            return {"success": False, "error": "文本断言缺少预期文本"}
        raw_xml, _diag = dump_ui_hierarchy_xml(driver, serial, timeout=10)
        if raw_xml and expected in raw_xml:
            return {"success": True}
        return {"success": False, "error": f"页面中未找到文本: {expected}"}

    if action == "assert_element":
        rid = str(params.get("resourceId") or params.get("resource_id") or "").strip()
        if not rid:
            return {"success": False, "error": "元素断言缺少 resourceId"}
        raw_xml, _diag = dump_ui_hierarchy_xml(driver, serial, timeout=10)
        if raw_xml and rid in raw_xml:
            return {"success": True}
        return {"success": False, "error": f"未找到元素: {rid}"}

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
) -> RunSummary:
    """Execute Android UI lowcode steps locally and report progress/results via ``ExecutionSink``."""
    context_vars = {**{str(k): str(v) for k, v in (extra_vars or {}).items()}, "DEVICE_SERIAL": serial}
    started = time.monotonic()
    all_passed = True
    cancelled_at: int | None = None
    executed_steps = 0

    for idx, step_def in enumerate(steps):
        if cancel_check and cancel_check():
            cancelled_at = idx
            break

        action = str(step_def.get("action") or "").strip().lower()
        step_name = str(step_def.get("name") or f"{action or 'step'}_{idx}")
        params = replace_vars_in_params(dict(step_def.get("params") or {}), context_vars)
        error_strategy = str(step_def.get("on_error") or step_def.get("error_strategy") or "abort").strip().lower()
        step_start = time.monotonic()

        step_status = "passed"
        error_msg: str | None = None
        response_data: dict[str, Any] | None = None
        should_abort = False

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
            else:
                error_msg = str(res.get("error") or "步骤执行失败")
                if error_strategy in {"ignore", "skip"}:
                    step_status = "skipped"
                else:
                    step_status = "failed"
                    all_passed = False
                    should_abort = error_strategy != "continue"
        except AndroidRunCancelledError:
            step_status = "cancelled"
            error_msg = "用户取消执行，本步骤未完成"
            cancelled_at = idx
            should_abort = True
        except Exception as exc:
            error_msg = str(exc)[:1000]
            step_status = "error"
            all_passed = False
            should_abort = error_strategy != "continue"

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

    next_unexecuted = (cancelled_at + 1) if cancelled_at is not None else executed_steps
    if cancelled_at is not None and next_unexecuted <= len(steps) - 1:
        start_skip = cancelled_at if executed_steps <= cancelled_at else cancelled_at + 1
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
            "total_steps": len(steps),
            "cancelled": cancelled_at is not None,
            "execution_mode": "desktop_usb_local",
        },
        idempotency_key=f"client-finish:{run_id}:{final_status}",
    )
    sink.on_finish(run_id, summary)
    return summary
