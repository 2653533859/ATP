"""无数据库依赖，供桌面网关和 Android Worker 共用的单步设备协议。"""

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from .device_adapter import DeviceAdapterError, UiTarget
from .strict_replay import connect_strict_engine


def execute_node_action(command: dict[str, Any], check_write: Callable[[], None]) -> dict[str, Any]:
    action = command["action"]
    params = command["params"]
    try:
        adapter = connect_strict_engine(command["serial"], command["package"]).adapter
        if action == "observe":
            return {"nodes": [asdict(node) for node in adapter.observe(attempts=params["attempts"])]}
        if action == "wait_for":
            adapter.wait_for(UiTarget(**params["target"]), timeout_ms=params["timeout_ms"], absent=params["absent"])
        elif action == "tap":
            adapter.tap(UiTarget(**params["target"]), assert_write_allowed=check_write)
        elif action == "replace_text":
            adapter.replace_text(params["resource_id"], params["value"], assert_write_allowed=check_write)
        elif action == "press_back":
            adapter.press_back(assert_write_allowed=check_write)
        elif action == "swipe":
            adapter.swipe(params["direction"], params["distance_fraction"], assert_write_allowed=check_write)
        else:
            return {"error": "unsupported_action"}
        return {"ok": True}
    except DeviceAdapterError as exc:
        return {"error": str(exc)}
    except Exception:
        return {"error": "device_unavailable"}
