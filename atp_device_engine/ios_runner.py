"""Standalone iOS UI lowcode runner executed on macOS/desktop over local WDA USB forward."""

from __future__ import annotations

import math
import time
import xml.etree.ElementTree as ET
from typing import Any, Callable

from atp_device_engine.ios_driver import IosWdaClient, IosWdaError
from atp_device_engine.lowcode_runner import (
    AndroidRunCancelledError,
    _bounded_int,
    replace_vars_in_params,
    resolve_device_step,
)
from atp_device_engine.models import RunSummary, StepEvent
from atp_device_engine.sink import ExecutionSink
from atp_device_engine.step_screenshot import upload_step_screenshot
from atp_device_engine.visible_nodes import assert_count, assert_text, visible_nodes

_WAIT_SLICE_MS = 500


def _parse_finite_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return int(round(num))


def _find_ios_element_center(xml_source: str, params: dict[str, Any]) -> tuple[int, int] | None:
    target_label = str(params.get("label") or params.get("text") or "").strip()
    target_name = str(params.get("name") or params.get("resourceId") or params.get("resource_id") or "").strip()
    if not target_label and not target_name or not xml_source:
        return None
    try:
        root = ET.fromstring(xml_source)
    except ET.ParseError:
        return None

    for node in root.iter():
        if node.attrib.get("visible") == "false":
            continue
        matched = False
        if target_name and node.attrib.get("name", "").strip() == target_name:
            matched = True
        elif target_label and (
            node.attrib.get("label", "").strip() == target_label or node.attrib.get("value", "").strip() == target_label
        ):
            matched = True
        if not matched:
            continue
        try:
            x = float(node.attrib.get("x", "0"))
            y = float(node.attrib.get("y", "0"))
            w = float(node.attrib.get("width", "0"))
            h = float(node.attrib.get("height", "0"))
        except ValueError:
            continue
        if w > 0 and h > 0:
            return int(round(x + w / 2.0)), int(round(y + h / 2.0))
    return None


def _execute_ios_step(
    client: IosWdaClient,
    action: str,
    params: dict[str, Any],
    *,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    if action == "assert_element" and (params.get("strategy") or params.get("value")):
        value = params.get("value") or params.get("accessibility_id") or params.get("text")
        count = client.count_visible_elements(str(params.get("strategy") or "accessibility_id"), str(value or ""))
        return assert_count(count, params)
    if action in {"click", "input"} and params.get("strategy"):
        element = client.find_element(str(params["strategy"]), str(params.get("value") or ""))
        if action == "click":
            client.click_element(element)
        if action == "input":
            client.fill_element(element, str(params.get("text") or ""), clear=bool(params.get("clear", True)))
        return {"success": True}

    if action in {"click", "tap"}:
        center = (
            _find_ios_element_center(client.source(), params)
            if action == "click" and any(params.get(k) for k in ("text", "label", "name", "resourceId", "resource_id"))
            else None
        )
        if center is None:
            ix = _parse_finite_int(params.get("x"))
            iy = _parse_finite_int(params.get("y"))
            if ix is not None and iy is not None and ix >= 0 and iy >= 0:
                center = (ix, iy)
        if center is None:
            return {"success": False, "error": "未找到 iOS 控件且缺少有效坐标"}
        client.tap(center[0], center[1])
        return {"success": True}

    if action == "swipe":
        x1 = _parse_finite_int(params.get("x", params.get("x1", params.get("startX", 200))))
        y1 = _parse_finite_int(params.get("y", params.get("y1", params.get("startY", 600))))
        x2 = _parse_finite_int(params.get("to_x", params.get("x2", params.get("endX", 200))))
        y2 = _parse_finite_int(params.get("to_y", params.get("y2", params.get("endY", 200))))
        if None in (x1, y1, x2, y2):
            return {"success": False, "error": "滑动坐标必须为有限数值"}
        duration_ms = _bounded_int(params.get("duration_ms", params.get("duration")), 300, minimum=100, maximum=10000)
        assert x1 is not None and y1 is not None and x2 is not None and y2 is not None
        client.swipe(x1, y1, x2, y2, duration_ms=duration_ms)
        return {"success": True}

    if action == "input":
        text = str(params.get("text", params.get("value", "")) or "")
        if any(params.get(k) for k in ("targetText", "target_text", "name", "resourceId", "resource_id")):
            center = _find_ios_element_center(
                client.source(),
                {
                    "text": params.get("targetText") or params.get("target_text"),
                    "name": params.get("name") or params.get("resourceId") or params.get("resource_id"),
                },
            )
            if center is None:
                return {"success": False, "error": "未找到目标输入框"}
            client.tap(center[0], center[1])
            time.sleep(0.15)
        client.send_keys(text)
        return {"success": True}

    if action == "start_app":
        bundle_id = str(params.get("bundleId") or params.get("bundle_id") or params.get("package") or "").strip()
        if not bundle_id:
            return {"success": False, "error": "缺少 iOS bundleId"}
        client.launch_app(bundle_id)
        return {"success": True}

    if action == "stop_app":
        bundle_id = str(params.get("bundleId") or params.get("bundle_id") or params.get("package") or "").strip()
        if not bundle_id:
            return {"success": False, "error": "缺少 iOS bundleId"}
        client.terminate_app(bundle_id)
        return {"success": True}

    if action in {"press_key", "home"}:
        key = str(params.get("key", "HOME") or "HOME").upper()
        if key == "HOME":
            client.press_home()
            return {"success": True}
        return {"success": False, "error": f"iOS WDA 暂不支持按键: {key}"}

    if action in {"assert_text", "assert_element"}:
        try:
            root = ET.fromstring(client.source())
        except (ET.ParseError, TypeError, ValueError, LookupError):
            return {"success": False, "error": "无法解析当前界面层级 XML"}
        if action == "assert_text":
            return assert_text(root, params, ios=True)
        name = str(
            params.get("name")
            or params.get("resourceId")
            or params.get("resource_id")
            or params.get("accessibility_id")
            or params.get("value")
            or ""
        ).strip()
        label = str(params.get("label") or "").strip()
        text = str(params.get("text") or "").strip()
        if not (name or label or text):
            return {"success": False, "error": "元素断言缺少定位条件"}
        count = sum(
            (not name or node.get("name", "").strip() == name)
            and (not label or node.get("label", "").strip() == label)
            and (not text or any(node.get(k, "").strip() == text for k in ("label", "value", "text")))
            for node in visible_nodes(root)
        )
        return assert_count(count, params)

    if action == "wait":
        duration = float(params["seconds"]) * 1000 if params.get("seconds") is not None else params.get("ms", 1000)
        remaining = _bounded_int(duration, 1000, minimum=0, maximum=60000)
        while remaining > 0:
            if cancel_check and cancel_check():
                raise AndroidRunCancelledError("用户取消等待")
            chunk = min(_WAIT_SLICE_MS, remaining)
            time.sleep(chunk / 1000.0)
            remaining -= chunk
        return {"success": True}

    if action == "screenshot":
        return {"success": True, "data": {"manual_screenshot": True}}

    return {"success": False, "error": f"桌面端 iOS 引擎暂不支持该操作: {action}"}


def execute_ios_lowcode_case(
    client: IosWdaClient,
    *,
    udid: str,
    run_id: int,
    steps: list[dict[str, Any]],
    sink: ExecutionSink,
    extra_vars: dict[str, Any] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    screenshot_uploader: Callable[[int, bytes], str | None] | None = None,
) -> RunSummary:
    """Execute iOS UI lowcode steps over desktop USB WDA and publish via ``ExecutionSink``."""
    context_vars = {**{str(k): v for k, v in (extra_vars or {}).items()}, "DEVICE_UDID": udid}
    started = time.monotonic()
    first_evidence_error: str | None = None
    all_passed = True
    cancelled_at: int | None = None
    reported_steps = 0
    executed_steps = 0

    try:
        for idx, step_def in enumerate(steps):
            if cancel_check and cancel_check():
                cancelled_at = idx
                break

            resolved = resolve_device_step(step_def, "ios")
            if resolved is None:
                sink.on_step(
                    run_id,
                    StepEvent(
                        step_index=idx,
                        name=str(step_def.get("name") or f"step_{idx}"),
                        status="skipped",
                        duration_ms=0,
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
            step_start = time.monotonic()

            step_status = "passed"
            error_msg: str | None = None
            response_data: dict[str, Any] | None = None
            should_abort = False

            try:
                res = _execute_ios_step(client, action, params, cancel_check=cancel_check)
                if cancel_check and cancel_check():
                    raise AndroidRunCancelledError("用户取消执行")
                if res.get("success"):
                    raw_data = res.get("data")
                    response_data = dict(raw_data) if isinstance(raw_data, dict) else None
                else:
                    error_msg = str(res.get("error") or "iOS 步骤执行失败")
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
            except (IosWdaError, Exception) as exc:
                error_msg = str(exc)[:1000]
                step_status = "error"
                all_passed = False
                should_abort = error_strategy != "continue"

            reported_steps += 1
            if step_status != "skipped":
                executed_steps += 1
            required = action == "screenshot" and step_status == "passed"
            screenshot_url, evidence_error = upload_step_screenshot(
                idx, lambda: client.screenshot(), screenshot_uploader, required=required
            )
            if evidence_error:
                step_status = "failed"
                error_msg = evidence_error
                first_evidence_error = first_evidence_error or evidence_error
                all_passed = False
                should_abort = error_strategy != "continue"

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
    finally:
        client.delete_session()

    total_ms = max(0, int((time.monotonic() - started) * 1000))
    final_error: str | None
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
        final_error = first_evidence_error

    summary = RunSummary(
        status=final_status,
        duration_ms=total_ms,
        error_message=final_error,
        summary={
            "device_udid": udid,
            "executed_steps": executed_steps,
            **({"warning": "all_steps_skipped"} if final_status == "skipped" else {}),
            "total_steps": len(steps),
            "cancelled": cancelled_at is not None,
            "execution_mode": "desktop_ios_usb_local",
        },
        idempotency_key=f"client-finish:{run_id}:{final_status}",
    )
    sink.on_finish(run_id, summary)
    return summary
