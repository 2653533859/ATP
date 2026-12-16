"""按设备归属路由单步操作。模型、项目数据与控制权留在服务端。"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Any
from uuid import uuid4

from app.core.config import settings
from app.core.encryption import decrypt, encrypt
from app.core.redis_client import close_async_redis, get_async_redis
from app.models.android_agent import AndroidAgentSession
from app.models.device import Device, DeviceStatus
from app.schemas.desktop_client import ClientAgentStepIn
from app.services.device_leases import get_active_device_lease
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .device_adapter import DeviceAdapterError, UiTarget
from .observation import UiNode


async def validate_worker_command(command: dict[str, Any], *, write: bool = False) -> None:
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await check_command(db, command)
    if write:
        redis = get_async_redis()
        try:
            if not await redis.set(f"agent:executed:{command['id']}", "1", nx=True, ex=90):
                raise DeviceAdapterError("write_outcome_unknown")
        finally:
            await close_async_redis(redis)


class RoutedAdapter:
    def __init__(self, dispatch: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]):
        self.loop = asyncio.get_running_loop()
        self.dispatch = dispatch

    def _send(self, action: str, **params: Any) -> dict[str, Any]:
        future = asyncio.run_coroutine_threadsafe(self.dispatch(action, params), self.loop)
        try:
            result = future.result(timeout=50)
        except Exception:
            future.cancel()
            reason = "device_unavailable" if action in {"observe", "wait_for"} else "write_outcome_unknown"
            raise DeviceAdapterError(reason) from None
        if result.get("error"):
            raise DeviceAdapterError(result["error"])
        if action != "observe" and result.get("ok") is not True:
            raise DeviceAdapterError("write_outcome_unknown")
        return result

    def observe(self, *, attempts: int = 3) -> list[UiNode]:
        result = self._send("observe", attempts=attempts)
        try:
            return [UiNode(**node) for node in result["nodes"]]
        except (KeyError, TypeError):
            raise DeviceAdapterError("observation_unavailable") from None

    def wait_for(self, target: UiTarget, *, timeout_ms: int, absent: bool = False) -> list[UiNode]:
        self._send("wait_for", target=asdict(target), timeout_ms=timeout_ms, absent=absent)
        return []

    def tap(self, target: UiTarget, *, assert_write_allowed: Callable[[], None]) -> None:
        assert_write_allowed()
        self._send("tap", target=asdict(target))

    def replace_text(self, resource_id: str, value: str, *, assert_write_allowed: Callable[[], None]) -> None:
        assert_write_allowed()
        self._send("replace_text", resource_id=resource_id, value=value)

    def press_back(self, *, assert_write_allowed: Callable[[], None]) -> None:
        assert_write_allowed()
        self._send("press_back")

    def swipe(self, direction: str, distance_fraction: float, *, assert_write_allowed: Callable[[], None]) -> None:
        assert_write_allowed()
        self._send("swipe", direction=direction, distance_fraction=distance_fraction)


async def check_command(db: AsyncSession, command: dict[str, Any]) -> None:
    device = await db.get(Device, command["device_id"], populate_existing=True)
    if (
        command["deadline"] <= time.time()
        or device is None
        or device.status == DeviceStatus.offline
        or device.serial != command["serial"]
        or device.worker_id != command["worker_id"]
        or device.client_id != command["client_id"]
        or device.owner_id != command["owner_id"]
    ):
        raise DeviceAdapterError("device_unavailable")
    if command["action"] == "metrics":
        return
    if command["action"] == "reboot":
        lease = await get_active_device_lease(db, device.id, command["lease_token"])
        if not lease or lease.owner_label != "device.reboot":
            raise DeviceAdapterError("lease_lost")
        return
    session = await db.get(AndroidAgentSession, command["session_id"], populate_existing=True)
    if (
        not settings.ANDROID_AGENT_ENABLED
        or session is None
        or session.device_id != device.id
        or session.package_name != command["package"]
        or session.control_epoch != command["epoch"]
        or session.lease_token != command["lease_token"]
        or not session.lease_token
        or not await get_active_device_lease(db, device.id, session.lease_token)
    ):
        raise DeviceAdapterError("control_epoch_changed")
    if command["manual"]:
        if session.status != "paused" or session.controller not in {"manual", "human"}:
            raise DeviceAdapterError("manual_control_changed")
    elif session.status != "running" or session.controller != "agent":
        raise DeviceAdapterError("write_cancelled")


async def desktop_step(db: AsyncSession, body: ClientAgentStepIn, owner_id: int | None) -> dict[str, Any]:
    redis = get_async_redis(socket_timeout=15)
    try:
        command_id = body.command_id
        if body.phase == "claim":
            queued = await redis.blpop([f"agent:queue:{body.client_id}"], timeout=10)
            if not queued:
                return {}
            command_id = queued[1]
        if not command_id:
            raise HTTPException(422, "缺少指令 ID")
        key = f"agent:command:{body.client_id}:{command_id}"
        sealed = await redis.get(key)
        if not sealed:
            raise HTTPException(409, "指令已过期")
        command = json.loads(decrypt(sealed))
        if command["owner_id"] != owner_id or command["client_id"] != body.client_id or command["id"] != command_id:
            raise HTTPException(409, "指令归属已变更")
        if body.phase == "finish":
            response = json.dumps(body.response or {})
            if len(response) > 4_194_304:
                raise HTTPException(413, "设备返回内容过大")
            async with redis.pipeline() as pipe:
                pipe.rpush(key + ":result", encrypt(response))
                pipe.expire(key + ":result", 45)
                pipe.delete(key)
                await pipe.execute()
            return {"ok": True}
        try:
            await check_command(db, command)
        except DeviceAdapterError as exc:
            raise HTTPException(409, str(exc)) from exc
        if body.phase == "authorize":
            if not await redis.set(key + ":authorized", "1", nx=True, ex=60):
                raise HTTPException(409, "该指令已执行授权")
            return {"ok": True}
        return {field: command[field] for field in ("id", "device_id", "serial", "package", "action", "params")}
    finally:
        await close_async_redis(redis)


async def dispatch_desktop(command: dict[str, Any], *, timeout: int = 45) -> dict[str, Any]:
    redis = get_async_redis(socket_timeout=48)
    queue = f"agent:queue:{command['client_id']}"
    key = f"agent:command:{command['client_id']}:{command['id']}"
    try:
        async with redis.pipeline() as pipe:
            pipe.set(key, encrypt(json.dumps(command)), ex=timeout - 1)
            pipe.rpush(queue, command["id"])
            pipe.expire(queue, 45)
            await pipe.execute()
        reply = await redis.blpop([key + ":result"], timeout=timeout)
        if not reply:
            raise TimeoutError
        return dict(json.loads(decrypt(reply[1])))
    finally:
        await close_async_redis(redis)


def routed_adapter(
    device: Device, session_id: int, epoch: int, lease_token: str, package: str, *, manual: bool
) -> RoutedAdapter:
    from app.api.v1.device_mirror import _dispatch_for_device

    async def dispatch(action: str, params: dict[str, Any]) -> dict[str, Any]:
        command = {
            "id": uuid4().hex,
            "session_id": session_id,
            "device_id": device.id,
            "worker_id": device.worker_id,
            "client_id": device.client_id,
            "owner_id": device.owner_id,
            "serial": device.serial,
            "package": package,
            "lease_token": lease_token,
            "epoch": epoch,
            "manual": manual,
            "deadline": time.time() + 42,
            "action": action,
            "params": params,
        }
        if device.client_id:
            return await dispatch_desktop(command)
        result = await _dispatch_for_device(
            device, "agent_step", {"command": encrypt(json.dumps(command))}, timeout_seconds=45
        )
        return dict(json.loads(decrypt(result["response"])))

    return RoutedAdapter(dispatch)
