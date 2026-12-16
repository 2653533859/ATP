"""Android 设备维护操作，仅接受服务端已解析的设备序列号。"""

import re
from collections.abc import Callable
from typing import Any


def collect_metrics(run_adb: Callable[..., str | None], serial: str) -> dict[str, Any]:
    raw = run_adb("-s", serial, "shell", "dumpsys battery; cat /proc/meminfo", timeout=6) or ""

    def read_number(label: str) -> int | None:
        match = re.search(rf"^\s*{label}:\s*(-?\d+)\b", raw, re.MULTILINE)
        return int(match[1]) if match else None

    level = read_number("level")
    scale = read_number("scale")
    scale = 100 if scale is None else scale
    temp = read_number("temperature")
    memory = read_number("MemAvailable")
    metrics = {
        "battery_pct": round(level * 100 / scale, 1)
        if level is not None and scale > 0 and 0 <= level <= scale
        else None,
        "temperature_c": temp / 10 if temp is not None else None,
        "available_memory_mib": memory // 1024 if memory is not None and memory >= 0 else None,
    }
    if all(value is None for value in metrics.values()):
        return {"ok": False, "error": "设备未返回有效指标"}
    return {"ok": True, "metrics": metrics}


def reboot(run_adb: Callable[..., str | None], serial: str) -> dict[str, Any]:
    # adb reboot 成功时 stdout 为空串，超时等失败返回 None。重启指令只发送一次。
    if run_adb("-s", serial, "reboot", timeout=8) is None:
        return {"ok": False, "error": "重启结果未知，请先刷新设备状态"}
    return {"ok": True}
