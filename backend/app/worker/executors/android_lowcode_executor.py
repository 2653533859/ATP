"""
Android UI 低代码执行器（uiautomator2 API 调用）

支持的操作类型：
  - click: 点击元素（text/resourceId/xpath/坐标）
  - long_click: 长按元素
  - swipe: 滑动（方向或坐标）
  - input: 输入文本
  - press_key: 按下按键（home/back/enter 等）
  - screenshot: 手动截图
  - assert_text: 断言文本存在
  - assert_element: 断言元素存在
  - wait: 等待指定时间
  - start_app: 启动应用
  - stop_app: 停止应用
  - rotate: 切换屏幕方向
  - grant_permission/revoke_permission: 授予或撤销应用权限
  - network_profile: 切换 Wi-Fi/移动网络/飞行模式
  - background/foreground: 切换应用前后台

步骤数据结构（存储在 config.steps 数组中）:
  {
    "action": "click",
    "name": "点击登录按钮",
    "params": { "text": "登录" }
  }
"""

import asyncio
import copy
import logging
import math
import re
import shlex
import subprocess
import tempfile
from defusedxml import ElementTree as ET
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.minio_client import read_bytes, upload_bytes, upload_file, presigned_url
from app.services.strict_image_matcher import (
    assert_image_strict,
    locate_image_two_frame_stable,
    validate_visual_template_object_name,
)
from app.services.visual_assertion import parse_image_template_bytes
from app.services.adb_service import adb_subprocess_kwargs
from app.services.gif_recorder import generate_and_upload_run_gif
from app.models.apk import Apk
from app.models.case import RunStatus, StepResult, TestCase, TestRun
from app.models.device import Device
from app.models.project import Module
from app.schemas.android_precheck import PrecheckStatus
from app.services.adb_service import sanitize_adb_input_text
from app.services.android_agent.strict_replay import (
    STRICT_ACTIONS,
    STRICT_PASSTHROUGH_ACTIONS,
    StrictReplayEngine,
    connect_strict_engine,
)
from app.services.android_precheck import precheck_android_execution
from app.services.device_compatibility import DeviceCompatibilityError, build_android_device_matrix
from app.services.device_leases import (
    DeviceLeaseConflict,
    acquire_device_lease,
    heartbeat_device_lease,
    release_device_lease,
)
from app.services.device_resolution import DeviceResolutionError, resolve_device_async
from app.services.dataset_execution import redact_execution_evidence
from app.services.mobile_special.preflight import AndroidPreflightError, run_android_preflight
from app.services.direct_server_sink import DirectServerSink, ExecutionSink, RunSummary, StepEvent
from app.worker.executors.events import safe_publish_run_event as _safe_publish
from app.services.step_outcome import (
    SKIP_REASON_LEASE_LOST,
    SKIP_REASON_UPSTREAM_ABORTED,
    SKIP_REASON_USER_CANCELLED,
    build_synthetic_skipped_step,
    evaluate_step_failure_outcome,
    normalize_error_strategy,
)
from app.services.step_result_collector import StepResultBatchCollector
from app.services.step_retry import execute_ui_step_with_retry, parse_ui_retry_count
from app.services.web_run_control import clear_cancel_request, is_cancel_requested

logger = logging.getLogger(__name__)

VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")
# 租约本地期限的安全余量：心跳之后在 TTL 到期前预留这段时间，避免边界上发出写操作。
LEASE_SAFETY_MARGIN_SECONDS = 30
CANCEL_POLL_INTERVAL_SECONDS = 0.5
# 不写设备的步骤：执行前只检查取消，不要求租约本地期限。
_NON_WRITE_ACTIONS = frozenset(
    {"assert_text", "assert_element", "assert_visual_element", "extract_by_ocr", "wait", "screenshot"}
)


class AndroidRunCancelled(Exception):
    """用户请求取消当前 Android 低代码运行。"""


class AndroidLeaseLost(Exception):
    """设备租约失效（被回收、设备掉线或续期失败），不得继续写设备。"""


class AndroidRunControl:
    """单次运行的执行控制：协作式取消 + 设备租约续期与写前复核。

    ``refresh`` 在事件循环中按步骤调用，负责续期并记录本地期限；
    ``assert_write_allowed`` 在执行线程内、每次写设备前调用，只做本地判断，不访问数据库。
    """

    def __init__(
        self,
        run_id: int,
        *,
        cancel_run_ids: tuple[int, ...] = (),
        device_id: int | None = None,
        device_serial: str | None = None,
        lease_token: str | None = None,
        ttl_seconds: int = 900,
    ):
        self.run_id = run_id
        self.cancel_run_ids = tuple(dict.fromkeys((run_id, *cancel_run_ids)))
        self.device_id = device_id
        self.device_serial = device_serial
        self.lease_token = lease_token
        self.ttl_seconds = ttl_seconds
        self.heartbeats = 0
        self._cancel_checked_at: float | None = None
        self._deadline: float | None = (
            time.monotonic() + max(1, ttl_seconds - LEASE_SAFETY_MARGIN_SECONDS) if lease_token else None
        )

    @property
    def holds_lease(self) -> bool:
        return bool(self.lease_token and self.device_id is not None)

    def check_cancel(self) -> None:
        # 服务器模式下每次检查都会访问 Redis；短时间内重复检查复用上次的“未取消”结论。
        now = time.monotonic()
        if self._cancel_checked_at is not None and now - self._cancel_checked_at < CANCEL_POLL_INTERVAL_SECONDS:
            return
        if any(is_cancel_requested(run_id) for run_id in self.cancel_run_ids):
            raise AndroidRunCancelled("用户取消执行")
        self._cancel_checked_at = now

    def assert_write_allowed(self) -> None:
        self.check_cancel()
        if self._deadline is not None and time.monotonic() >= self._deadline:
            raise AndroidLeaseLost("设备租约已到期，未续期前禁止继续操作设备")

    async def refresh(self, db: AsyncSession) -> None:
        if self.device_id is None or not self.lease_token:
            return
        try:
            await heartbeat_device_lease(db, self.device_id, self.lease_token, ttl_seconds=self.ttl_seconds)
            await db.commit()
        except DeviceLeaseConflict as exc:
            self._deadline = time.monotonic()
            raise AndroidLeaseLost(f"设备租约已失效: {exc}") from exc
        self.heartbeats += 1
        self._deadline = time.monotonic() + max(1, self.ttl_seconds - LEASE_SAFETY_MARGIN_SECONDS)


def _lease_ttl(cfg: dict[str, Any]) -> int:
    try:
        return max(900, int(cfg.get("device_lease_ttl_seconds", 900)))
    except (TypeError, ValueError):
        return 900


def _strict_replay_package(cfg: dict[str, Any], steps: list[dict[str, Any]], apk_package: str | None) -> str | None:
    """严格回放的目标包名：用例配置 > 绑定 APK > 第一个 start_app 步骤。"""
    for candidate in (cfg.get("app_package"), apk_package):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    for step in steps:
        if isinstance(step, dict) and step.get("action") == "start_app":
            package = (step.get("params") or {}).get("package")
            if isinstance(package, str) and package.strip() and "{{" not in package:
                return package.strip()
    return None


def _is_step_disabled(step: Any) -> bool:
    """判断步骤是否被禁用；支持顶层 disabled 与 params.disabled。"""
    if not isinstance(step, dict):
        return False
    if bool(step.get("disabled")):
        return True
    params = step.get("params")
    return isinstance(params, dict) and bool(params.get("disabled"))


def _parse_start_step_index(cfg: dict[str, Any], extra_vars: dict[str, Any] | None) -> int:
    raw = (extra_vars or {}).get("start_step_index")
    if raw is None:
        raw = cfg.get("start_step_index")
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def _replace_vars(text: str, context: dict[str, str]) -> str:
    if not text:
        return text
    return VAR_PATTERN.sub(lambda m: context.get(m.group(1), m.group(0)), text)


def _replace_vars_in_params(params: dict, context: dict[str, str]) -> dict:
    result = {}
    for k, v in params.items():
        if isinstance(v, str):
            result[k] = _replace_vars(v, context)
        elif isinstance(v, dict):
            result[k] = _replace_vars_in_params(v, context)
        else:
            result[k] = v
    return result


def _adb_screenshot(serial: str) -> bytes | None:
    """通过 adb 截图，返回 PNG 字节"""
    cmd = ["adb", "-s", serial, "exec-out", "screencap", "-p"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=10, **adb_subprocess_kwargs())
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
        return None
    except Exception:
        return None


async def _take_screenshot(serial: str, run_id: int, step_index: int) -> tuple[str | None, bytes | None]:
    """截图并上传到 MinIO，返回 (预签名 URL, 截图字节)"""
    try:
        data = await asyncio.get_event_loop().run_in_executor(None, _adb_screenshot, serial)
        if not data:
            return None, None
        obj_name = f"screenshots/runs/{run_id}/step_{step_index}.png"
        await asyncio.get_event_loop().run_in_executor(None, upload_bytes, obj_name, data, "image/png")
        return presigned_url(obj_name), data
    except Exception as e:
        logger.warning("Screenshot failed for run %s step %s: %s", run_id, step_index, e)
        return None, None


async def _capture_android_text_artifact(
    serial: str,
    run_id: int,
    artifact_name: str,
    command: tuple[str, ...],
    *,
    max_bytes: int = 2_000_000,
) -> str | None:
    """Capture bounded device text output and associate it with the run."""

    ok, output = await asyncio.to_thread(_adb_cmd, serial, *command, timeout=30)
    if not ok or not output:
        return None
    data = output.encode("utf-8", errors="replace")[:max_bytes]
    object_name = f"android-artifacts/runs/{run_id}/{artifact_name}.txt"
    try:
        await asyncio.to_thread(upload_bytes, object_name, data, "text/plain; charset=utf-8")
        return presigned_url(object_name)
    except Exception as exc:
        logger.warning("Android artifact upload failed for run %s: %s", run_id, exc)
        return None


def _start_screen_recording(serial: str, remote_path: str, max_seconds: int):
    """Start bounded device-side screen recording; unsupported devices return None."""
    try:
        return subprocess.Popen(
            [
                "adb",
                "-s",
                serial,
                "shell",
                "screenrecord",
                "--time-limit",
                str(max(1, min(max_seconds, 1800))),
                "--bit-rate",
                "4000000",
                remote_path,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            **adb_subprocess_kwargs(),
        )
    except Exception as exc:
        logger.warning("Android screen recording unavailable for %s: %s", serial, exc)
        return None


async def _finish_screen_recording(serial: str, process, remote_path: str, run_id: int) -> str | None:
    """Stop, pull and upload a device recording, always cleaning the remote file."""
    try:
        process.terminate()
        await asyncio.to_thread(process.wait, 10)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass
    temp_file = tempfile.NamedTemporaryFile(prefix="atp-android-recording-", suffix=".mp4", delete=False)
    temp_file.close()
    local_path = Path(temp_file.name)
    try:
        pulled = await asyncio.to_thread(
            subprocess.run,
            ["adb", "-s", serial, "pull", remote_path, str(local_path)],
            capture_output=True,
            text=True,
            timeout=30,
            **adb_subprocess_kwargs(),
        )
        if pulled.returncode != 0 or not local_path.exists() or local_path.stat().st_size > 200_000_000:
            return None
        object_name = f"android-artifacts/runs/{run_id}/screen-recording.mp4"
        await asyncio.to_thread(upload_file, object_name, local_path, "video/mp4")
        return presigned_url(object_name)
    except Exception as exc:
        logger.warning("Android screen recording upload failed for run %s: %s", run_id, exc)
        return None
    finally:
        try:
            await asyncio.to_thread(
                subprocess.run,
                ["adb", "-s", serial, "shell", "rm", remote_path],
                timeout=10,
                **adb_subprocess_kwargs(),
            )
        except Exception:
            pass
        try:
            local_path.unlink(missing_ok=True)
        except OSError:
            pass


def _adb_cmd(serial: str, *args: str, timeout: int = 15) -> tuple[bool, str]:
    """执行 adb shell 命令，返回 (success, output)"""
    cmd = ["adb", "-s", serial, *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, **adb_subprocess_kwargs())
        stdout = (
            (proc.stdout or b"").decode("utf-8", errors="replace")
            if isinstance(proc.stdout, bytes)
            else (proc.stdout or "")
        )
        stderr = (
            (proc.stderr or b"").decode("utf-8", errors="replace")
            if isinstance(proc.stderr, bytes)
            else (proc.stderr or "")
        )
        output = stdout + stderr
        return proc.returncode == 0, output.strip()
    except subprocess.TimeoutExpired:
        return False, "命令超时"
    except Exception as e:
        return False, str(e)


def _clear_input_text(serial: str, max_delete: int = 50) -> None:
    """将光标移到末尾并发送多次 DEL，避免拼接无效 keycode。"""
    _adb_cmd(serial, "shell", "input", "keyevent", "KEYCODE_MOVE_END")
    for _ in range(max_delete):
        ok, _ = _adb_cmd(serial, "shell", "input", "keyevent", "67")
        if not ok:
            break


_SCREEN_SIZE_RE = re.compile(r"(?:Physical|Override)\s+size:\s*(\d+)x(\d+)", re.IGNORECASE)


def _device_screen_size(serial: str) -> tuple[int, int] | None:
    """读取设备当前生效的显示尺寸；旧设备或权限不足时返回 None。"""
    ok, output = _adb_cmd(serial, "shell", "wm", "size", timeout=10)
    if not ok:
        return None
    matches = _SCREEN_SIZE_RE.findall(output)
    if not matches:
        return None
    width, height = (int(value) for value in matches[-1])
    return (width, height) if width > 0 and height > 0 else None


def _scale_swipe_coordinates(
    serial: str,
    coordinates: tuple[float, float, float, float],
    params: dict,
) -> tuple[int, int, int, int]:
    """将录制坐标缩放到当前设备；没有录制尺寸时保持历史行为。"""
    recorded_width = params.get("screenWidth", params.get("screen_width"))
    recorded_height = params.get("screenHeight", params.get("screen_height"))
    try:
        recorded_width = float(recorded_width)
        recorded_height = float(recorded_height)
    except (TypeError, ValueError):
        return tuple(int(round(value)) for value in coordinates)
    if recorded_width <= 0 or recorded_height <= 0:
        return tuple(int(round(value)) for value in coordinates)

    current_size = _device_screen_size(serial)
    if not current_size:
        return tuple(int(round(value)) for value in coordinates)
    current_width, current_height = current_size
    scaled = (
        round(coordinates[0] * current_width / recorded_width),
        round(coordinates[1] * current_height / recorded_height),
        round(coordinates[2] * current_width / recorded_width),
        round(coordinates[3] * current_height / recorded_height),
    )
    return (
        max(0, min(current_width - 1, scaled[0])),
        max(0, min(current_height - 1, scaled[1])),
        max(0, min(current_width - 1, scaled[2])),
        max(0, min(current_height - 1, scaled[3])),
    )


def _direction_coordinates(serial: str, direction: str) -> tuple[int, int, int, int] | None:
    """根据当前尺寸生成方向滑动坐标，取不到尺寸时兼容旧的 1080x1920 默认值。"""
    size = _device_screen_size(serial)
    if not size:
        return {
            "up": (540, 1600, 540, 400),
            "down": (540, 400, 540, 1600),
            "left": (900, 960, 100, 960),
            "right": (100, 960, 900, 960),
        }.get(direction)
    width, height = size
    if direction == "up":
        return (width // 2, int(height * 5 / 6), width // 2, int(height * 5 / 24))
    if direction == "down":
        return (width // 2, int(height * 5 / 24), width // 2, int(height * 5 / 6))
    if direction == "left":
        return (int(width * 5 / 6), height // 2, int(width * 5 / 54), height // 2)
    if direction == "right":
        return (int(width * 5 / 54), height // 2, int(width * 5 / 6), height // 2)
    return None


_UI_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def _find_ui_bounds(dump: str, attribute: str, value: str) -> tuple[int, int, int, int] | None:
    """从 UIAutomator XML 中按属性查找控件 bounds。"""
    hierarchy_start = dump.find("<hierarchy")
    hierarchy_end = dump.find("</hierarchy>", hierarchy_start)
    if hierarchy_start >= 0 and hierarchy_end >= 0:
        try:
            root = ET.fromstring(dump[hierarchy_start : hierarchy_end + len("</hierarchy>")])
            for node in root.iter("node"):
                if node.attrib.get(attribute) != value:
                    continue
                match = _UI_BOUNDS_RE.fullmatch(node.attrib.get("bounds", ""))
                if match:
                    return tuple(int(item) for item in match.groups())
        except ET.ParseError:
            pass

    escaped = re.escape(value)
    patterns = (
        rf'{attribute}="{escaped}"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
        rf'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"[^>]*{attribute}="{escaped}"',
    )
    for pattern in patterns:
        match = re.search(pattern, dump)
        if match:
            return tuple(int(item) for item in match.groups())
    return None


def _uiautomator_dump(serial: str, timeout: int = 10) -> tuple[bool, str]:
    """获取 UI 层级；部分设备不会把 /dev/tty 内容回传给 adb，需要走文件兜底。"""
    ok, output = _adb_cmd(serial, "shell", "uiautomator", "dump", "/dev/tty", timeout=timeout)
    if ok and "<hierarchy" in output and "</hierarchy>" in output:
        return True, output

    hierarchy_path = "/sdcard/atp-ui-hierarchy.xml"
    dump_ok, dump_output = _adb_cmd(
        serial,
        "shell",
        "uiautomator",
        "dump",
        hierarchy_path,
        timeout=timeout,
    )
    if not dump_ok:
        return False, dump_output
    return _adb_cmd(serial, "shell", "cat", hierarchy_path, timeout=timeout)


def _locator_selectors(params: dict, *, text_key: str = "text") -> tuple[tuple[str, str], ...]:
    """按执行动作返回 UIAutomator 属性定位候选，保持 resource-id 优先。"""
    raw_selectors = (
        ("resource-id", params.get("resourceId") or params.get("resource_id")),
        ("text", params.get(text_key)),
        ("content-desc", params.get("contentDesc") or params.get("content_desc")),
    )
    return tuple(
        (attribute, value.strip() if isinstance(value, str) else str(value).strip())
        for attribute, value in raw_selectors
        if value is not None and str(value).strip()
    )


def _find_ui_center(serial: str, selectors: tuple[tuple[str, str], ...]) -> tuple[int, int] | None:
    """根据 UIAutomator 属性返回控件中心点；dump 失败或未命中时返回 None。"""
    if not selectors:
        return None
    ok, dump = _uiautomator_dump(serial, timeout=10)
    if not ok:
        return None
    for attribute, value in selectors:
        bounds = _find_ui_bounds(dump, attribute, value)
        if bounds:
            x1, y1, x2, y2 = bounds
            return (x1 + x2) // 2, (y1 + y2) // 2
    return None


def _safe_coord(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val):
        return None
    return int(round(val))


def _tap_point(serial: str, x: Any, y: Any) -> dict[str, Any]:
    ix, iy = _safe_coord(x), _safe_coord(y)
    if ix is None or iy is None:
        return {"success": False, "error": "点击坐标 (x, y) 必须为有效有限数值"}
    ok, out = _adb_cmd(serial, "shell", "input", "tap", str(ix), str(iy))
    return {"success": ok, "error": out if not ok else None}


def _long_press_point(serial: str, x: Any, y: Any, duration: int) -> dict[str, Any]:
    ix, iy = _safe_coord(x), _safe_coord(y)
    if ix is None or iy is None:
        return {"success": False, "error": "长按坐标 (x, y) 必须为有效有限数值"}
    ok, out = _adb_cmd(
        serial,
        "shell",
        "input",
        "swipe",
        str(ix),
        str(iy),
        str(ix),
        str(iy),
        str(int(duration)),
    )
    return {"success": ok, "error": out if not ok else None}


def _find_and_click(serial: str, params: dict) -> dict[str, Any]:
    """优先按录制到的控件属性点击，找不到时回退到录制坐标。"""
    text = params.get("text")
    resource_id = params.get("resourceId") or params.get("resource_id")
    content_desc = params.get("contentDesc") or params.get("content_desc")
    x = params.get("x")
    y = params.get("y")

    selectors = _locator_selectors(params)
    if selectors:
        center = _find_ui_center(serial, selectors)
        if center:
            return _tap_point(serial, *center)

        # 录制步骤同时保存原始坐标，控件属性变化或 UIAutomator 不可用时仍可执行。
        if x is not None and y is not None:
            return _tap_point(serial, x, y)

        if resource_id:
            return {"success": False, "error": f"未找到元素: {resource_id}"}
        if text:
            return {"success": False, "error": f"未找到文本元素: {text}"}
        return {"success": False, "error": f"未找到元素: {content_desc}"}

    if x is not None and y is not None:
        return _tap_point(serial, x, y)

    return {"success": False, "error": "缺少定位参数（text/resourceId/x,y）"}


_SAFE_PACKAGE_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")
_SAFE_ACTIVITY_RE = re.compile(r"^[a-zA-Z0-9_.$/]+$")
_SAFE_PERMISSION_RE = re.compile(r"^[a-zA-Z0-9_.]+$")
_SAFE_KEY_RE = re.compile(r"^[A-Z0-9_]+$")


def _bounded_int(raw: Any, default: int, *, minimum: int, maximum: int) -> int:
    try:
        if isinstance(raw, bool):
            raise ValueError("bool is not valid int")
        val = float(raw)
        if not math.isfinite(val):
            return default
        ival = int(val)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, ival))


def _execute_step_sync(serial: str, action: str, params: dict) -> dict[str, Any]:
    """同步执行单个步骤"""

    if action == "click":
        return _find_and_click(serial, params)

    elif action == "long_click":
        x = params.get("x")
        y = params.get("y")
        duration = _bounded_int(params.get("duration", 1000), 1000, minimum=100, maximum=10000)
        selectors = _locator_selectors(params)
        center = _find_ui_center(serial, selectors)
        if center:
            return _long_press_point(serial, *center, duration)
        if x is not None and y is not None:
            ix, iy = _safe_coord(x), _safe_coord(y)
            if ix is None or iy is None:
                return {"success": False, "error": "长按坐标 (x, y) 必须为有效有限数值"}
            return _long_press_point(
                serial,
                max(0, min(10000, ix)),
                max(0, min(10000, iy)),
                duration,
            )
        if selectors:
            return {"success": False, "error": "未找到长按目标元素"}
        return {"success": False, "error": "长按需要定位属性或坐标（x, y）"}

    elif action == "swipe":
        direction = params.get("direction")
        if direction:
            coords = _direction_coordinates(serial, str(direction).lower())
            if coords:
                duration = str(_bounded_int(params.get("duration", 300), 300, minimum=50, maximum=10000))
                ok, out = _adb_cmd(serial, "shell", "input", "swipe", *(str(value) for value in coords), duration)
                return {"success": ok, "error": out if not ok else None}
            return {"success": False, "error": f"未知滑动方向: {direction}"}
        # 自定义坐标滑动
        x1 = params.get("x1", params.get("startX"))
        y1 = params.get("y1", params.get("startY"))
        x2 = params.get("x2", params.get("endX"))
        y2 = params.get("y2", params.get("endY"))
        if all(v is not None for v in [x1, y1, x2, y2]):
            if any(isinstance(v, bool) for v in (x1, y1, x2, y2)):
                return {"success": False, "error": "滑动坐标参数必须为有限数值"}
            try:
                fx1, fy1, fx2, fy2 = float(x1), float(y1), float(x2), float(y2)
            except (TypeError, ValueError):
                return {"success": False, "error": "滑动坐标参数必须为数值"}
            if not all(math.isfinite(f) for f in (fx1, fy1, fx2, fy2)):
                return {"success": False, "error": "滑动坐标参数不能为 NaN 或 Inf"}
            duration = str(_bounded_int(params.get("duration", 300), 300, minimum=50, maximum=10000))
            coords = _scale_swipe_coordinates(serial, (fx1, fy1, fx2, fy2), params)
            ok, out = _adb_cmd(serial, "shell", "input", "swipe", *(str(value) for value in coords), duration)
            return {"success": ok, "error": out if not ok else None}
        return {"success": False, "error": "滑动需要 direction 或坐标参数"}

    elif action == "input":
        raw_text = params.get("text", params.get("value", ""))
        if raw_text is None:
            raw_text = ""
        if not isinstance(raw_text, str):
            raw_text = str(raw_text)
        clear = bool(params.get("clear", False))
        # text 是输入内容，targetText 才是输入框的文本定位，避免把输入值当成控件。
        target_params = {
            "text": params.get("targetText") or params.get("target_text"),
            "resourceId": params.get("resourceId") or params.get("resource_id"),
            "contentDesc": params.get("contentDesc") or params.get("content_desc"),
        }
        target_selectors = _locator_selectors(target_params)
        if target_selectors:
            target_result = _find_and_click(serial, target_params)
            if not target_result["success"]:
                return target_result
            import time as _time

            _time.sleep(0.3)
        if clear:
            _clear_input_text(serial)
        escaped = sanitize_adb_input_text(raw_text)
        ok, out = _adb_cmd(serial, "shell", "input", "text", escaped, timeout=10)
        return {"success": ok, "error": out if not ok else None}

    elif action == "press_key":
        key = str(params.get("key", "") or "").strip().upper()
        key_map = {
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
        keycode = key_map.get(key, key)
        if not keycode or not _SAFE_KEY_RE.match(keycode):
            return {"success": False, "error": f"按键参数非法: {key or '-'}"}
        ok, out = _adb_cmd(serial, "shell", "input", "keyevent", keycode)
        return {"success": ok, "error": out if not ok else None}

    elif action == "start_app":
        package = str(params.get("package", "") or "").strip()
        activity = str(params.get("activity", "") or "").strip()
        if not package or not _SAFE_PACKAGE_RE.match(package):
            return {"success": False, "error": f"启动应用包名非法: {package or '-'}"}
        if activity:
            if not _SAFE_ACTIVITY_RE.match(activity):
                return {"success": False, "error": f"启动 Activity 名称非法: {activity}"}
            ok, out = _adb_cmd(serial, "shell", "am", "start", "-n", shlex.quote(f"{package}/{activity}"))
        else:
            ok, out = _adb_cmd(serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")
        return {"success": ok, "error": out if not ok else None}

    elif action == "stop_app":
        package = str(params.get("package", "") or "").strip()
        if not package or not _SAFE_PACKAGE_RE.match(package):
            return {"success": False, "error": f"停止应用包名非法: {package or '-'}"}
        ok, out = _adb_cmd(serial, "shell", "am", "force-stop", package)
        return {"success": ok, "error": out if not ok else None}

    elif action == "rotate":
        orientation = str(params.get("orientation", "portrait")).lower()
        rotation = {"portrait": "0", "landscape": "1", "reverse_portrait": "2", "reverse_landscape": "3"}.get(
            orientation
        )
        if rotation is None:
            return {"success": False, "error": f"未知屏幕方向: {orientation}"}
        ok, out = _adb_cmd(serial, "shell", "settings", "put", "system", "accelerometer_rotation", "0")
        if ok:
            ok, out = _adb_cmd(serial, "shell", "settings", "put", "system", "user_rotation", rotation)
        return {"success": ok, "error": out if not ok else None}

    elif action in {"grant_permission", "revoke_permission"}:
        package = str(params.get("package", "")).strip()
        permission = str(params.get("permission", "")).strip()
        if not package or not permission:
            return {"success": False, "error": "权限步骤需要 package 和 permission"}
        if not _SAFE_PACKAGE_RE.match(package) or not _SAFE_PERMISSION_RE.match(permission):
            return {"success": False, "error": "权限步骤 package 或 permission 格式非法"}
        command = "grant" if action == "grant_permission" else "revoke"
        ok, out = _adb_cmd(serial, "shell", "pm", command, package, permission)
        return {"success": ok, "error": out if not ok else None}

    elif action == "network_profile":
        profile = str(params.get("profile", "normal")).lower()
        commands = {
            "normal": [("svc", "wifi", "enable"), ("svc", "data", "enable")],
            "wifi_off": [("svc", "wifi", "disable")],
            "data_off": [("svc", "data", "disable")],
            "offline": [("svc", "wifi", "disable"), ("svc", "data", "disable")],
        }.get(profile)
        if commands is None:
            return {"success": False, "error": f"未知网络配置: {profile}"}
        for command in commands:
            ok, out = _adb_cmd(serial, "shell", *command)
            if not ok:
                return {"success": False, "error": out}
        return {"success": True}

    elif action == "background":
        ok, out = _adb_cmd(serial, "shell", "input", "keyevent", "3")
        return {"success": ok, "error": out if not ok else None}

    elif action == "foreground":
        package = str(params.get("package", "")).strip()
        if not package or not _SAFE_PACKAGE_RE.match(package):
            return {"success": False, "error": f"前台步骤包名非法或缺失: {package or '-'}"}
        ok, out = _adb_cmd(serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")
        return {"success": ok, "error": out if not ok else None}

    elif action == "assert_text":
        text = params.get("text", "")
        if not isinstance(text, str) or not text.strip():
            return {"success": False, "error": "文本断言缺少预期文本"}
        ok, dump = _uiautomator_dump(serial, timeout=10)
        if ok and text in dump:
            return {"success": True}
        return {"success": False, "error": f"页面中未找到文本: {text}"}

    elif action == "assert_element":
        resource_id = params.get("resourceId") or params.get("resource_id", "")
        if not isinstance(resource_id, str) or not resource_id.strip():
            return {"success": False, "error": "元素断言缺少 resourceId"}
        ok, dump = _uiautomator_dump(serial, timeout=10)
        if ok and resource_id in dump:
            return {"success": True}
        return {"success": False, "error": f"未找到元素: {resource_id}"}

    elif action == "assert_visual_element":
        raw_expected = params.get("expected_text") if params.get("expected_text") is not None else params.get("text")
        expected_text = str(raw_expected) if raw_expected not in (None, "") else ""
        if expected_text:
            ok, dump = _uiautomator_dump(serial, timeout=10)
            if not ok or expected_text not in dump:
                return {"success": False, "error": f"视觉断言页面中未找到预期文本: {expected_text}"}

        image_template = params.get("image_template") or params.get("template_image")
        if image_template:
            screenshot_bytes = _adb_screenshot(serial)
            if not screenshot_bytes:
                return {"success": False, "error": "获取设备截图失败"}
            from app.services.visual_assertion import evaluate_visual_assertion

            raw_threshold = params.get("threshold", 0.85)
            if isinstance(raw_threshold, bool):
                return {"success": False, "error": "相似度阈值 threshold 必须为 0~1 之间的数字"}
            try:
                threshold = float(raw_threshold)
            except (TypeError, ValueError):
                return {"success": False, "error": "相似度阈值 threshold 必须为 0~1 之间的数字"}
            if not math.isfinite(threshold) or threshold < 0.0 or threshold > 1.0:
                return {"success": False, "error": "相似度阈值 threshold 必须在 0.0~1.0 之间"}
            passed, similarity, err = evaluate_visual_assertion(screenshot_bytes, image_template, threshold=threshold)
            if not passed:
                return {"success": False, "error": err, "data": {"similarity": similarity, "threshold": threshold}}
            return {"success": True, "data": {"similarity": similarity, "threshold": threshold}}

        if expected_text:
            return {"success": True}
        return {"success": False, "error": "视觉断言缺少预期文本或图像模板"}

    elif action == "wait":
        ms = _bounded_int(params.get("ms", 1000), 1000, minimum=0, maximum=60000)
        import time as _time

        if ms > 0:
            _time.sleep(ms / 1000)
        return {"success": True}

    elif action == "screenshot":
        return {"success": True, "data": {"manual_screenshot": True}}

    elif action == "extract_by_ocr":
        from app.services.ocr_service import (
            apply_ocr_extract_rule,
            crop_screenshot_region,
            parse_normalized_region,
            recognize_image_text,
        )

        region = parse_normalized_region(params.get("region"))
        if region is None:
            return {"success": False, "error": "OCR 提取缺少合法区域 region ([x1, y1, x2, y2])"}
        screenshot_bytes = _adb_screenshot(serial)
        if not screenshot_bytes:
            return {"success": False, "error": "获取设备截图失败"}
        try:
            cropped_png = crop_screenshot_region(screenshot_bytes, region)
        except ValueError as exc:
            return {"success": False, "error": str(exc)}
        raw_text, ocr_err = recognize_image_text(cropped_png)
        if ocr_err:
            return {"success": False, "error": ocr_err}
        try:
            extracted = apply_ocr_extract_rule(
                raw_text or "",
                params.get("extract_rule"),
                pattern=params.get("pattern"),
            )
        except ValueError as exc:
            return {"success": False, "error": str(exc)}
        save_as = str(params.get("save_as") or params.get("var_name") or "").strip()
        data_payload: dict[str, Any] = {
            "raw_text": raw_text or "",
            "extracted_text": extracted,
            "region": list(region),
            **({"save_as": save_as} if save_as else {}),
        }
        if not extracted and not bool(params.get("allow_empty", False)):
            return {
                "success": False,
                "error": "E2006_OCR_NO_RESULT: OCR 未识别到匹配文本",
                "data": data_payload,
            }
        return {"success": True, "data": data_payload}

    else:
        return {"success": False, "error": f"未知操作类型: {action}"}


async def _mark_run_error(db: AsyncSession, run: TestRun, message: str) -> None:
    run.status = RunStatus.error
    run.error_message = message
    await db.commit()
    await _safe_publish(run.id, {"type": "completed", "run_id": run.id, "status": "error"})


async def _resolve_lowcode_apk(
    db: AsyncSession,
    case: TestCase,
    cfg: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Resolve the selected APK from the project-scoped asset record."""
    apk_id = cfg.get("apk_id")
    module_id = getattr(case, "module_id", None)
    module = await db.get(Module, module_id) if module_id is not None else None
    if module_id is not None and module is None:
        raise LookupError("用例所属模块不存在")
    if apk_id is None:
        object_name = cfg.get("apk_object_name")
        if object_name and module is not None:
            expected_prefix = f"apks/projects/{module.project_id}/"
            if not str(object_name).startswith(expected_prefix):
                raise PermissionError("APK 资产不属于用例所在项目")
        return object_name, None
    try:
        normalized_apk_id = int(apk_id)
    except (TypeError, ValueError) as exc:
        raise LookupError("绑定的 APK ID 无效") from exc

    apk = await db.get(Apk, normalized_apk_id)
    if apk is None:
        raise LookupError("绑定的 APK 资产不存在")
    if module is not None:
        if apk.project_id != module.project_id:
            raise PermissionError("APK 资产不属于用例所在项目")
    return apk.object_name, apk.package_name


async def run_android_lowcode(
    db: AsyncSession,
    run: TestRun,
    case: TestCase,
    extra_vars: dict,
    *,
    sink: ExecutionSink | None = None,
) -> None:
    """Acquire a device lease, then execute one Android low-code case."""
    active_sink: ExecutionSink = sink if sink is not None else DirectServerSink(run_id=run.id)
    try:
        await _run_android_lowcode_with_lease(db, run, case, extra_vars, sink=active_sink)
    finally:
        try:
            await asyncio.to_thread(clear_cancel_request, run.id)
        except Exception:
            logger.warning("Failed to clear cancel request for Android run %s", run.id, exc_info=True)


async def _run_android_lowcode_with_lease(
    db: AsyncSession,
    run: TestRun,
    case: TestCase,
    extra_vars: dict,
    *,
    sink: ExecutionSink | None = None,
) -> None:
    cfg = case.config or {}
    steps = cfg.get("steps", [])
    from app.core.config import settings
    from app.services.android_worker_registry import verify_worker_execution_target
    from app.services.device_resolution import extract_target_device_spec

    device_id, device_serial = extract_target_device_spec(cfg, extra_vars)
    is_matrix_parent = bool(
        cfg.get("device_matrix")
        and not cfg.get("_device_matrix_variant")
        and not (extra_vars or {}).get("_device_matrix_variant")
        and not (extra_vars or {}).get("device_id")
        and not (extra_vars or {}).get("device_serial")
    )
    # Keep validation errors in the core so they do not require a database lookup.
    if not steps or (device_id is None and not device_serial) or is_matrix_parent:
        await _run_android_lowcode_steps(db, run, case, extra_vars, sink=sink)
        return

    expected_worker = (extra_vars or {}).get("_expected_worker_id")
    expected_gen = (extra_vars or {}).get("_expected_generation")
    if expected_worker is not None or expected_gen is not None:
        ok_target, reject_reason = verify_worker_execution_target(
            expected_worker_id=str(expected_worker) if expected_worker else None,
            expected_generation=int(expected_gen) if expected_gen is not None else None,
        )
        if not ok_target:
            await _mark_run_error(db, run, f"{reject_reason}: 执行节点身份或实例代次不匹配，拒绝执行旧任务")
            return

    require_claimed = bool(settings.ANDROID_MULTI_NODE_ENABLED and not settings.ATP_LOCAL_MODE)
    try:
        device = await resolve_device_async(
            db,
            device_id=device_id,
            serial=str(device_serial) if device_serial else None,
            require_claimed=require_claimed,
        )
    except DeviceResolutionError as exc:
        await _mark_run_error(db, run, exc.message)
        return
    device_serial = getattr(device, "serial", None) or device_serial
    active_worker = settings.ANDROID_WORKER_ID.strip()
    dev_worker = (getattr(device, "worker_id", None) or "").strip()
    if require_claimed and active_worker and dev_worker != active_worker:
        await _mark_run_error(
            db,
            run,
            f"worker_id_mismatch: 设备归属节点为 {dev_worker or '未认领'}，当前节点为 {active_worker}",
        )
        return

    lease_token: str | None = None
    try:
        lease_ttl = _lease_ttl(cfg)
        lease = await acquire_device_lease(
            db,
            int(device.id),
            owner_id=getattr(run, "triggered_by", None),
            owner_label=f"case-run:{run.id}",
            ttl_seconds=lease_ttl,
        )
        lease_token = lease.lease_token
        existing_summary = getattr(run, "result_summary", None)
        if isinstance(existing_summary, dict) or existing_summary is None:
            run.result_summary = {
                **(existing_summary or {}),
                "device_id": int(device.id),
                "device_serial": str(device_serial),
                **({"worker_id": dev_worker} if dev_worker else {}),
            }
        await db.commit()
        await _safe_publish(
            run.id,
            {
                "type": "step_progress",
                "run_id": run.id,
                "message": "已占用 Android 设备，开始执行低代码步骤",
                "device_serial": str(device_serial),
            },
        )
        precheck_res = await precheck_android_execution(
            db,
            case=case,
            device_id=device.id,
            device_serial=str(device_serial),
            config=cfg,
            steps=steps,
            extra_vars=extra_vars,
            ignore_lease_token=lease_token,
            check_adb_environment=True,
            strict_adb_environment=True,
        )
        if not precheck_res.ok:
            first_fail = next(
                (item for item in precheck_res.items if item.status == PrecheckStatus.FAIL),
                None,
            )
            err_msg = (
                f"执行前预检失败 [{first_fail.code}]: {first_fail.message} (建议: {first_fail.suggestion})"
                if first_fail
                else "执行前预检未通过"
            )
            await _mark_run_error(db, run, err_msg)
            return

        control = AndroidRunControl(
            run.id,
            device_id=int(device.id),
            device_serial=str(device_serial),
            lease_token=lease_token,
            ttl_seconds=lease_ttl,
        )
        await _run_android_lowcode_steps(db, run, case, extra_vars, control=control, sink=sink)
    except (DeviceLeaseConflict, LookupError) as exc:
        await _mark_run_error(db, run, f"设备租约冲突: {exc}")
    finally:
        if lease_token:
            try:
                await release_device_lease(db, int(device.id), lease_token)
                await db.commit()
            except Exception:
                logger.exception("Failed to release Android lease for run %s", run.id)


WAIT_SLICE_MS = 1000


def _cancellable_wait(serial: str, params: dict, control: AndroidRunControl) -> dict[str, Any]:
    """把长等待切成不超过 1 秒的片段，片段之间检查取消。"""
    remaining = int(params.get("ms", 1000))
    while True:
        chunk = min(WAIT_SLICE_MS, max(0, remaining))
        result = _execute_step_sync(serial, "wait", {**params, "ms": chunk})
        remaining -= chunk
        if not result.get("success") or remaining <= 0:
            return result
        control.check_cancel()


def _run_controlled_step(serial: str, action: str, params: dict, control: AndroidRunControl) -> dict[str, Any]:
    """旧 ADB 路径的步骤：写设备前复核取消与租约，等待可被取消。"""
    if action in _NON_WRITE_ACTIONS:
        control.check_cancel()
    else:
        control.assert_write_allowed()
    if action == "wait":
        return _cancellable_wait(serial, params, control)
    return _execute_step_sync(serial, action, params)


async def _run_android_lowcode_steps(
    db: AsyncSession,
    run: TestRun,
    case: TestCase,
    extra_vars: dict,
    *,
    control: AndroidRunControl | None = None,
    sink: ExecutionSink | None = None,
) -> None:
    """Android 低代码模式执行入口"""
    active_sink: ExecutionSink = sink if sink is not None else DirectServerSink(run_id=run.id)
    cfg = case.config or {}
    evidence_redact_fields = cfg.get("dataset_redact_fields") or []
    is_matrix_parent = bool(
        cfg.get("device_matrix")
        and not cfg.get("_device_matrix_variant")
        and not (extra_vars or {}).get("_device_matrix_variant")
        and not (extra_vars or {}).get("device_id")
        and not (extra_vars or {}).get("device_serial")
    )
    if is_matrix_parent:
        await _run_android_device_matrix(db, run, case, extra_vars)
        return
    steps = cfg.get("steps", [])
    if not steps:
        await _mark_run_error(db, run, "低代码用例未配置任何步骤")
        return

    resolved_device_id = getattr(control, "device_id", None) if control is not None else None
    device_serial = (
        (getattr(control, "device_serial", None) if control is not None else None)
        or (extra_vars or {}).get("device_serial")
        or cfg.get("device_serial")
    )
    if not device_serial:
        await _mark_run_error(db, run, "未选择执行设备")
        return

    if control is None:
        control = AndroidRunControl(run.id)
    strict_replay = cfg.get("strict_replay") is True

    # 变量上下文
    context_vars: dict[str, str] = {**extra_vars, "DEVICE_SERIAL": device_serial}
    total_start = time.monotonic()
    all_passed = True
    artifact_urls: dict[str, str] = {}
    recording_process = None
    recording_error: str | None = None
    recording_remote_path = f"/sdcard/atp-{run.id}.mp4"

    try:
        apk_object_name, apk_package = await _resolve_lowcode_apk(db, case, cfg)
    except (LookupError, PermissionError) as exc:
        await _mark_run_error(db, run, str(exc))
        return

    if apk_object_name:
        preflight_config = {**cfg, "install_apk": True}
        try:
            preflight_result = await run_android_preflight(
                serial=str(device_serial),
                package=cfg.get("app_package") or apk_package,
                config=preflight_config,
                apk_object_name=apk_object_name,
            )
        except AndroidPreflightError as exc:
            await _mark_run_error(db, run, f"Android APK 前置操作失败: {exc}")
            return
        await _safe_publish(
            run.id,
            {
                "type": "step_progress",
                "run_id": run.id,
                "message": "APK 已安装，开始执行低代码步骤",
                "actions": preflight_result.get("actions", []),
            },
        )

    strict_engine: StrictReplayEngine | None = None
    strict_package: str | None = None
    if strict_replay:
        strict_package = _strict_replay_package(cfg, steps, apk_package)
        if not strict_package:
            await _mark_run_error(
                db, run, "严格回放需要目标应用包名：请配置 app_package、绑定 APK 或添加 start_app 步骤"
            )
            return
        try:
            strict_engine = await asyncio.to_thread(connect_strict_engine, str(device_serial), strict_package)
        except Exception as exc:
            logger.warning("Strict replay connection failed for run %s: %s", run.id, type(exc).__name__)
            await _mark_run_error(db, run, f"严格回放无法连接设备 UIAutomator 服务（{type(exc).__name__}）")
            return

    if cfg.get("record_video"):
        recording_process = _start_screen_recording(
            device_serial,
            recording_remote_path,
            int(cfg.get("record_video_max_seconds", 600)),
        )
        if recording_process is None:
            recording_error = "设备不支持或无法启动录屏"

    cancelled_at_step: int | None = None
    lease_lost_message: str | None = None
    executed_steps = 0
    has_ignored_failure = False
    retried_step_count = 0
    non_skipped_step_count = 0
    abort_skip_reason: str | None = None
    next_unexecuted_idx = len(steps)
    start_step_index = _parse_start_step_index(cfg, extra_vars)
    step_collector = StepResultBatchCollector(db)
    gif_frames: list[tuple[bytes, str | None]] = []
    try:
        for idx, step_def in enumerate(steps):
            # 每步开始前：先看取消，再续期租约；续期失败即视为失去设备控制权。
            try:
                await asyncio.to_thread(control.check_cancel)
                await control.refresh(db)
            except AndroidRunCancelled:
                cancelled_at_step = idx
                abort_skip_reason = SKIP_REASON_USER_CANCELLED
                next_unexecuted_idx = idx
                break
            except AndroidLeaseLost as exc:
                lease_lost_message = str(exc)
                all_passed = False
                abort_skip_reason = SKIP_REASON_LEASE_LOST
                next_unexecuted_idx = idx
                break

            step_start = time.monotonic()
            from app.services.ios_step_autofill import resolve_step_for_platform

            should_run_android, resolved_step_def = resolve_step_for_platform(step_def, "android")
            action = resolved_step_def.get("action", "")
            step_name = resolved_step_def.get("name", f"{action}_{idx}")
            if idx < start_step_index:
                skip_step = build_synthetic_skipped_step(
                    run_id=run.id,
                    step_index=idx,
                    step_name=step_name,
                    reason=f"从第 {start_step_index + 1} 步续跑，跳过前置步骤",
                )
                await step_collector.add(skip_step)
                continue
            if _is_step_disabled(step_def) or _is_step_disabled(resolved_step_def):
                skip_step = build_synthetic_skipped_step(
                    run_id=run.id,
                    step_index=idx,
                    step_name=step_name,
                    reason="步骤已禁用",
                )
                await step_collector.add(skip_step)
                continue
            if not should_run_android:
                skip_step = build_synthetic_skipped_step(
                    run_id=run.id,
                    step_index=idx,
                    step_name=step_name,
                    reason="按平台配置跳过（execute_on 不包含 android）",
                )
                await step_collector.add(skip_step)
                continue
            raw_params = resolved_step_def.get("params", {})
            params = _replace_vars_in_params(raw_params, context_vars)
            error_strategy = normalize_error_strategy(resolved_step_def)
            retry_count = parse_ui_retry_count(resolved_step_def)

            status = RunStatus.passed
            error_message = None
            response_data: dict | None = None
            should_abort = False

            case_project_id: int | None = getattr(case, "project_id", None)
            if (
                case_project_id is None
                and getattr(case, "module_id", None) is not None
                and callable(getattr(db, "get", None))
            ):
                mod_obj = await db.get(Module, case.module_id)
                case_project_id = getattr(mod_obj, "project_id", None) if mod_obj is not None else None

            async def _load_template_bytes() -> bytes:
                obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
                if obj_name and not obj_name.startswith("data:image/"):
                    safe_obj = validate_visual_template_object_name(obj_name, case_project_id)
                    return await asyncio.to_thread(read_bytes, safe_obj)
                raw_tpl = params.get("template_base64") or params.get("image_base64") or params.get("template") or ""
                if not raw_tpl:
                    raise ValueError("缺少视觉模板（image_object_name 或 template_base64）")
                return parse_image_template_bytes(str(raw_tpl))

            is_image_step = action in {"click_image", "assert_image"}
            image_budget = float(step_def.get("timeout") or params.get("timeout") or 10.0)
            image_deadline = (time.monotonic() + image_budget) if is_image_step else None

            async def _attempt_once() -> dict[str, Any]:
                if is_image_step:
                    try:
                        tpl_bytes = await _load_template_bytes()
                    except Exception as exc:
                        return {"success": False, "error": f"加载图像模板失败: {exc}"}

                    async def _cap() -> bytes | None:
                        return await asyncio.to_thread(_adb_screenshot, device_serial)

                    remaining_timeout = (
                        max(0.2, image_deadline - time.monotonic()) if image_deadline is not None else image_budget
                    )
                    img_opts = params.get("image_options") if isinstance(params.get("image_options"), dict) else None
                    if action == "click_image":
                        diag = await locate_image_two_frame_stable(
                            _cap,
                            tpl_bytes,
                            image_options=img_opts,
                            platform="android",
                            timeout_seconds=remaining_timeout,
                            check_cancel=control.check_cancel,
                        )
                        if diag.get("status") != "matched" or not diag.get("point"):
                            return {
                                "success": False,
                                "error": f"{diag.get('error_code') or 'E2005_IMAGE_NOT_MATCHED'}: {diag.get('reason') or '图像点击定位失败'}",
                                "data": {"image_match": diag},
                            }
                        pt = diag["point"]
                        control.assert_write_allowed()
                        diag["tap_submitted"] = True
                        ok_tap, tap_out = await asyncio.to_thread(
                            _adb_cmd, device_serial, "shell", "input", "tap", str(pt[0]), str(pt[1]), timeout=10
                        )
                        if not ok_tap:
                            return {
                                "success": False,
                                "tap_submitted": True,
                                "error": f"图像点击提交失败: {tap_out}",
                                "data": {"image_match": diag},
                            }
                        return {"success": True, "data": {"image_match": diag, "clicked_point": pt}}
                    else:
                        match_mode = (
                            "not_exists" if str(params.get("match_mode") or "exists") == "not_exists" else "exists"
                        )
                        passed_img, diag = await assert_image_strict(
                            _cap,
                            tpl_bytes,
                            match_mode=match_mode,
                            image_options=img_opts,
                            platform="android",
                            timeout_seconds=remaining_timeout,
                            check_cancel=control.check_cancel,
                        )
                        if not passed_img:
                            return {
                                "success": False,
                                "error": f"{diag.get('error_code') or 'E2004_ASSERT_IMAGE_FAILED'}: {diag.get('reason') or '图像断言失败'}",
                                "data": {"image_match": diag},
                            }
                        return {"success": True, "data": {"image_match": diag}}

                if strict_engine is not None and action in STRICT_ACTIONS:
                    return await asyncio.to_thread(
                        strict_engine.execute,
                        action,
                        params,
                        assert_write_allowed=control.assert_write_allowed,
                        check_cancel=control.check_cancel,
                    )
                if (
                    strict_engine is not None
                    and action not in STRICT_PASSTHROUGH_ACTIONS
                    and action != "extract_by_ocr"
                ):
                    return {"success": False, "error": f"严格回放不支持步骤类型: {action}"}
                if action == "wait_until":
                    return {"success": False, "error": "wait_until 仅在严格回放模式下可用"}
                return await asyncio.to_thread(_run_controlled_step, device_serial, action, params, control)

            try:
                result, retry_meta = await execute_ui_step_with_retry(
                    _attempt_once,
                    retry_count=retry_count,
                    check_cancel=control.check_cancel,
                    deadline=image_deadline,
                )
                raw_data = result.get("data")
                response_data = (
                    dict(raw_data)
                    if isinstance(raw_data, dict)
                    else ({"value": raw_data} if raw_data is not None else {})
                )
                if retry_meta.get("retried") or retry_count > 0:
                    response_data["retry"] = retry_meta
                if result.get("success"):
                    if retry_meta.get("retried"):
                        retried_step_count += 1
                    non_skipped_step_count += 1
                    if (
                        isinstance(raw_data, dict)
                        and raw_data.get("save_as")
                        and raw_data.get("extracted_text") is not None
                    ):
                        context_vars[str(raw_data["save_as"]).strip()] = str(raw_data["extracted_text"])
                else:
                    raw_error = str(result.get("error") or "步骤执行失败")
                    status, should_abort, affects_pass, outcome_meta = evaluate_step_failure_outcome(
                        strategy=error_strategy,
                        error_message=raw_error,
                        action=action,
                        platform="android",
                    )
                    response_data["outcome"] = outcome_meta
                    if outcome_meta.get("ignored_failure"):
                        has_ignored_failure = True
                        error_message = outcome_meta["skip_reason"]
                    else:
                        error_message = raw_error
                        non_skipped_step_count += 1
                    if affects_pass:
                        all_passed = False
                if not response_data:
                    response_data = None
            except AndroidRunCancelled:
                status = RunStatus.cancelled
                error_message = "用户取消执行，本步骤未完成"
                cancelled_at_step = idx
                should_abort = True
                abort_skip_reason = SKIP_REASON_USER_CANCELLED
            except AndroidLeaseLost as exc:
                status = RunStatus.error
                error_message = str(exc)
                lease_lost_message = str(exc)
                all_passed = False
                should_abort = True
                abort_skip_reason = SKIP_REASON_LEASE_LOST
            except Exception as e:
                raw_error = str(e)[:2000]
                status, should_abort, affects_pass, outcome_meta = evaluate_step_failure_outcome(
                    strategy=error_strategy,
                    error_message=raw_error,
                    action=action,
                    platform="android",
                    exc=e,
                )
                response_data = {"outcome": outcome_meta}
                if outcome_meta.get("ignored_failure"):
                    has_ignored_failure = True
                    error_message = outcome_meta["skip_reason"]
                else:
                    error_message = raw_error
                    non_skipped_step_count += 1
                if affects_pass:
                    all_passed = False
            executed_steps += 1

            # 每步截图；失租/取消后设备可能已属于其他 run，禁止再截屏上传。
            if lease_lost_message is None and status != RunStatus.cancelled:
                screenshot_res = await _take_screenshot(device_serial, run.id, idx)
                if isinstance(screenshot_res, tuple):
                    screenshot_url, screenshot_bytes = screenshot_res
                else:
                    screenshot_url, screenshot_bytes = screenshot_res, None
                if screenshot_bytes:
                    status_tag = f" [{status.value}]"
                    gif_frames.append((screenshot_bytes, f"步骤 {idx + 1}: {step_name}{status_tag}"))
            else:
                screenshot_url, screenshot_bytes = None, None

            duration_ms = int((time.monotonic() - step_start) * 1000)
            persisted_request_data = redact_execution_evidence(
                {"action": action, "params": params}, evidence_redact_fields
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
            active_sink.on_step(
                run.id,
                StepEvent(
                    step_index=idx,
                    name=step_name,
                    status=status.value,
                    duration_ms=duration_ms,
                    request_data=persisted_request_data,
                    response_data=persisted_response_data,
                    screenshot_url=screenshot_url,
                    error_message=error_message,
                ),
            )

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

            # 取消、失租或 abort 失败后停止后续步骤并补齐剩余 SKIP 记录
            if should_abort:
                abort_skip_reason = abort_skip_reason or SKIP_REASON_UPSTREAM_ABORTED
                next_unexecuted_idx = idx + 1
                break

        if abort_skip_reason and next_unexecuted_idx < len(steps):
            for skip_idx in range(next_unexecuted_idx, len(steps)):
                skip_def = steps[skip_idx]
                skip_name = skip_def.get("name", f"{skip_def.get('action', '')}_{skip_idx}")
                synthetic = build_synthetic_skipped_step(
                    run_id=run.id,
                    step_index=skip_idx,
                    step_name=skip_name,
                    reason=abort_skip_reason,
                )
                await step_collector.add(synthetic)
                await _safe_publish(
                    run.id,
                    {
                        "type": "step_result",
                        "run_id": run.id,
                        "step": {
                            "step_index": skip_idx,
                            "name": skip_name,
                            "status": RunStatus.skipped.value,
                            "duration_ms": 0,
                            "request_data": None,
                            "response_data": synthetic.response_data,
                            "error_message": abort_skip_reason,
                            "screenshot_url": None,
                        },
                    },
                )

    except Exception as e:
        logger.exception("android_lowcode run %s error: %s", run.id, e)
        all_passed = False
        run.error_message = str(e)[:500]
    finally:
        await step_collector.flush()

    if cfg.get("collect_device_artifacts", True):
        device_info_url = await _capture_android_text_artifact(
            device_serial,
            run.id,
            "device-info",
            ("shell", "getprop"),
        )
        if device_info_url:
            artifact_urls["device_info"] = device_info_url
        logcat_url = await _capture_android_text_artifact(
            device_serial,
            run.id,
            "logcat",
            ("shell", "logcat", "-d", "-v", "time", "-t", "10000"),
        )
        if logcat_url:
            artifact_urls["logcat"] = logcat_url
    if recording_process is not None:
        recording_url = await _finish_screen_recording(device_serial, recording_process, recording_remote_path, run.id)
        if recording_url:
            artifact_urls["screen_recording"] = recording_url
        else:
            artifact_urls["screen_recording_error"] = "设备未生成可上传的录屏文件"
    elif recording_error:
        artifact_urls["screen_recording_error"] = recording_error

    if not all_passed and device_serial:
        from app.services.scrcpy_ring_recorder import rolling_scrcpy_recorder

        if rolling_scrcpy_recorder.is_active(str(device_serial)):
            snap = await asyncio.to_thread(rolling_scrcpy_recorder.export_snapshot, str(device_serial))
            if snap.status == "captured" and snap.file_path:
                snap_path = Path(snap.file_path)
                try:
                    obj_name = f"android-artifacts/runs/{run.id}/{snap.filename}"
                    await asyncio.to_thread(upload_file, obj_name, snap_path, snap.media_type)
                    artifact_urls["rolling_replay"] = presigned_url(obj_name)
                except Exception as exc:
                    logger.warning("Rolling replay upload failed for run %s: %s", run.id, exc)
                finally:
                    snap_path.unlink(missing_ok=True)

    total_ms = int((time.monotonic() - total_start) * 1000)
    gif_url = None
    if gif_frames:
        try:
            gif_url = await asyncio.get_event_loop().run_in_executor(
                None, generate_and_upload_run_gif, run.id, gif_frames
            )
        except Exception as e:
            logger.warning("GIF recording failed for run %s: %s", run.id, e)
    if cancelled_at_step is not None:
        run.status = RunStatus.cancelled
        run.error_message = f"用户取消执行（共 {len(steps)} 步，停止于第 {cancelled_at_step + 1} 步）"
    elif lease_lost_message:
        run.status = RunStatus.error
        run.error_message = lease_lost_message[:500]
    else:
        run.status = RunStatus.passed if all_passed else RunStatus.failed
    run.duration_ms = total_ms
    run.result_summary = {
        **(getattr(run, "result_summary", None) or {}),
        **({"gif_url": gif_url} if gif_url else {}),
        "android_artifacts": artifact_urls,
        "device_serial": device_serial,
        **({"device_id": resolved_device_id} if resolved_device_id is not None else {}),
        "has_ignored_failure": has_ignored_failure,
        "retried_step_count": retried_step_count,
        **(
            {"warning": "all_steps_skipped"}
            if steps and non_skipped_step_count == 0 and cancelled_at_step is None and not lease_lost_message
            else {}
        ),
        "execution_control": {
            "strict_replay": strict_replay,
            "strict_package": strict_package,
            "lease_held": control.holds_lease,
            "lease_heartbeats": control.heartbeats,
            "cancelled": cancelled_at_step is not None,
            "lease_lost": lease_lost_message is not None,
            "executed_steps": executed_steps,
            "total_steps": len(steps),
        },
    }
    await db.commit()
    active_sink.on_finish(
        run.id,
        RunSummary(
            status=run.status.value,
            duration_ms=total_ms,
            error_message=run.error_message,
            summary=dict(run.result_summary or {}),
        ),
    )

    await _safe_publish(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": total_ms,
        },
    )


async def _run_android_device_matrix(
    db: AsyncSession,
    parent_run: TestRun,
    case: TestCase,
    extra_vars: dict,
) -> None:
    """Run one isolated child per compatible registered device and aggregate results."""
    config = case.config or {}
    requested = config.get("device_matrix") or []
    device_ids = [
        item.get("device_id") for item in requested if isinstance(item, dict) and item.get("device_id") is not None
    ]
    serials = [item if isinstance(item, str) else item.get("serial") for item in requested if item]
    conditions = []
    if device_ids:
        conditions.append(Device.id.in_([int(did) for did in device_ids]))
    if serials:
        conditions.append(Device.serial.in_([str(serial) for serial in serials if serial]))
    if conditions:
        from sqlalchemy import or_

        result = await db.execute(select(Device).where(or_(*conditions)))
        matched_devices = result.scalars().all()
    else:
        matched_devices = []
    available = [
        {
            "id": item.id,
            "serial": item.serial,
            "worker_id": getattr(item, "worker_id", None),
            "model": item.model,
            "brand": item.brand,
            "os_version": item.os_version,
            "sdk_version": item.sdk_version,
            "resolution": item.resolution,
        }
        for item in matched_devices
    ]
    try:
        variants = build_android_device_matrix(requested, available_devices=available)
    except DeviceCompatibilityError as exc:
        parent_run.status = RunStatus.error
        parent_run.error_message = str(exc)
        parent_run.result_summary = {**(parent_run.result_summary or {}), "device_matrix_error": str(exc)}
        await db.commit()
        await _safe_publish(parent_run.id, {"type": "completed", "run_id": parent_run.id, "status": "error"})
        return

    parent_run.status = RunStatus.running
    parent_run.result_summary = {
        **(parent_run.result_summary or {}),
        "device_matrix_total": len(variants),
        "device_matrix_variants": variants,
        "device_matrix_passed": 0,
        "device_matrix_failed": 0,
        "device_matrix_error": 0,
    }
    await db.commit()
    await _safe_publish(parent_run.id, {"type": "run_status", "run_id": parent_run.id, "status": "running"})

    child_specs: list[tuple[int, int, dict[str, Any]]] = []
    for index, variant in enumerate(variants):
        child = TestRun(
            case_id=case.id,
            triggered_by=parent_run.triggered_by,
            trace_id=parent_run.trace_id,
            status=RunStatus.pending,
            environment=parent_run.environment,
            iteration_index=index,
            iteration_data=variant,
            parent_run_id=parent_run.id,
        )
        db.add(child)
        await db.commit()
        await db.refresh(child)
        child_specs.append((child.id, index, variant))

    from app.core.config import settings

    if settings.ANDROID_MULTI_NODE_ENABLED and not settings.ATP_LOCAL_MODE:
        matrix_results = await _dispatch_multi_node_matrix_children(
            db,
            parent_run=parent_run,
            case=case,
            extra_vars=extra_vars,
            child_specs=child_specs,
        )
    else:
        semaphore = asyncio.Semaphore(max(1, int(settings.MATRIX_MAX_CONCURRENCY)))

        async def _bounded(coro):
            async with semaphore:
                return await coro

        matrix_results = await asyncio.gather(
            *(
                _bounded(
                    _run_android_device_matrix_variant(
                        child_id=child_id,
                        case_id=case.id,
                        module_id=getattr(case, "module_id", None),
                        base_config=config,
                        extra_vars=extra_vars,
                        index=index,
                        variant=variant,
                        owner_id=parent_run.triggered_by,
                    )
                )
                for child_id, index, variant in child_specs
            )
        )
    counts = {"passed": 0, "failed": 0, "error": 0, "cancelled": 0}
    for item in matrix_results:
        status_value = item["status"]
        counts[status_value if status_value in counts else "error"] += 1

    if counts["cancelled"]:
        parent_run.status = RunStatus.cancelled
        parent_run.error_message = parent_run.error_message or "用户取消执行"
    elif counts["failed"] == 0 and counts["error"] == 0:
        parent_run.status = RunStatus.passed
    else:
        parent_run.status = RunStatus.failed
    parent_run.result_summary = {
        **(parent_run.result_summary or {}),
        "device_matrix_passed": counts["passed"],
        "device_matrix_failed": counts["failed"],
        "device_matrix_error": counts["error"],
        "device_matrix_cancelled": counts["cancelled"],
        "device_matrix_results": matrix_results,
    }
    await db.commit()
    await _safe_publish(
        parent_run.id,
        {"type": "completed", "run_id": parent_run.id, "status": parent_run.status.value},
    )


async def _dispatch_multi_node_matrix_children(
    db: AsyncSession,
    *,
    parent_run: TestRun,
    case: TestCase,
    extra_vars: dict,
    child_specs: list[tuple[int, int, dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Route each matrix variant to its own Android Worker queue and aggregate child outcomes."""
    from app.core.config import settings
    from app.services.execution_routing import enqueue_case_run, resolve_android_device_dispatch
    from app.worker.tasks import run_test_case

    dispatched_ids: list[tuple[int, int, dict[str, Any]]] = []
    results_by_child: dict[int, dict[str, Any]] = {}

    for child_id, index, variant in child_specs:
        child = await db.get(TestRun, child_id)
        if child is None:
            results_by_child[child_id] = {
                "run_id": child_id,
                "index": index,
                "serial": variant.get("serial"),
                "device_id": variant.get("device_id"),
                "status": RunStatus.error.value,
                "duration_ms": None,
                "error": "设备矩阵子运行不存在",
            }
            continue

        try:
            queue, worker_meta = await resolve_android_device_dispatch(
                db,
                device_id=variant.get("device_id"),
                device_serial=variant.get("serial"),
            )
        except DeviceResolutionError as exc:
            err_text = f"{exc.code}: {exc.message}"
            child.status = RunStatus.error
            child.error_message = err_text
            await db.commit()
            results_by_child[child_id] = {
                "run_id": child_id,
                "index": index,
                "serial": variant.get("serial"),
                "device_id": variant.get("device_id"),
                "status": RunStatus.error.value,
                "duration_ms": None,
                "error": err_text,
            }
            continue

        child_vars = {
            **(extra_vars or {}),
            **worker_meta,
            "_device_matrix_variant": True,
            "device_id": worker_meta.get("device_id") or variant.get("device_id"),
            "device_serial": worker_meta.get("device_serial") or variant.get("serial"),
        }
        enqueue_case_run(
            run_test_case,
            child_id,
            child_vars,
            parent_run.trace_id,
            getattr(case, "case_type", "android"),
            queue_override=queue,
        )
        dispatched_ids.append((child_id, index, variant))

    terminal = {
        RunStatus.passed,
        RunStatus.failed,
        RunStatus.error,
        RunStatus.skipped,
        RunStatus.cancelled,
    }
    deadline = asyncio.get_running_loop().time() + max(1, int(settings.SUITE_CHILD_TASK_TIMEOUT_SECONDS))
    pending = {cid for cid, _idx, _var in dispatched_ids}

    while pending and asyncio.get_running_loop().time() < deadline:
        if await asyncio.to_thread(is_cancel_requested, parent_run.id):
            from app.services.web_run_control import request_cancel

            for cid in list(pending):
                try:
                    await asyncio.to_thread(request_cancel, cid)
                except Exception:
                    pass
        await asyncio.sleep(0.2)
        for cid, idx, variant in dispatched_ids:
            if cid not in pending:
                continue
            child = await db.get(TestRun, cid)
            if child is not None:
                await db.refresh(child)
                if child.status in terminal:
                    pending.discard(cid)
                    results_by_child[cid] = {
                        "run_id": cid,
                        "index": idx,
                        "serial": variant.get("serial"),
                        "device_id": variant.get("device_id"),
                        "status": child.status.value if hasattr(child.status, "value") else str(child.status),
                        "duration_ms": child.duration_ms,
                        "error": child.error_message,
                    }

    for cid, idx, variant in dispatched_ids:
        if cid not in pending:
            continue
        child = await db.get(TestRun, cid)
        timeout_err = "专用 Worker 执行矩阵子任务超时，请检查目标节点是否在线"
        if child is not None:
            child.status = RunStatus.error
            child.error_message = timeout_err
            await db.commit()
        results_by_child[cid] = {
            "run_id": cid,
            "index": idx,
            "serial": variant.get("serial"),
            "device_id": variant.get("device_id"),
            "status": RunStatus.error.value,
            "duration_ms": None,
            "error": timeout_err,
        }

    return [results_by_child[cid] for cid, _idx, _var in child_specs]


async def _run_android_device_matrix_variant(
    *,
    child_id: int,
    case_id: int,
    module_id: int | None = None,
    base_config: dict[str, Any],
    extra_vars: dict,
    index: int,
    variant: dict[str, Any],
    owner_id: int | None,
) -> dict[str, Any]:
    """Execute one Android matrix child with its own DB session and device lease."""
    from app.core.database import AsyncSessionLocal

    result = {
        "run_id": child_id,
        "index": index,
        "serial": variant.get("serial"),
        "status": RunStatus.error.value,
        "duration_ms": None,
        "error": None,
    }
    async with AsyncSessionLocal() as child_db:
        child = await child_db.get(TestRun, child_id)
        if child is None:
            result["error"] = "设备矩阵子运行不存在"
            return result

        child.status = RunStatus.running
        await child_db.commit()
        child_config = copy.deepcopy(base_config)
        child_config.pop("device_matrix", None)
        child_config["_device_matrix_variant"] = True
        child_config["device_serial"] = variant["serial"]
        if variant.get("device_id") is not None:
            child_config["device_id"] = int(variant["device_id"])
        child_case = SimpleNamespace(id=case_id, module_id=module_id, config=child_config)
        lease_token: str | None = None
        try:
            device_id = variant.get("device_id")
            if device_id is None:
                raise LookupError(f"设备 {variant['serial']} 缺少注册 ID")
            lease_ttl = _lease_ttl(base_config)
            lease = await acquire_device_lease(
                child_db,
                int(device_id),
                owner_id=owner_id,
                owner_label=f"case-run:{child.id}",
                ttl_seconds=lease_ttl,
            )
            lease_token = lease.lease_token
            await child_db.commit()
            # 子运行既响应自身取消，也响应父运行（矩阵整体）的取消。
            parent_ids = (child.parent_run_id,) if getattr(child, "parent_run_id", None) else ()
            control = AndroidRunControl(
                child.id,
                cancel_run_ids=parent_ids,
                device_id=int(device_id),
                device_serial=str(variant["serial"]),
                lease_token=lease_token,
                ttl_seconds=lease_ttl,
            )
            await _run_android_lowcode_steps(child_db, child, child_case, extra_vars, control=control)
        except (DeviceLeaseConflict, LookupError) as exc:
            child.status = RunStatus.error
            child.error_message = f"设备租约冲突: {exc}"
            await child_db.commit()
        except Exception as exc:
            logger.exception("Android matrix child %s failed", child_id)
            child.status = RunStatus.error
            child.error_message = str(exc)[:1000]
            await child_db.commit()
        finally:
            if lease_token:
                try:
                    await release_device_lease(child_db, int(variant["device_id"]), lease_token)
                    await child_db.commit()
                except Exception:
                    logger.exception("Failed to release Android lease for run %s", child.id)
            try:
                await asyncio.to_thread(clear_cancel_request, child.id)
            except Exception:
                logger.warning("Failed to clear cancel request for Android run %s", child.id, exc_info=True)

        result["status"] = child.status.value if hasattr(child.status, "value") else str(child.status)
        result["duration_ms"] = child.duration_ms
        result["error"] = child.error_message
        return result
