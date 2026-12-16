"""桌面侧 Android Agent 单步执行。只接受已注册到当前账号的本机设备。"""

from __future__ import annotations

import asyncio
import logging
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Any
from threading import Event

if TYPE_CHECKING:
    from desktop.gateway.dispatcher import DesktopDispatchWorker

logger = logging.getLogger(__name__)


def agent_available() -> bool:
    try:
        return version("uiautomator2") == "3.2.1"
    except PackageNotFoundError:
        return False


def strict_executor(driver: Any, serial: str, package: str, cancel: Event):
    from atp_device_engine.lowcode_runner import AndroidRunCancelledError, _execute_adb_step
    from backend.app.services.android_agent.strict_replay import (
        STRICT_ACTIONS,
        STRICT_PASSTHROUGH_ACTIONS,
        connect_strict_engine,
    )

    engine = connect_strict_engine(serial, package)

    def check_cancel() -> None:
        if cancel.is_set():
            raise AndroidRunCancelledError("用户取消执行")

    def execute(target: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        check_cancel()
        if target != serial:
            return {"success": False, "error": "device_mismatch"}
        if action in STRICT_ACTIONS:
            return engine.execute(action, params, assert_write_allowed=check_cancel, check_cancel=check_cancel)
        if action in STRICT_PASSTHROUGH_ACTIONS:
            return _execute_adb_step(driver, serial, action, params, cancel_check=cancel.is_set)
        return {"success": False, "error": "unsupported_action"}

    return execute


def poll_agent(worker: DesktopDispatchWorker, scope: str) -> None:
    from backend.app.services.android_agent.node_actions import execute_node_action

    sync = worker.sync_service
    request = worker._request_fn(scope)
    client_id = sync.config.client_id

    def exchange(phase: str, **kwargs: Any) -> dict[str, Any]:
        return dict(
            request(
                "POST",
                "/client-dispatch/agent-step",
                json_body={
                    "client_id": client_id,
                    "phase": phase,
                    **kwargs,
                },
            )
        )

    command = exchange("claim")
    if not command:
        return

    def matches_device() -> bool:
        return (
            not worker._shutdown.is_set()
            and sync.outbox_scope == scope
            and sync.device_id_to_serial.get(command["device_id"]) == command["serial"]
            and command["serial"] in sync.local_serials
        )

    def check_write() -> None:
        if not matches_device() or not exchange("authorize", command_id=command["id"]).get("ok"):
            raise RuntimeError("device_unavailable")

    if not matches_device():
        result = {"error": "device_unavailable"}
    elif command["action"] in {"metrics", "reboot"}:
        from backend.app.services.device_maintenance import collect_metrics, reboot

        if command["action"] == "metrics":
            result = collect_metrics(sync.driver.run, command["serial"])
        else:
            check_write()
            result = reboot(sync.driver.run, command["serial"])
    else:
        result = execute_node_action(command, check_write)
    exchange("finish", command_id=command["id"], response=result)


async def agent_loop(worker: DesktopDispatchWorker, stop: asyncio.Event) -> None:
    if not agent_available():
        return
    while not stop.is_set():
        scope = worker.sync_service.outbox_scope
        if scope and worker.sync_service.local_serials:
            try:
                await asyncio.to_thread(poll_agent, worker, scope)
                continue
            except Exception as exc:
                logger.debug("Agent polling interrupted: %s", type(exc).__name__)
        await asyncio.sleep(3)
