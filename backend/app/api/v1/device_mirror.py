"""
设备屏幕镜像 API

GET /api/v1/devices/{device_id}/screen  MJPEG 截图流
GET  /api/v1/devices/{device_id}/screenshot  单帧截图（PNG）
POST /api/v1/devices/{device_id}/tap         实时点击
POST /api/v1/devices/{device_id}/swipe       实时滑动
"""

import asyncio
import base64
import inspect
import io
import logging
import os
import re
import subprocess
import time
from typing import Any
from defusedxml import ElementTree as ET
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse, Response
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import settings
from app.models.device import Device, DeviceStatus
from app.models.user import User
from app.api.deps import assert_project_access, get_current_user, require_engineer
from app.services.adb_service import adb_subprocess_kwargs, sanitize_adb_input_text
from app.services.device_leases import get_active_device_lease
from app.services.device_packages import latest_snapshot, list_snapshots, save_snapshot, serialize_snapshot
from app.services.device_transport_metrics import device_transport_metrics
from app.schemas.device import (
    DeviceExecuteStepIn,
    DeviceKeyEventIn,
    DevicePackageSnapshotOut,
    DevicePackagesOut,
    DeviceSwipeIn,
    DeviceTapIn,
    DeviceTextInputIn,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["设备镜像"])

_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_ANCHOR_NOISE_RE = re.compile(r"^(?:\d{1,2}:\d{2}(?::\d{2})?|\d+(?:\.\d+)?%|\d+\+?|[\W_]+)$")
_DYNAMIC_TIME_RANGE_RE = re.compile(
    r"^(?:\[\s*)?\d{1,2}:\d{2}(?::\d{2})?\s*[,/\-]\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*\])?$"
)
_SYSTEM_ANCHOR_PACKAGES = {"com.android.systemui"}
_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")
_FOCUS_COMPONENT_RE = re.compile(
    r"(?:mCurrentFocus|mFocusedApp|topResumedActivity|mResumedActivity)"
    r"=[^\r\n]*?\s+([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)/([^\s\}]+)"
)


def _adb_env() -> dict[str, str]:
    env = os.environ.copy()
    server_socket = getattr(settings, "ADB_SERVER_SOCKET", "").strip()
    if server_socket:
        env["ADB_SERVER_SOCKET"] = server_socket
    return env


def _parse_package_list(output: str) -> list[str]:
    packages: set[str] = set()
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line.startswith("package:"):
            continue
        candidate = line[len("package:") :].strip()
        if "=" in candidate:
            candidate = candidate.rsplit("=", 1)[-1].strip()
        if _PACKAGE_RE.fullmatch(candidate):
            packages.add(candidate)
    return sorted(packages)


def _parse_foreground_app(output: str) -> tuple[str | None, str | None]:
    for match in _FOCUS_COMPONENT_RE.finditer(output):
        pkg = match.group(1).strip()
        act = match.group(2).strip().rstrip("}")
        if _PACKAGE_RE.fullmatch(pkg):
            return pkg, act or None
    return None, None


def _adb_device_packages(serial: str, include_system: bool = False, timeout: int = 10) -> dict[str, object] | None:
    """读取设备已安装包名列表及当前前台应用包名/Activity。"""
    pm_args = ["adb", "-s", serial, "shell", "pm", "list", "packages"]
    if not include_system:
        pm_args.append("-3")
    env = _adb_env()
    try:
        pm_proc = subprocess.run(pm_args, capture_output=True, text=True, timeout=timeout, env=env)
        if pm_proc.returncode != 0:
            return None
        packages = _parse_package_list(pm_proc.stdout or "")
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as exc:
        logger.warning("adb list packages failed for %s: %s", serial, exc)
        return None

    current_package: str | None = None
    current_activity: str | None = None
    for dump_cmd in (
        ["adb", "-s", serial, "shell", "dumpsys", "window", "displays"],
        ["adb", "-s", serial, "shell", "dumpsys", "activity", "activities"],
    ):
        try:
            dump_proc = subprocess.run(dump_cmd, capture_output=True, text=True, timeout=5, env=env)
            if dump_proc.returncode == 0 and dump_proc.stdout:
                current_package, current_activity = _parse_foreground_app(dump_proc.stdout)
                if current_package:
                    break
        except (subprocess.TimeoutExpired, FileNotFoundError, Exception):
            continue

    if current_package:
        packages = [current_package, *[pkg for pkg in packages if pkg != current_package]]
    return {
        "current_package": current_package,
        "current_activity": current_activity,
        "packages": packages,
    }


def _extract_hierarchy_xml(output: str) -> str | None:
    """从 uiautomator 的混合输出中提取完整 hierarchy XML。"""
    start = output.find("<hierarchy")
    if start < 0:
        return None
    end_marker = "</hierarchy>"
    end = output.find(end_marker, start)
    if end < 0:
        return None
    return output[start : end + len(end_marker)]


def _parse_bounds(value: str | None) -> tuple[int, int, int, int] | None:
    if not value:
        return None
    match = _BOUNDS_RE.fullmatch(value.strip())
    if not match:
        return None
    left, top, right, bottom = (int(item) for item in match.groups())
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def _is_unstable_locator_text(value: str) -> bool:
    """动态文案（进度条/时间区间/百分比）不适合作为录制定位 text/content-desc。"""
    stripped = " ".join((value or "").split())
    if not stripped:
        return False
    return bool(_DYNAMIC_TIME_RANGE_RE.fullmatch(stripped) or _ANCHOR_NOISE_RE.fullmatch(stripped))


def _parse_ui_target(output: str, x: int, y: int) -> dict[str, object] | None:
    """返回点击点命中的最佳可定位节点，无法解析时返回 None。"""
    hierarchy_xml = _extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return None

    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return None

    candidates: list[tuple[tuple[int, int, int, int], dict[str, object]]] = []
    for node in root.iter("node"):
        bounds = _parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        left, top, right, bottom = bounds
        if not (left <= x <= right and top <= y <= bottom):
            continue
        if node.attrib.get("visible-to-user") == "false":
            continue

        raw_text = node.attrib.get("text", "").strip()
        text = "" if _is_unstable_locator_text(raw_text) else raw_text
        resource_id = node.attrib.get("resource-id", "").strip()
        raw_desc = node.attrib.get("content-desc", "").strip()
        content_desc = "" if _is_unstable_locator_text(raw_desc) else raw_desc
        clickable = node.attrib.get("clickable") == "true"
        enabled = node.attrib.get("enabled", "true") != "false"
        meaningful = bool(text or resource_id or content_desc)
        area = (right - left) * (bottom - top)
        target = {
            "text": text or None,
            "resourceId": resource_id or None,
            "contentDesc": content_desc or None,
            "className": node.attrib.get("class", "").strip() or None,
            "bounds": {"left": left, "top": top, "right": right, "bottom": bottom},
            "clickable": clickable,
            "enabled": enabled,
        }
        # 优先可点击且有语义的节点，再选面积更小的深层节点，避免把整个页面当成目标。
        rank = (int(clickable and meaningful), int(meaningful), int(clickable), -area)
        candidates.append((rank, target))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    target = candidates[0][1]
    if not any(target.get(key) for key in ("text", "resourceId", "contentDesc")):
        return None
    return target


def _parse_ui_target_fallback_bounds(output: str, x: int, y: int) -> dict[str, int] | None:
    """无语义定位属性时，返回命中坐标的最小非全屏控件边界，供快捷图像框选预扩。"""
    hierarchy_xml = _extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return None
    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return None

    best: tuple[int, dict[str, int]] | None = None
    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        bounds = _parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        left, top, right, bottom = bounds
        if not (left <= x <= right and top <= y <= bottom):
            continue
        area = (right - left) * (bottom - top)
        if area <= 0:
            continue
        if best is None or area < best[0]:
            best = (area, {"left": left, "top": top, "right": right, "bottom": bottom})
    return best[1] if best is not None else None


def _parse_ui_hierarchy_nodes(output: str, *, limit: int = 500) -> list[dict[str, object]]:
    """提取可用于画布控件悬浮高亮的精简节点列表（按面积从大到小，或供前景最深层匹配）。"""
    hierarchy_xml = _extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return []
    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return []

    nodes: list[dict[str, object]] = []
    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        bounds = _parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        left, top, right, bottom = bounds
        raw_text = node.attrib.get("text", "").strip()
        raw_desc = node.attrib.get("content-desc", "").strip()
        nodes.append(
            {
                "bounds": {"left": left, "top": top, "right": right, "bottom": bottom},
                "area": (right - left) * (bottom - top),
                "text": "" if _is_unstable_locator_text(raw_text) else raw_text,
                "resourceId": node.attrib.get("resource-id", "").strip(),
                "contentDesc": "" if _is_unstable_locator_text(raw_desc) else raw_desc,
                "className": node.attrib.get("class", "").strip(),
                "packageName": node.attrib.get("package", "").strip(),
                "clickable": node.attrib.get("clickable") == "true",
                "enabled": node.attrib.get("enabled", "true") != "false",
                "isLeaf": len(node) == 0,
            }
        )
        if len(nodes) >= limit:
            break
    return nodes


def _is_noisy_anchor_text(text: str) -> bool:
    """过滤不适合作为断言文本的空白、超长、纯数字、时钟、电量或符号内容。"""
    stripped = text.strip()
    if len(stripped) < 2 or len(stripped) > 40 or "\n" in stripped or "\r" in stripped:
        return True
    return bool(_ANCHOR_NOISE_RE.fullmatch(stripped))


def _parse_ui_anchors(output: str) -> dict[str, object] | None:
    """从 UIAutomator XML 提取适合自动断言的文本、资源 ID 与描述锚点。"""
    hierarchy_xml = _extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return None

    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return None

    text_candidates: list[tuple[tuple[int, ...], str]] = []
    resource_candidates: list[tuple[tuple[int, ...], str]] = []
    desc_candidates: list[tuple[tuple[int, ...], str]] = []
    package_counts: dict[str, int] = {}

    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        bounds = _parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        pkg = node.attrib.get("package", "").strip()
        if pkg in _SYSTEM_ANCHOR_PACKAGES:
            continue
        if pkg:
            package_counts[pkg] = package_counts.get(pkg, 0) + 1

        left, top, right, bottom = bounds
        class_name = node.attrib.get("class", "").strip()
        is_edit = "EditText" in class_name
        clickable = node.attrib.get("clickable") == "true"
        enabled = node.attrib.get("enabled", "true") != "false"

        text = " ".join(node.attrib.get("text", "").split())
        if text and not is_edit and not _is_noisy_anchor_text(text):
            text_candidates.append(((int(enabled), int(not clickable), int(len(text) <= 20), -top, -left), text))

        resource_id = node.attrib.get("resource-id", "").strip()
        if (
            resource_id
            and ":id/" in resource_id
            and not resource_id.startswith(("android:id/", "com.android.systemui:id/"))
        ):
            has_label = bool(text or node.attrib.get("content-desc", "").strip())
            resource_candidates.append(
                ((int(enabled), int(not is_edit), int(has_label), int(clickable), -top, -left), resource_id)
            )

        content_desc = " ".join(node.attrib.get("content-desc", "").split())
        if content_desc and not _is_noisy_anchor_text(content_desc):
            desc_candidates.append(
                ((int(enabled), int(clickable), int(len(content_desc) <= 20), -top, -left), content_desc)
            )

    best_text = max(text_candidates, key=lambda item: item[0])[1] if text_candidates else None
    best_resource_id = max(resource_candidates, key=lambda item: item[0])[1] if resource_candidates else None
    best_content_desc = max(desc_candidates, key=lambda item: item[0])[1] if desc_candidates else None
    dominant_package = max(package_counts.items(), key=lambda item: item[1])[0] if package_counts else None

    if not any((best_text, best_resource_id, best_content_desc)):
        return None
    return {
        "text": best_text,
        "resourceId": best_resource_id,
        "contentDesc": best_content_desc,
        "packageName": dominant_package,
    }


def _adb_screenshot(serial: str, timeout: int = 10) -> bytes | None:
    """通过 adb 截图，返回 PNG 字节"""
    cmd = ["adb", "-s", serial, "exec-out", "screencap", "-p"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, **adb_subprocess_kwargs())
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
        return None
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
        logger.warning("adb screenshot failed for %s: %s", serial, e)
        return None


def _encode_screenshot(data: bytes, max_width: int | None, fmt: str) -> tuple[bytes, str]:
    """按需降采样/转码。截图轮询走 JPEG 540 宽时体积约为原 PNG 的 1/25，交互才跟手。"""
    if not max_width and fmt == "png":
        return data, "image/png"
    try:
        image = Image.open(io.BytesIO(data))
    except Exception:
        return data, "image/png"
    if max_width and image.width > max_width:
        height = max(1, round(image.height * (max_width / image.width)))
        image = image.resize((max_width, height), Image.BILINEAR)
    buffer = io.BytesIO()
    if fmt == "jpeg":
        image.convert("RGB").save(buffer, format="JPEG", quality=75)
        return buffer.getvalue(), "image/jpeg"
    image.save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue(), "image/png"


def _adb_input(serial: str, *args: str, timeout: int = 10) -> bool:
    """通过 adb shell input 执行实时交互。"""
    cmd = ["adb", "-s", serial, "shell", "input", *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, **adb_subprocess_kwargs())
        return proc.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
        logger.warning("adb input failed for %s: %s", serial, e)
        return False


def _ui_target_diagnostic(status: str, code: str | None = None) -> dict[str, str | None]:
    """构造不包含 ADB 原始输出的控件属性诊断。"""
    return {"status": status, "code": code}


def _read_ui_hierarchy_xml(serial: str, timeout: int = 10) -> tuple[str | None, dict[str, str | None]]:
    """通过 UIAutomator dump 并读取层级 XML，返回原始内容及脱敏诊断。"""
    hierarchy_path = "/sdcard/atp-ui-hierarchy.xml"
    dump_cmd = ["adb", "-s", serial, "shell", "uiautomator", "dump", hierarchy_path]
    cat_cmd = ["adb", "-s", serial, "shell", "cat", hierarchy_path]
    try:
        dump_proc = subprocess.run(dump_cmd, capture_output=True, timeout=timeout, **adb_subprocess_kwargs())
        if dump_proc.returncode != 0:
            output = ((dump_proc.stdout or b"") + (dump_proc.stderr or b"")).decode("utf-8", errors="replace")
            logger.warning("adb ui hierarchy dump failed for %s: %s", serial, output[-500:])
            return None, _ui_target_diagnostic("unavailable", "uiautomator_dump_failed")

        cat_proc = subprocess.run(cat_cmd, capture_output=True, timeout=timeout, **adb_subprocess_kwargs())
        if cat_proc.returncode != 0:
            logger.warning("adb ui hierarchy read failed for %s", serial)
            return None, _ui_target_diagnostic("unavailable", "uiautomator_read_failed")
        output = ((cat_proc.stdout or b"") + (cat_proc.stderr or b"")).decode("utf-8", errors="replace")
        return output, _ui_target_diagnostic("found")
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception) as e:
        logger.warning("adb ui hierarchy failed for %s: %s", serial, e)
        return None, _ui_target_diagnostic("unavailable", "uiautomator_request_failed")


def _adb_ui_target_diagnostic(
    serial: str, x: int, y: int, timeout: int = 10
) -> tuple[dict[str, object] | None, dict[str, str | None]]:
    """通过 UIAutomator dump 查找控件，并返回可供前端解释的脱敏状态。"""
    output, diagnostic = _read_ui_hierarchy_xml(serial, timeout=timeout)
    if output is None:
        return None, diagnostic
    target = _parse_ui_target(output, x, y)
    return target, _ui_target_diagnostic("found" if target else "not_found", None if target else "target_not_found")


def _adb_ui_anchors_diagnostic(
    serial: str, timeout: int = 10
) -> tuple[dict[str, object] | None, dict[str, str | None]]:
    """提取当前屏幕的稳定 UI 断言锚点，并返回可供前端解释的脱敏状态。"""
    output, diagnostic = _read_ui_hierarchy_xml(serial, timeout=timeout)
    if output is None:
        return None, diagnostic
    anchors = _parse_ui_anchors(output)
    return anchors, _ui_target_diagnostic("found" if anchors else "not_found", None if anchors else "anchor_not_found")


def _adb_ui_target(serial: str, x: int, y: int, timeout: int = 10) -> dict[str, object] | None:
    """兼容旧调用方：只返回控件，不暴露诊断字段。"""
    target, _ = _adb_ui_target_diagnostic(serial, x, y, timeout)
    return target


def _adb_ui_hierarchy_diagnostic(
    serial: str, timeout: int = 10
) -> tuple[list[dict[str, object]], dict[str, str | None]]:
    """读取并解析整屏可见控件层级列表，供前端悬浮高亮使用。"""
    output, diagnostic = _read_ui_hierarchy_xml(serial, timeout=timeout)
    if output is None:
        return [], diagnostic
    nodes = _parse_ui_hierarchy_nodes(output)
    return nodes, _ui_target_diagnostic("found" if nodes else "not_found", None if nodes else "hierarchy_empty")


def _use_android_worker() -> bool:
    return settings.ANDROID_MULTI_NODE_ENABLED or settings.ADB_SCAN_MODE.strip().lower() == "worker"


async def _dispatch_worker_operation(
    operation: str,
    serial: str,
    params: dict | None = None,
    *,
    worker_id: str | None = None,
    timeout_seconds: float = 15.0,
) -> dict:
    """将设备操作派发到设备所属 Android Worker，并等待受控结果。"""
    from app.services.android_worker_registry import (
        AndroidWorkerRegistryError,
        get_android_worker,
        worker_execution_queue,
    )
    from app.worker.tasks_device import run_android_device_operation

    call_params = dict(params or {})
    if settings.ANDROID_MULTI_NODE_ENABLED:
        target_worker = (worker_id or "").strip()
        if not target_worker:
            raise HTTPException(status_code=409, detail="device_unclaimed: 设备尚未认领归属节点，请先在设备管理中认领")
        try:
            worker_info = await get_android_worker(target_worker)
        except AndroidWorkerRegistryError as exc:
            raise HTTPException(status_code=503, detail=f"worker_registry_unavailable: {exc}") from exc
        if not worker_info:
            raise HTTPException(
                status_code=503,
                detail=f"worker_offline: 设备所属节点 '{target_worker}' 当前离线",
            )
        queue = worker_execution_queue(target_worker)
        call_params["expected_worker_id"] = target_worker
        if worker_info.get("instance_generation") is not None:
            call_params["expected_generation"] = worker_info.get("instance_generation")
    else:
        queue = settings.ANDROID_WORKER_QUEUE.strip() or "mobile_special"

    wait_timeout = max(1.0, min(float(timeout_seconds), 60.0))
    try:
        async_result = run_android_device_operation.apply_async(
            args=[operation, serial, call_params],
            queue=queue,
            ignore_result=False,
            expires=max(5, int(round(wait_timeout))),
        )
        result = await asyncio.to_thread(async_result.get, timeout=wait_timeout)
    except Exception as exc:
        logger.warning("Android Worker operation failed: %s %s: %s", operation, serial, exc)
        if settings.ANDROID_MULTI_NODE_ENABLED:
            is_timeout = isinstance(exc, TimeoutError) or any(
                token in str(exc).lower() for token in ("timeout", "timed out")
            )
            raise HTTPException(
                status_code=504 if is_timeout else 503,
                detail="operation_outcome_unknown: 设备操作超时或 Worker 不可用，结果未知且不会自动重试",
            ) from exc
        raise HTTPException(status_code=503, detail="Android Worker 不可用或设备操作超时") from exc

    if not isinstance(result, dict) or not result.get("ok"):
        detail = result.get("error") if isinstance(result, dict) else "Worker 返回结果无效"
        raise HTTPException(status_code=503, detail=str(detail or "Android Worker 操作失败"))
    return result


def _ensure_server_reachable_device(device: Any) -> None:
    if settings.ATP_LOCAL_MODE:
        return
    connection_mode = getattr(device, "connection_mode", None)
    worker_id = str(getattr(device, "worker_id", "") or "")
    if connection_mode == "client_owned" or worker_id.startswith("client:"):
        owner = getattr(device, "client_id", None) or worker_id or "ATP Desktop"
        raise HTTPException(
            status_code=503,
            detail=f"该设备仅连接在本地桌面客户端 ({owner})，当前网页端无法直连画面；请在 ATP Desktop 桌面客户端中操控。",
        )


async def _dispatch_for_device(
    device: Any,
    operation: str,
    params: dict | None = None,
    *,
    lease_token: str | None = None,
    timeout_seconds: float = 15.0,
) -> dict:
    _ensure_server_reachable_device(device)
    worker_id = getattr(device, "worker_id", None)
    sig_params = inspect.signature(_dispatch_worker_operation).parameters
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params.values())
    accepts_timeout = "timeout_seconds" in sig_params or has_var_kw
    accepts_worker_id = "worker_id" in sig_params or has_var_kw
    timeout_kw = {"timeout_seconds": timeout_seconds} if accepts_timeout else {}
    worker_kw = {"worker_id": worker_id} if (accepts_worker_id and settings.ANDROID_MULTI_NODE_ENABLED) else {}
    merged_params = dict(params or {})
    dev_id = getattr(device, "id", None)
    if dev_id is not None:
        merged_params.setdefault("device_id", int(dev_id))
    if settings.ANDROID_MULTI_NODE_ENABLED and lease_token:
        merged_params.setdefault("lease_token", lease_token)
    dispatch_params = None if (params is None and not merged_params) else merged_params
    return await _dispatch_worker_operation(
        operation,
        device.serial,
        dispatch_params,
        **worker_kw,
        **timeout_kw,
    )


async def _screenshot(serial: str, *, worker_id: str | None = None) -> bytes | None:
    if not _use_android_worker():
        return await asyncio.to_thread(_adb_screenshot, serial)
    if settings.ANDROID_MULTI_NODE_ENABLED:
        result = await _dispatch_worker_operation("screenshot", serial, worker_id=worker_id)
    else:
        result = await _dispatch_worker_operation("screenshot", serial)
    encoded = result.get("data_base64")
    if not isinstance(encoded, str) or not encoded:
        return None
    try:
        return base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        logger.warning("Android Worker returned invalid screenshot for %s", serial)
        return None


async def _get_online_device(device_id: int, db: AsyncSession) -> Device:
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    if device.status == DeviceStatus.offline:
        raise HTTPException(status_code=400, detail="设备离线")
    return device


async def _require_control_lease(db: AsyncSession, device_id: int, lease_token: str | None) -> None:
    """设备写操作必须使用当前租约，避免绕过工作台直接控制真机。"""
    if settings.ATP_LOCAL_MODE:
        return
    if not lease_token:
        raise HTTPException(status_code=409, detail="设备控制需要先获取有效租约")
    lease = await get_active_device_lease(db, device_id, lease_token)
    if lease is None:
        raise HTTPException(status_code=409, detail="设备租约不存在或已过期，请重新获取租约")


@router.get("/devices/{device_id}/screenshot")
async def device_screenshot(
    device_id: int,
    max_width: int | None = Query(default=None, ge=120, le=2160),
    fmt: str = Query(default="png", pattern="^(png|jpeg)$"),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """获取设备当前屏幕单帧截图；`max_width`/`fmt` 用于低带宽轮询（例如 JPEG 540 宽）。"""
    device = await _get_online_device(device_id, db)
    _ensure_server_reachable_device(device)
    started = time.monotonic()

    worker_id = getattr(device, "worker_id", None)
    try:
        data = (
            await _screenshot(device.serial, worker_id=worker_id)
            if settings.ANDROID_MULTI_NODE_ENABLED
            else await _screenshot(device.serial)
        )
    except HTTPException:
        device_transport_metrics.record(device.serial, "screenshot", time.monotonic() - started, success=False)
        raise
    if not data:
        device_transport_metrics.record(device.serial, "screenshot", time.monotonic() - started, success=False)
        raise HTTPException(status_code=503, detail="截图失败，请检查设备连接")

    encoded, media_type = await asyncio.to_thread(_encode_screenshot, data, max_width, fmt)
    device_transport_metrics.record(
        device.serial,
        "screenshot",
        time.monotonic() - started,
        success=True,
        byte_count=len(encoded),
    )
    return Response(content=encoded, media_type=media_type)


@router.post("/devices/{device_id}/tap")
async def device_tap(
    device_id: int,
    body: DeviceTapIn,
    db: AsyncSession = Depends(get_db),
    lease_token: str | None = Header(default=None, alias="X-Device-Lease-Token"),
    _=Depends(require_engineer),
):
    """在设备屏幕坐标执行实时点击。"""
    device = await _get_online_device(device_id, db)
    await _require_control_lease(db, device_id, lease_token)
    started = time.monotonic()
    if _use_android_worker():
        try:
            await _dispatch_for_device(device, "tap", {"x": body.x, "y": body.y}, lease_token=lease_token)
        except HTTPException:
            device_transport_metrics.record(device.serial, "tap", time.monotonic() - started, success=False)
            raise
        device_transport_metrics.record(device.serial, "tap", time.monotonic() - started, success=True)
        return {"success": True}
    ok = await asyncio.to_thread(_adb_input, device.serial, "tap", str(body.x), str(body.y))
    device_transport_metrics.record(device.serial, "tap", time.monotonic() - started, success=ok)
    if not ok:
        raise HTTPException(status_code=503, detail="点击失败，请检查设备连接")
    return {"success": True}


@router.get("/devices/{device_id}/ui-target")
async def device_ui_target(
    device_id: int,
    x: int = Query(..., ge=0),
    y: int = Query(..., ge=0),
    include_fallback_bounds: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """根据屏幕坐标返回 UIAutomator 中对应的可定位控件。"""
    device = await _get_online_device(device_id, db)
    _ensure_server_reachable_device(device)
    started = time.monotonic()
    want_bounds = include_fallback_bounds is True
    if _use_android_worker():
        try:
            ui_params: dict[str, Any] = {"x": x, "y": y}
            if want_bounds:
                ui_params["include_fallback_bounds"] = True
            result = await _dispatch_for_device(
                device,
                "ui_target",
                ui_params,
            )
        except HTTPException:
            device_transport_metrics.record(device.serial, "ui_target", time.monotonic() - started, success=False)
            raise
        device_transport_metrics.record(
            device.serial,
            "ui_target",
            time.monotonic() - started,
            success=result.get("target") is not None,
        )
        response: dict[str, object] = {"target": result.get("target")}
        if result.get("diagnostic") is not None:
            response["diagnostic"] = result["diagnostic"]
        if want_bounds and result.get("fallback_bounds") is not None:
            response["fallback_bounds"] = result["fallback_bounds"]
        return response
    if want_bounds:
        output, diagnostic = await asyncio.to_thread(_read_ui_hierarchy_xml, device.serial)
        target = _parse_ui_target(output, x, y) if output is not None else None
        fallback_bounds = (
            _parse_ui_target_fallback_bounds(output, x, y) if (output is not None and target is None) else None
        )
        if output is not None:
            diagnostic = _ui_target_diagnostic(
                "found" if target else "not_found", None if target else "target_not_found"
            )
    else:
        target, diagnostic = await asyncio.to_thread(_adb_ui_target_diagnostic, device.serial, x, y)
        fallback_bounds = None
    device_transport_metrics.record(device.serial, "ui_target", time.monotonic() - started, success=target is not None)
    payload: dict[str, object] = {"target": target, "diagnostic": diagnostic}
    if want_bounds and fallback_bounds is not None:
        payload["fallback_bounds"] = fallback_bounds
    return payload


@router.get("/devices/{device_id}/ui-anchors")
async def device_ui_anchors(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """提取设备当前屏幕可用于自动断言的稳定控件锚点。"""
    device = await _get_online_device(device_id, db)
    _ensure_server_reachable_device(device)
    started = time.monotonic()
    if _use_android_worker():
        try:
            result = await _dispatch_for_device(device, "ui_anchors")
        except HTTPException:
            device_transport_metrics.record(device.serial, "ui_anchors", time.monotonic() - started, success=False)
            raise
        device_transport_metrics.record(
            device.serial,
            "ui_anchors",
            time.monotonic() - started,
            success=result.get("anchors") is not None,
        )
        response: dict[str, object] = {"anchors": result.get("anchors")}
        if result.get("diagnostic") is not None:
            response["diagnostic"] = result["diagnostic"]
        return response
    anchors, diagnostic = await asyncio.to_thread(_adb_ui_anchors_diagnostic, device.serial)
    device_transport_metrics.record(
        device.serial, "ui_anchors", time.monotonic() - started, success=anchors is not None
    )
    return {"anchors": anchors, "diagnostic": diagnostic}


@router.get("/devices/{device_id}/ui-hierarchy")
async def device_ui_hierarchy(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """提取设备当前屏可见 UI 控件树节点，用于画布悬浮高亮与交互提示。"""
    device = await _get_online_device(device_id, db)
    _ensure_server_reachable_device(device)
    started = time.monotonic()
    if _use_android_worker():
        try:
            result = await _dispatch_for_device(device, "ui_hierarchy")
        except HTTPException:
            device_transport_metrics.record(device.serial, "hierarchy", time.monotonic() - started, success=False)
            raise
        nodes = result.get("nodes") if isinstance(result.get("nodes"), list) else []
        device_transport_metrics.record(
            device.serial,
            "hierarchy",
            time.monotonic() - started,
            success=bool(nodes),
            byte_count=len(str(nodes)),
        )
        return {"nodes": nodes, "diagnostic": result.get("diagnostic")}
    nodes, diagnostic = await asyncio.to_thread(_adb_ui_hierarchy_diagnostic, device.serial)
    device_transport_metrics.record(
        device.serial,
        "hierarchy",
        time.monotonic() - started,
        success=bool(nodes),
        byte_count=len(str(nodes)),
    )
    return {"nodes": nodes, "diagnostic": diagnostic}


@router.get("/devices/{device_id}/transport-metrics")
async def device_transport_metrics_snapshot(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """查看设备最近操作链路耗时、失败与吞吐字节诊断快照。"""
    device = await _get_device_record(db, device_id)
    return device_transport_metrics.snapshot(device.serial)


@router.post("/devices/{device_id}/transport-metrics/reset")
async def device_transport_metrics_reset(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_engineer),
):
    """清空指定设备的链路统计滑窗样本。"""
    device = await _get_device_record(db, device_id)
    device_transport_metrics.reset(device.serial)
    return {"reset": True, "serial": device.serial}


async def _get_device_record(db: AsyncSession, device_id: int) -> Device:
    """读快照不要求设备在线：历史与缓存离线也要能看。"""
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    return device


_package_captures: set[int] = set()


async def _read_device_packages(
    serial: str,
    include_system: bool = False,
    *,
    worker_id: str | None = None,
) -> dict[str, object] | None:
    if _use_android_worker():
        try:
            if settings.ANDROID_MULTI_NODE_ENABLED:
                result = await _dispatch_worker_operation(
                    "packages",
                    serial,
                    {"include_system": include_system},
                    worker_id=worker_id,
                )
            else:
                result = await _dispatch_worker_operation("packages", serial, {"include_system": include_system})
        except HTTPException as exc:
            logger.warning("Android Worker packages read failed for %s: %s", serial, exc.detail)
            return None
        raw = result.get("packages")
        return {
            "current_package": result.get("current_package"),
            "current_activity": result.get("current_activity"),
            "packages": raw if isinstance(raw, list) else [],
        }
    return await asyncio.to_thread(_adb_device_packages, serial, include_system)


async def _capture_device_packages(
    device_id: int,
    serial: str,
    user_id: int | None,
    include_system: bool,
    worker_id: str | None = None,
) -> None:
    """后台执行 ADB 读取并落库；同一设备并发点击只跑一次。"""
    if device_id in _package_captures:
        return
    _package_captures.add(device_id)
    try:
        payload = (
            await _read_device_packages(serial, include_system, worker_id=worker_id)
            if settings.ANDROID_MULTI_NODE_ENABLED
            else await _read_device_packages(serial, include_system)
        )
        if payload is None:
            logger.warning("Device package capture failed: device=%s serial=%s", device_id, serial)
            return
        from app.core.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            await save_snapshot(
                db,
                device_id=device_id,
                serial=serial,
                payload=payload,
                source="refresh",
                triggered_by=user_id,
            )
            await db.commit()
    except Exception:
        logger.exception("Device package capture crashed: device=%s", device_id)
    finally:
        _package_captures.discard(device_id)


@router.get("/devices/{device_id}/packages", response_model=DevicePackagesOut)
async def device_packages(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """读取最近一次设备包名快照；没有快照时返回空列表并标记 stale。"""
    device = await _get_device_record(db, device_id)
    snapshot = await latest_snapshot(db, device_id)
    if snapshot is None:
        return DevicePackagesOut(device_id=device_id, serial=device.serial)
    return DevicePackagesOut(**serialize_snapshot(snapshot))


@router.get("/devices/{device_id}/packages/history", response_model=list[DevicePackageSnapshotOut])
async def device_package_history(
    device_id: int,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """按时间倒序返回设备包名读取历史。"""
    await _get_device_record(db, device_id)
    rows = await list_snapshots(db, device_id, limit)
    return [DevicePackageSnapshotOut.model_validate(row) for row in rows]


async def _require_multi_node_device_worker(device: Device) -> str | None:
    """Validate claimed worker_id and live registration upfront before background/streaming work."""
    worker_id = (getattr(device, "worker_id", None) or "").strip()
    if not settings.ANDROID_MULTI_NODE_ENABLED or settings.ATP_LOCAL_MODE:
        return worker_id or None
    if not worker_id:
        raise HTTPException(status_code=409, detail="device_unclaimed: 设备尚未认领归属节点，请先在设备管理中认领")
    from app.services.android_worker_registry import AndroidWorkerRegistryError, get_android_worker

    try:
        worker_info = await get_android_worker(worker_id)
    except AndroidWorkerRegistryError as exc:
        raise HTTPException(status_code=503, detail=f"worker_registry_unavailable: {exc}") from exc
    if not worker_info:
        raise HTTPException(status_code=503, detail=f"worker_offline: 设备所属节点 '{worker_id}' 当前离线")
    return worker_id


@router.post("/devices/{device_id}/packages/refresh", status_code=202)
async def refresh_device_packages(
    device_id: int,
    background: BackgroundTasks,
    include_system: bool = Query(default=False, description="是否包含系统预装包名"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    """异步触发一次设备包名读取；结果写入快照历史，前端轮询 GET。"""
    device = await _get_online_device(device_id, db)
    worker_id = await _require_multi_node_device_worker(device)
    if settings.ANDROID_MULTI_NODE_ENABLED:
        background.add_task(
            _capture_device_packages,
            device_id,
            device.serial,
            current_user.id,
            include_system,
            worker_id,
        )
    else:
        background.add_task(
            _capture_device_packages,
            device_id,
            device.serial,
            current_user.id,
            include_system,
        )
    return {"status": "queued", "device_id": device_id, "serial": device.serial}


@router.post("/devices/{device_id}/swipe")
async def device_swipe(
    device_id: int,
    body: DeviceSwipeIn,
    db: AsyncSession = Depends(get_db),
    lease_token: str | None = Header(default=None, alias="X-Device-Lease-Token"),
    _=Depends(require_engineer),
):
    """在设备屏幕坐标执行实时滑动。"""
    device = await _get_online_device(device_id, db)
    await _require_control_lease(db, device_id, lease_token)
    started = time.monotonic()
    duration_ms = max(100, min(body.duration_ms, 5000))
    if _use_android_worker():
        try:
            await _dispatch_for_device(
                device,
                "swipe",
                {"x1": body.x1, "y1": body.y1, "x2": body.x2, "y2": body.y2, "duration_ms": duration_ms},
                lease_token=lease_token,
            )
        except HTTPException:
            device_transport_metrics.record(device.serial, "swipe", time.monotonic() - started, success=False)
            raise
        device_transport_metrics.record(device.serial, "swipe", time.monotonic() - started, success=True)
        return {"success": True}
    ok = await asyncio.to_thread(
        _adb_input,
        device.serial,
        "swipe",
        str(body.x1),
        str(body.y1),
        str(body.x2),
        str(body.y2),
        str(duration_ms),
    )
    device_transport_metrics.record(device.serial, "swipe", time.monotonic() - started, success=ok)
    if not ok:
        raise HTTPException(status_code=503, detail="滑动失败，请检查设备连接")
    return {"success": True}


@router.post("/devices/{device_id}/keyevent")
async def device_keyevent(
    device_id: int,
    body: DeviceKeyEventIn,
    db: AsyncSession = Depends(get_db),
    lease_token: str | None = Header(default=None, alias="X-Device-Lease-Token"),
    _=Depends(require_engineer),
):
    """在设备屏幕上执行按键事件（如 Home, Back, Power 等）。"""
    device = await _get_online_device(device_id, db)
    await _require_control_lease(db, device_id, lease_token)
    started = time.monotonic()
    keycode_str = str(body.keycode).strip()
    if _use_android_worker():
        try:
            await _dispatch_for_device(device, "keyevent", {"keycode": keycode_str}, lease_token=lease_token)
        except HTTPException:
            device_transport_metrics.record(device.serial, "keyevent", time.monotonic() - started, success=False)
            raise
        device_transport_metrics.record(device.serial, "keyevent", time.monotonic() - started, success=True)
        return {"success": True, "keycode": keycode_str}
    ok = await asyncio.to_thread(_adb_input, device.serial, "keyevent", keycode_str)
    device_transport_metrics.record(device.serial, "keyevent", time.monotonic() - started, success=ok)
    if not ok:
        raise HTTPException(status_code=503, detail="按键执行失败，请检查设备连接")
    return {"success": True, "keycode": keycode_str}


@router.post("/devices/{device_id}/text")
async def device_text(
    device_id: int,
    body: DeviceTextInputIn,
    db: AsyncSession = Depends(get_db),
    lease_token: str | None = Header(default=None, alias="X-Device-Lease-Token"),
    _=Depends(require_engineer),
):
    """向设备当前激活输入框输入文本。"""
    device = await _get_online_device(device_id, db)
    await _require_control_lease(db, device_id, lease_token)
    started = time.monotonic()
    # adb 会把参数拼成一行交给设备端 shell：必须转义元字符，否则 ; & $ ( 等会被当作命令执行
    safe_text = sanitize_adb_input_text(body.text)
    if not safe_text:
        raise HTTPException(status_code=422, detail="文本不包含可输入的字符")
    if _use_android_worker():
        try:
            await _dispatch_for_device(device, "text", {"text": safe_text}, lease_token=lease_token)
        except HTTPException:
            device_transport_metrics.record(device.serial, "text", time.monotonic() - started, success=False)
            raise
        device_transport_metrics.record(device.serial, "text", time.monotonic() - started, success=True)
        return {"success": True}
    ok = await asyncio.to_thread(_adb_input, device.serial, "text", safe_text)
    device_transport_metrics.record(device.serial, "text", time.monotonic() - started, success=ok)
    if not ok:
        raise HTTPException(status_code=503, detail="文本输入失败，请检查设备连接")
    return {"success": True}


async def _mjpeg_generator(serial: str, fps: float = 2.0, *, worker_id: str | None = None):
    """生成 MJPEG 帧流"""
    interval = 1.0 / fps
    consecutive_failures = 0
    while True:
        try:
            data = (
                await _screenshot(serial, worker_id=worker_id)
                if settings.ANDROID_MULTI_NODE_ENABLED
                else await _screenshot(serial)
            )
        except HTTPException:
            data = None
        if data:
            consecutive_failures = 0
            # MJPEG boundary frame (PNG → 直接推送，前端用 img 标签轮询更简单)
            yield (
                b"--frame\r\n"
                b"Content-Type: image/png\r\n"
                b"Content-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n"
            )
        else:
            consecutive_failures += 1
            if consecutive_failures >= 5:
                break
        await asyncio.sleep(interval)


@router.get("/devices/{device_id}/screen")
async def device_screen_stream(
    device_id: int,
    fps: float = 2.0,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """MJPEG 设备屏幕实时流"""
    device = await _get_online_device(device_id, db)
    worker_id = await _require_multi_node_device_worker(device)

    fps = max(0.5, min(fps, 5.0))

    stream = (
        _mjpeg_generator(device.serial, fps, worker_id=worker_id)
        if settings.ANDROID_MULTI_NODE_ENABLED
        else _mjpeg_generator(device.serial, fps)
    )
    return StreamingResponse(
        stream,
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


async def _execute_single_visual_image_step(
    device: Device,
    action: str,
    params: dict[str, Any],
    *,
    project_id: int | None,
    timeout_seconds: float,
    lease_token: str | None = None,
) -> dict[str, Any]:
    from app.core.minio_client import read_bytes as _read_bytes
    from app.services.strict_image_matcher import (
        assert_image_strict,
        locate_image_two_frame_stable,
        validate_visual_template_object_name,
    )
    from app.services.visual_assertion import parse_image_template_bytes

    obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
    if obj_name and not obj_name.startswith("data:image/"):
        if project_id is None:
            raise HTTPException(status_code=422, detail="使用对象存储视觉模板时必须提供 project_id")
        try:
            safe_obj = validate_visual_template_object_name(obj_name, project_id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            tpl_bytes = await asyncio.to_thread(_read_bytes, safe_obj)
        except Exception as exc:
            return {"success": False, "error": f"加载图像模板失败: {exc}", "data": None}
    else:
        raw_tpl = params.get("template_base64") or params.get("image_base64") or params.get("template") or ""
        if not raw_tpl:
            raise HTTPException(status_code=422, detail="缺少视觉模板（image_object_name 或 template_base64）")
        try:
            tpl_bytes = parse_image_template_bytes(str(raw_tpl))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    async def _cap() -> bytes | None:
        if _use_android_worker():
            worker_id = getattr(device, "worker_id", None)
            return await _screenshot(device.serial, worker_id=worker_id)
        return await asyncio.to_thread(_adb_screenshot, device.serial)

    img_opts = params.get("image_options") if isinstance(params.get("image_options"), dict) else None
    if action == "click_image":
        diag = await locate_image_two_frame_stable(
            _cap,
            tpl_bytes,
            image_options=img_opts,
            platform="android",
            timeout_seconds=timeout_seconds,
        )
        if diag.get("status") != "matched" or not diag.get("point"):
            return {
                "success": False,
                "error": f"{diag.get('error_code') or 'E2005_IMAGE_NOT_MATCHED'}: {diag.get('reason') or '图像点击定位失败'}",
                "data": {"image_match": diag},
            }
        pt = diag["point"]
        if _use_android_worker():
            await _dispatch_for_device(device, "tap", {"x": int(pt[0]), "y": int(pt[1])}, lease_token=lease_token)
        else:
            ok_tap = await asyncio.to_thread(_adb_input, device.serial, "tap", str(int(pt[0])), str(int(pt[1])))
            if not ok_tap:
                return {"success": False, "error": "图像点击提交失败", "data": {"image_match": diag}}
        return {"success": True, "error": None, "data": {"image_match": diag, "clicked_point": pt}}

    match_mode = "not_exists" if str(params.get("match_mode") or "exists") == "not_exists" else "exists"
    passed_img, diag = await assert_image_strict(
        _cap,
        tpl_bytes,
        match_mode=match_mode,
        image_options=img_opts,
        platform="android",
        timeout_seconds=timeout_seconds,
    )
    if not passed_img:
        return {
            "success": False,
            "error": f"{diag.get('error_code') or 'E2004_ASSERT_IMAGE_FAILED'}: {diag.get('reason') or '图像断言失败'}",
            "data": {"image_match": diag},
        }
    return {"success": True, "error": None, "data": {"image_match": diag}}


_READONLY_STEP_ACTIONS = frozenset(
    {"assert_text", "assert_element", "assert_visual_element", "assert_image", "wait", "screenshot", "extract_by_ocr"}
)


@router.post("/devices/{device_id}/execute-step")
async def device_execute_step(
    device_id: int,
    body: DeviceExecuteStepIn,
    db: AsyncSession = Depends(get_db),
    lease_token: str | None = Header(default=None, alias="X-Device-Lease-Token"),
    _=Depends(require_engineer),
):
    """在已获取控制权的设备上实时试跑单个 Android 低代码步骤。"""
    device = await _get_online_device(device_id, db)
    action = str(body.action or "").strip().lower()
    if action not in _READONLY_STEP_ACTIONS:
        await _require_control_lease(db, device_id, lease_token)
    started = time.monotonic()
    params = dict(body.params or {})
    if body.project_id is not None:
        from app.models.user_project import ProjectRole

        if isinstance(_, User):
            await assert_project_access(db, _, body.project_id, ProjectRole.viewer)

    raw_timeout = body.timeout_seconds if body.timeout_seconds is not None else params.get("timeout", 10.0)
    try:
        if isinstance(raw_timeout, bool):
            raise ValueError("bool timeout")
        timeout_sec = max(1.0, min(float(raw_timeout), 60.0))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="timeout_seconds 必须为 1~60 之间的数字") from exc

    try:
        if action in {"click_image", "assert_image"}:
            result = await _execute_single_visual_image_step(
                device,
                action,
                params,
                project_id=body.project_id,
                timeout_seconds=timeout_sec,
                lease_token=lease_token,
            )
        elif _use_android_worker():
            worker_res = await _dispatch_for_device(
                device,
                "execute_step",
                {"action": action, "step_params": params},
                lease_token=lease_token,
                timeout_seconds=timeout_sec,
            )
            result = dict(worker_res.get("step_result") or {"success": False, "error": "Worker 未返回步骤结果"})
        else:
            from app.worker.executors.android_lowcode_executor import _execute_step_sync

            try:
                result = await asyncio.wait_for(
                    asyncio.to_thread(_execute_step_sync, device.serial, action, params),
                    timeout=timeout_sec,
                )
            except asyncio.TimeoutError as exc:
                raise HTTPException(status_code=504, detail=f"单步试跑超时（>{timeout_sec:.0f}s）") from exc
    except HTTPException:
        device_transport_metrics.record(device.serial, "execute_step", time.monotonic() - started, success=False)
        raise
    except Exception as exc:
        device_transport_metrics.record(device.serial, "execute_step", time.monotonic() - started, success=False)
        raise HTTPException(status_code=500, detail=f"单步试跑失败: {exc}") from exc

    duration_ms = max(0, int((time.monotonic() - started) * 1000))
    ok = bool(result.get("success"))
    device_transport_metrics.record(device.serial, "execute_step", time.monotonic() - started, success=ok)
    return {
        "success": ok,
        "error": result.get("error"),
        "duration_ms": duration_ms,
        "data": result.get("data"),
    }
