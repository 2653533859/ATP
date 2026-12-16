"""设备维护与交互式 Agent 的路由回归。所有设备写入均由测试替身接收。"""

import asyncio
import json
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from app.api.v1 import android_agent, device_mirror, devices
from app.core.encryption import decrypt, encrypt
from app.models.android_agent import AndroidAgentSession
from app.models.bootstrap import load_all_models
from app.models.device import Device, DeviceStatus
from app.schemas.desktop_client import ClientAgentStepIn
from app.schemas.device import DeviceMetricsBatchIn
from app.services.android_agent import node_dispatch
from app.services.android_agent.device_adapter import DeviceAdapterError
from app.services.device_maintenance import collect_metrics, reboot
from desktop.gateway.agent import poll_agent, strict_executor

load_all_models()


def test_maintenance_parses_snapshot_and_issues_a_single_reboot():
    run = Mock(return_value="level: 0\nscale: 90\ntemperature: -35\nMemAvailable: 2048 kB")
    result = collect_metrics(run, "usb")
    assert result["metrics"] == {"battery_pct": 0, "temperature_c": -3.5, "available_memory_mib": 2}
    run.reset_mock()
    run.return_value = None
    assert reboot(run, "usb")["ok"] is False
    run.assert_called_once_with("-s", "usb", "reboot", timeout=8)


@pytest.mark.asyncio
async def test_batch_metrics_preserves_order_and_partial_failures(monkeypatch):
    rows = [Device(id=i, serial=str(i), status=DeviceStatus.online) for i in (1, 2)]
    result = Mock()
    result.scalars.return_value.all.return_value = rows
    db = SimpleNamespace(execute=AsyncMock(return_value=result))

    async def operation(device, action):
        assert action == "metrics"
        if device.id == 2:
            raise HTTPException(503, "offline")
        return {"metrics": {"battery_pct": 0}}

    monkeypatch.setattr(devices, "_maintenance_operation", operation)
    samples = await devices.collect_device_metrics(DeviceMetricsBatchIn(device_ids=[2, 1, 3, 1]), db)
    assert [sample.device_id for sample in samples] == [2, 1, 3]
    assert samples[0].error == "offline"
    assert samples[1].battery_pct == 0
    assert samples[2].error


@pytest.mark.asyncio
async def test_multi_node_control_is_bound_to_worker_and_epoch(monkeypatch):
    monkeypatch.setattr(android_agent.settings, "ANDROID_MULTI_NODE_ENABLED", True)
    monkeypatch.setattr(android_agent.settings, "ANDROID_AGENT_ENABLED", True)
    device = Device(id=7, serial="usb", worker_id="worker-a", status=DeviceStatus.busy)
    session = AndroidAgentSession(
        id=5, device_id=7, control_epoch=9, lease_token="test", controller="agent", status="running", package_name="app"
    )
    db = SimpleNamespace(
        get=AsyncMock(side_effect=lambda model, *_a, **_kw: session if model is AndroidAgentSession else device)
    )
    monkeypatch.setattr(node_dispatch, "get_active_device_lease", AsyncMock(return_value=object()))
    commands = []

    async def dispatch(operation, serial, params, *, worker_id, **kwargs):
        assert operation == "agent_step" and worker_id == "worker-a" and serial == "usb"
        assert params["device_id"] == 7
        command = json.loads(decrypt(params["command"]))
        await node_dispatch.check_command(db, command)
        commands.append(command)
        return {"response": encrypt(json.dumps({"ok": True}))}

    monkeypatch.setattr(device_mirror, "_dispatch_worker_operation", dispatch)
    adapter = await android_agent._session_adapter(device, 5, 9, "test", "app", manual=False)
    gate = Mock()
    await asyncio.to_thread(adapter.press_back, assert_write_allowed=gate)
    gate.assert_called_once()
    assert commands[0]["action"] == "press_back"
    session.control_epoch += 1
    with pytest.raises(DeviceAdapterError, match="control_epoch_changed"):
        await node_dispatch.check_command(db, commands[0])


@pytest.mark.asyncio
async def test_desktop_claim_hides_lease_and_authorizes_once(monkeypatch):
    cid = "a" * 32
    command = {
        "id": cid,
        "client_id": "client-a",
        "device_id": 7,
        "owner_id": 2,
        "serial": "usb",
        "package": "app",
        "action": "press_back",
        "params": {},
        "lease_token": "hidden",
        "deadline": time.time() + 30,
    }
    redis = SimpleNamespace(
        blpop=AsyncMock(return_value=("queue", cid)),
        get=AsyncMock(return_value=encrypt(json.dumps(command))),
        set=AsyncMock(side_effect=[True, False]),
        aclose=AsyncMock(),
    )
    monkeypatch.setattr(node_dispatch, "get_async_redis", lambda **kwargs: redis)
    monkeypatch.setattr(node_dispatch, "check_command", AsyncMock())
    body = ClientAgentStepIn(client_id="client-a", phase="claim")
    response = await node_dispatch.desktop_step(None, body, 2)
    assert response["action"] == "press_back" and "lease_token" not in response
    body = ClientAgentStepIn(client_id="client-a", phase="authorize", command_id=cid)
    with pytest.raises(HTTPException):
        await node_dispatch.desktop_step(None, body, 3)
    await node_dispatch.desktop_step(None, body, 2)
    with pytest.raises(HTTPException):
        await node_dispatch.desktop_step(None, body, 2)
    assert redis.set.call_args.kwargs["nx"]


def test_desktop_poll_requires_local_mapping_and_write_authorization(monkeypatch):
    from backend.app.services.android_agent import node_actions

    events = []
    command = {"id": "a" * 32, "device_id": 7, "serial": "usb", "action": "press_back", "package": "app", "params": {}}

    def exchange(_method, _path, *, json_body):
        events.append(json_body["phase"])
        return command if json_body["phase"] == "claim" else {"ok": True}

    def press_back(*, assert_write_allowed):
        assert_write_allowed()
        events.append("write")

    engine = SimpleNamespace(adapter=SimpleNamespace(press_back=press_back))
    monkeypatch.setattr(node_actions, "connect_strict_engine", lambda *_: engine)
    sync = SimpleNamespace(
        config=SimpleNamespace(client_id="a"), device_id_to_serial={7: "usb"}, local_serials={"usb"}, outbox_scope="a"
    )
    worker = SimpleNamespace(sync_service=sync, _request_fn=lambda _: exchange, _shutdown=Event())
    poll_agent(worker, "a")
    assert events == ["claim", "authorize", "write", "finish"]
    sync.local_serials.clear()
    events.clear()
    poll_agent(worker, "a")
    assert events == ["claim", "finish"]


def test_desktop_strict_executor_rejects_unknown_action_and_cancel(monkeypatch):
    from atp_device_engine.lowcode_runner import AndroidRunCancelledError
    from backend.app.services.android_agent import strict_replay

    engine = Mock()
    engine.execute.return_value = {"success": True}
    monkeypatch.setattr(strict_replay, "connect_strict_engine", lambda *_: engine)
    stop = Event()
    execute = strict_executor(Mock(), "usb", "app", stop)
    assert execute("usb", "click", {"resource_id": "app:id/name"})["success"]
    assert not execute("usb", "invalid", {})["success"]
    stop.set()
    with pytest.raises(AndroidRunCancelledError):
        execute("usb", "click", {})
    engine.execute.assert_called_once()


@pytest.mark.asyncio
async def test_desktop_maintenance_routes_to_owner_and_rechecks_reboot_lease(monkeypatch):
    device = Device(id=7, serial="usb", worker_id="client:lab", client_id="lab", owner_id=2, status=DeviceStatus.busy)
    dispatch = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(node_dispatch, "dispatch_desktop", dispatch)
    await devices._maintenance_operation(device, "reboot", "test")
    command = dispatch.call_args.args[0]
    assert command["client_id"] == "lab" and command["serial"] == "usb"
    db = SimpleNamespace(get=AsyncMock(return_value=device))
    lease = AsyncMock(return_value=None)
    monkeypatch.setattr(node_dispatch, "get_active_device_lease", lease)
    with pytest.raises(DeviceAdapterError, match="lease_lost"):
        await node_dispatch.check_command(db, command)
    lease.return_value = SimpleNamespace(owner_label="device.reboot")
    await node_dispatch.check_command(db, command)
