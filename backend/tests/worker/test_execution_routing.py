from __future__ import annotations

import asyncio
import types

import pytest

from app.core.config import settings
from app.models.case import CaseType
from app.services.execution_routing import (
    ANDROID_EXECUTION_QUEUE,
    DEFAULT_EXECUTION_QUEUE,
    enqueue_case_run,
    execution_queue_for_case_type,
    resolve_suite_execution_queue,
)


@pytest.fixture(autouse=True)
def _force_local_routing_mode(monkeypatch):
    """仓库 .env 默认开启多节点；本文件按单机专用队列断言。"""
    monkeypatch.setattr(settings, "ANDROID_MULTI_NODE_ENABLED", False)


class _ScalarResult:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class _DB:
    def __init__(self, values):
        self.values = values

    async def execute(self, _query):
        return types.SimpleNamespace(scalars=lambda: _ScalarResult(self.values))


def test_android_case_uses_dedicated_queue(monkeypatch):
    monkeypatch.setattr("app.services.execution_routing.settings.WEB_EXECUTION_QUEUE", "default")
    monkeypatch.setattr("app.services.execution_routing.settings.PROTOCOL_EXECUTION_QUEUE", "default")
    assert execution_queue_for_case_type(CaseType.android) == ANDROID_EXECUTION_QUEUE
    assert execution_queue_for_case_type(CaseType.api) == DEFAULT_EXECUTION_QUEUE
    assert execution_queue_for_case_type(CaseType.web) == DEFAULT_EXECUTION_QUEUE


def test_protocol_cases_can_use_environment_isolated_queue(monkeypatch):
    monkeypatch.setattr(
        "app.services.execution_routing.settings.PROTOCOL_EXECUTION_QUEUE",
        "protocol.atp-single-node",
    )

    for case_type in (CaseType.api, CaseType.graphql, CaseType.websocket, CaseType.grpc):
        assert execution_queue_for_case_type(case_type) == "protocol.atp-single-node"

    calls = {}
    task = types.SimpleNamespace(
        delay=lambda *_args, **_kwargs: calls.update(kind="delay"),
        apply_async=lambda **kwargs: calls.update(kind="apply_async", **kwargs),
    )
    queue = enqueue_case_run(task, 13, {"token": "value"}, "trace-13", CaseType.api)

    assert queue == "protocol.atp-single-node"
    assert calls == {
        "kind": "apply_async",
        "args": (13, {"token": "value"}, "trace-13"),
        "queue": "protocol.atp-single-node",
    }


def test_protocol_case_empty_queue_falls_back_to_default(monkeypatch):
    monkeypatch.setattr("app.services.execution_routing.settings.PROTOCOL_EXECUTION_QUEUE", "  ")

    assert execution_queue_for_case_type(CaseType.api) == DEFAULT_EXECUTION_QUEUE


def test_protocol_only_suite_uses_environment_isolated_queue(monkeypatch):
    monkeypatch.setattr(
        "app.services.execution_routing.settings.PROTOCOL_EXECUTION_QUEUE",
        "protocol.atp-single-node",
    )
    suite = types.SimpleNamespace(case_ids=[{"case_id": 1}, {"case_id": 2}])

    queue = asyncio.run(resolve_suite_execution_queue(_DB([CaseType.graphql, CaseType.grpc]), suite))

    assert queue == "protocol.atp-single-node"


def test_web_case_can_use_environment_isolated_queue(monkeypatch):
    monkeypatch.setattr("app.services.execution_routing.settings.WEB_EXECUTION_QUEUE", "web.atp-single-node")

    assert execution_queue_for_case_type(CaseType.web) == "web.atp-single-node"

    calls = {}
    task = types.SimpleNamespace(
        delay=lambda *_args, **_kwargs: calls.update(kind="delay"),
        apply_async=lambda **kwargs: calls.update(kind="apply_async", **kwargs),
    )
    queue = enqueue_case_run(task, 12, {}, "trace-12", CaseType.web)

    assert queue == "web.atp-single-node"
    assert calls == {"kind": "apply_async", "args": (12, {}, "trace-12"), "queue": "web.atp-single-node"}


def test_web_case_empty_queue_falls_back_to_default(monkeypatch):
    monkeypatch.setattr("app.services.execution_routing.settings.WEB_EXECUTION_QUEUE", "  ")

    assert execution_queue_for_case_type(CaseType.web) == DEFAULT_EXECUTION_QUEUE


def test_web_only_suite_uses_environment_isolated_queue(monkeypatch):
    monkeypatch.setattr("app.services.execution_routing.settings.WEB_EXECUTION_QUEUE", "web.atp-single-node")
    suite = types.SimpleNamespace(case_ids=[{"case_id": 1}, {"case_id": 2}])

    queue = asyncio.run(resolve_suite_execution_queue(_DB([CaseType.web, CaseType.web]), suite))

    assert queue == "web.atp-single-node"


def test_enqueue_case_run_uses_explicit_queue_for_android():
    calls = {}
    task = types.SimpleNamespace(
        delay=lambda *_args, **_kwargs: calls.update(kind="delay"),
        apply_async=lambda **kwargs: calls.update(kind="apply_async", **kwargs),
    )

    queue = enqueue_case_run(task, 11, {"x": "y"}, "trace-11", CaseType.android)

    assert queue == ANDROID_EXECUTION_QUEUE
    assert calls == {
        "kind": "apply_async",
        "args": (11, {"x": "y"}, "trace-11"),
        "queue": ANDROID_EXECUTION_QUEUE,
    }


def test_android_only_suite_uses_android_queue():
    suite = types.SimpleNamespace(case_ids=[{"case_id": 1}, {"case_id": 2}])
    queue = asyncio.run(resolve_suite_execution_queue(_DB([CaseType.android, CaseType.android]), suite))
    assert queue == ANDROID_EXECUTION_QUEUE


def test_mixed_suite_stays_on_default_queue():
    suite = types.SimpleNamespace(case_ids=[{"case_id": 1}, {"case_id": 2}])
    queue = asyncio.run(resolve_suite_execution_queue(_DB([CaseType.android, CaseType.api]), suite))
    assert queue == DEFAULT_EXECUTION_QUEUE


def test_ios_only_suite_uses_ios_queue():
    suite = types.SimpleNamespace(case_ids=[{"case_id": 1}, {"case_id": 2}])
    queue = asyncio.run(resolve_suite_execution_queue(_DB([CaseType.ios, CaseType.ios]), suite))
    assert queue == "ios"


def test_client_owned_android_script_case_rejected_before_dispatch(monkeypatch):
    import pytest
    from app.services import execution_routing
    from app.services.device_resolution import DeviceResolutionError

    async def _fake_resolve_dispatch(_db, **_kwargs):
        return "client:desktop-01", {"_target_client_id": "desktop-01", "device_id": 1, "device_serial": "DEV-1"}

    monkeypatch.setattr(execution_routing, "resolve_android_device_dispatch", _fake_resolve_dispatch)
    case = types.SimpleNamespace(
        case_type=CaseType.android,
        config={"script_path": "tests/test_app.py", "device_id": 1},
    )

    with pytest.raises(DeviceResolutionError) as exc:
        asyncio.run(execution_routing.resolve_android_case_dispatch_target(object(), case))
    assert exc.value.code == "client_android_unsupported"
