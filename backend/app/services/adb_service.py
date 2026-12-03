"""
ADB 设备扫描服务

提供：
  - scan_devices()    扫描 ADB 已连接设备，返回解析后的设备信息列表
  - get_device_props() 获取单台设备的详细属性
  - sanitize_adb_input_text() 转义 `adb shell input text` 的参数
"""

import asyncio
import logging
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

# 设备端 shell 会解释的元字符：adb 把参数拼成一行交给设备 shell，必须逐个加反斜杠转义（含 # 注释起始符）
_ADB_SHELL_META_CHARS = frozenset("\\'\"$&;|<>()`~*?[]{}!^#")


def sanitize_adb_input_text(text: str) -> str:
    """对 adb shell input text 参数进行安全转义与空白转换，防范 Shell 命令注入。

    空格与制表符统一转换为 ``%s``：adb 的 input text 没有可靠的 tab 语义，
    直接透传制表符会被设备端 shell 当作分隔符。设备投屏接口、scrcpy 文本
    降级通道和 Android 低代码执行器共用这一份转义规则。
    """
    cleaned = "".join(ch for ch in text if ch.isprintable() or ch == "\t")
    escaped: list[str] = []
    for ch in cleaned:
        if ch in (" ", "\t"):
            escaped.append("%s")
        elif ch in _ADB_SHELL_META_CHARS:
            escaped.append(f"\\{ch}")
        else:
            escaped.append(ch)
    return "".join(escaped)


@dataclass
class AdbDeviceInfo:
    serial: str
    status: str  # "device" / "offline" / "unauthorized"
    model: str | None = None
    brand: str | None = None
    os_version: str | None = None
    sdk_version: str | None = None
    resolution: str | None = None
    ip_address: str | None = None
    port: int | None = None


def adb_subprocess_env() -> dict[str, str]:
    """Build subprocess environment with ADB_SERVER_SOCKET when configured."""
    env = os.environ.copy()
    server_socket = (getattr(settings, "ADB_SERVER_SOCKET", "") or "").strip()
    if server_socket:
        env["ADB_SERVER_SOCKET"] = server_socket
    return env


def adb_subprocess_kwargs() -> dict[str, Any]:
    """Return optional subprocess env kwargs when ADB_SERVER_SOCKET is explicitly set."""
    server_socket = (getattr(settings, "ADB_SERVER_SOCKET", "") or "").strip()
    if not server_socket:
        return {}
    return {"env": adb_subprocess_env()}


def _run_adb(*args: str, timeout: int = 10) -> str | None:
    """同步执行 adb 命令，返回 stdout"""
    cmd = ["adb", *args]
    env = adb_subprocess_env()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        if proc.returncode != 0:
            logger.warning(
                "adb command failed (%s): %s",
                proc.returncode,
                (proc.stderr or "").strip(),
            )
            return None
        return proc.stdout.strip()
    except FileNotFoundError:
        logger.warning("adb command not found, is ADB installed?")
        return None
    except subprocess.TimeoutExpired:
        logger.warning("adb command timed out: %s", " ".join(cmd))
        return None
    except Exception as e:
        logger.error("adb command error: %s", e)
        return None


def _parse_devices_output(output: str) -> list[dict[str, str]]:
    """解析 `adb devices -l` 输出"""
    devices = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        # 格式: serial  status  key:value key:value ...
        parts = line.split()
        if len(parts) < 2:
            continue
        serial = parts[0]
        status = parts[1]  # device / offline / unauthorized
        props = {}
        for part in parts[2:]:
            if ":" in part:
                k, v = part.split(":", 1)
                props[k] = v
        devices.append({"serial": serial, "status": status, **props})
    return devices


def _parse_serial_address(serial: str) -> tuple[str | None, int | None]:
    """从 serial 中解析 IP 和端口（TCP 连接格式为 ip:port）"""
    if ":" not in serial:
        return None, None
    parts = serial.split(":")
    ip_address = parts[0]
    try:
        port = int(parts[1])
    except (ValueError, IndexError):
        port = None
    return ip_address, port


def _get_prop(serial: str, prop: str) -> str:
    """获取设备单个 property"""
    return _run_adb("-s", serial, "shell", "getprop", prop, timeout=5) or ""


def _get_resolution(serial: str) -> str | None:
    """获取设备分辨率"""
    output = _run_adb("-s", serial, "shell", "wm", "size", timeout=5) or ""
    # "Physical size: 1080x1920"
    match = re.search(r"(\d+x\d+)", output)
    return match.group(1) if match else None


_PROP_BATCH_SEPARATOR = "___ATP_PROP_SEP___"
_BASE_PROPS = [
    "ro.product.model",
    "ro.product.brand",
    "ro.build.version.release",
    "ro.build.version.sdk",
]


def _get_device_props_batch(serial: str) -> dict[str, str | None] | None:
    """参考 AutoDroid: 单次 Shell 往返取回所有核心属性 + 分辨率。

    将原本 5 次独立的子进程与网络往返压缩为 1 次，大幅降低局域网与无线 ADB 的扫描延迟。
    若设备返回异常或环境不支持（如 mock 未匹配），返回 None 以便回退到逐项查询。
    """
    script = f"; echo {_PROP_BATCH_SEPARATOR}; ".join([f"getprop {prop}" for prop in _BASE_PROPS] + ["wm size"])
    output = _run_adb("-s", serial, "shell", script, timeout=8)
    if not output or _PROP_BATCH_SEPARATOR not in output:
        return None

    parts = output.split(_PROP_BATCH_SEPARATOR)
    if len(parts) != len(_BASE_PROPS) + 1:
        return None

    model = parts[0].strip() or None
    brand = parts[1].strip() or None
    os_version = parts[2].strip() or None
    sdk_version = parts[3].strip() or None
    wm_output = parts[4].strip()
    match = re.search(r"(\d+x\d+)", wm_output)
    resolution = match.group(1) if match else None

    return {
        "model": model,
        "brand": brand,
        "os_version": os_version,
        "sdk_version": sdk_version,
        "resolution": resolution,
    }


def get_device_props(serial: str) -> AdbDeviceInfo:
    """获取单台设备的详细信息（优先 1-RTT 批量获取，失败则降级到逐项获取）"""
    batch = _get_device_props_batch(serial)
    if batch is not None:
        model = batch["model"]
        brand = batch["brand"]
        os_version = batch["os_version"]
        sdk_version = batch["sdk_version"]
        resolution = batch["resolution"]
    else:
        model = _get_prop(serial, "ro.product.model") or None
        brand = _get_prop(serial, "ro.product.brand") or None
        os_version = _get_prop(serial, "ro.build.version.release") or None
        sdk_version = _get_prop(serial, "ro.build.version.sdk") or None
        resolution = _get_resolution(serial)

    ip_address, port = _parse_serial_address(serial)

    return AdbDeviceInfo(
        serial=serial,
        status="device",
        model=model,
        brand=brand,
        os_version=os_version,
        sdk_version=sdk_version,
        resolution=resolution,
        ip_address=ip_address,
        port=port,
    )


def scan_devices() -> list[AdbDeviceInfo] | None:
    """扫描所有已连接的 ADB 设备（同步函数）"""
    output = _run_adb("devices", "-l")
    if output is None:
        return None
    if not output:
        return []

    raw_devices = _parse_devices_output(output)
    result: list[AdbDeviceInfo] = []

    for dev in raw_devices:
        serial = dev["serial"]
        status = dev["status"]

        if status == "device":
            info = get_device_props(serial)
            # adb devices -l 输出中也包含 model 信息，作为后备
            if not info.model and "model" in dev:
                info.model = dev["model"]
            result.append(info)
        else:
            # offline / unauthorized 设备只记录基础信息
            ip_address, port = _parse_serial_address(serial)
            result.append(
                AdbDeviceInfo(
                    serial=serial,
                    status=status,
                    model=dev.get("model"),
                    ip_address=ip_address,
                    port=port,
                )
            )

    return result


async def async_scan_devices() -> list[AdbDeviceInfo] | None:
    """异步版本：在线程池中执行扫描"""
    return await asyncio.get_running_loop().run_in_executor(None, scan_devices)


def connect_remote_device(host: str, port: int = 5555) -> tuple[bool, str]:
    """通过 adb connect <host>:<port> 接入远程设备，返回 (success, message)。"""
    cleaned_host = host.strip()
    target_port = port
    if ":" in cleaned_host:
        parts = cleaned_host.split(":", 1)
        cleaned_host = parts[0].strip()
        try:
            target_port = int(parts[1])
        except ValueError:
            pass
    address = f"{cleaned_host}:{target_port}"
    output = _run_adb("connect", address, timeout=15)
    if output is None:
        return False, f"ADB connect 命令执行失败或超时: {address}"
    lower = output.lower()
    if "connected to" in lower and "cannot connect" not in lower and "failed" not in lower:
        return True, output
    return False, output


async def async_connect_remote_device(host: str, port: int = 5555) -> tuple[bool, str]:
    """异步版本：在线程池中执行 adb connect"""
    return await asyncio.get_running_loop().run_in_executor(None, connect_remote_device, host, port)


def disconnect_remote_device(serial: str) -> tuple[bool, str]:
    """通过 adb disconnect <serial> 断开远程设备连接。"""
    address = serial.strip()
    output = _run_adb("disconnect", address, timeout=10)
    if output is None:
        return False, f"ADB disconnect 命令执行失败: {address}"
    return True, output


async def async_disconnect_remote_device(serial: str) -> tuple[bool, str]:
    """异步版本：在线程池中执行 adb disconnect"""
    return await asyncio.get_running_loop().run_in_executor(None, disconnect_remote_device, serial)
