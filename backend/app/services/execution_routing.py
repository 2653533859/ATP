"""Execution queue routing shared by API entry points.

Device cases must reach Workers with their local automation dependencies,
while Web and protocol cases may need deployment-specific queues when several
ATP releases share one broker. Keeping the mapping here prevents entry points
from silently bypassing those boundaries.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.models.case import CaseType, TestCase
from app.models.plan import TestPlan
from app.models.suite import TestSuite

DEFAULT_EXECUTION_QUEUE = "default"
ANDROID_EXECUTION_QUEUE = "android"
IOS_EXECUTION_QUEUE = "ios"
PROTOCOL_CASE_TYPES = {
    CaseType.api.value,
    CaseType.graphql.value,
    CaseType.websocket.value,
    CaseType.grpc.value,
}


def execution_queue_for_case_type(case_type: CaseType | str | None) -> str:
    """Return the Celery queue required by a case type."""

    value = case_type.value if isinstance(case_type, CaseType) else str(case_type or "")
    if value == CaseType.android.value:
        return ANDROID_EXECUTION_QUEUE
    if value == CaseType.ios.value:
        return IOS_EXECUTION_QUEUE
    if value == CaseType.web.value:
        return settings.WEB_EXECUTION_QUEUE.strip() or DEFAULT_EXECUTION_QUEUE
    if value in PROTOCOL_CASE_TYPES:
        return settings.PROTOCOL_EXECUTION_QUEUE.strip() or DEFAULT_EXECUTION_QUEUE
    return DEFAULT_EXECUTION_QUEUE


def suite_child_needs_worker(case_type: CaseType | str | None, execution_queue: str) -> bool:
    """单进程 Worker 不能一边等待子任务，一边消费发回自身的队列。"""
    target = execution_queue_for_case_type(case_type)
    if target in {DEFAULT_EXECUTION_QUEUE, execution_queue}:
        return False
    # 设备任务仍需按设备归属解析目标节点或桌面客户端，不能仅凭队列列表就地执行。
    value = case_type.value if isinstance(case_type, CaseType) else str(case_type or "")
    if value != CaseType.web.value and value not in PROTOCOL_CASE_TYPES:
        return True
    # Compose 与 Helm 均使用 CELERY_QUEUES 作为当前 Worker 的 -Q 参数。
    local_queues = {name.strip() for name in settings.CELERY_QUEUES.split(",")}
    return execution_queue not in local_queues or target not in local_queues


def enqueue_case_run(
    task: Any,
    run_id: int,
    extra_vars: dict,
    trace_id: str | None,
    case_type: Any,
    *,
    queue_override: str | None = None,
) -> str:
    """Enqueue a case run and return the selected queue.

    ``delay`` remains the default path when no dedicated queue is configured,
    so existing callers and test doubles keep their backwards-compatible
    contract. Explicitly routed cases cannot rely on Celery's static task route
    because it cannot inspect the case row after publication.
    """

    queue = (queue_override or "").strip() or execution_queue_for_case_type(case_type)
    enqueue_task(task, (run_id, extra_vars, trace_id), queue)
    return queue


def http_status_for_device_resolution(code: str) -> int:
    """Map DeviceResolutionError codes to HTTP status codes per frozen contract."""
    if code in {"worker_offline", "worker_registry_unavailable"}:
        return 503
    return 409


async def resolve_android_device_queue(
    db: Any,
    *,
    device_id: int | None = None,
    device_serial: str | None = None,
) -> str:
    """Resolve the target ``android.<worker_id>`` queue for a specific Android device."""
    queue, _meta = await resolve_android_device_dispatch(
        db,
        device_id=device_id,
        device_serial=device_serial,
    )
    return queue


async def resolve_client_device_target(
    db: Any,
    *,
    device_id: int | None = None,
    device_serial: str | None = None,
) -> tuple[str, dict[str, Any]] | None:
    """Return ``('client:<client_id>', meta)`` when the target device is desktop-owned, else None."""
    if (device_id is None and not device_serial) or not callable(getattr(db, "execute", None)):
        return None

    from app.models.desktop_client import ClientNode, ClientNodeStatus
    from app.services.device_resolution import DeviceResolutionError, resolve_device_async

    try:
        probe_device = await resolve_device_async(
            db,
            device_id=device_id,
            serial=device_serial,
            require_claimed=False,
        )
    except DeviceResolutionError:
        return None

    if probe_device is None or getattr(probe_device, "connection_mode", None) != "client_owned":
        return None

    client_id = str(getattr(probe_device, "client_id", None) or "").strip()
    if not client_id:
        raise DeviceResolutionError(
            "worker_offline",
            f"设备 {probe_device.serial} 尚未绑定桌面客户端，无法执行",
        )
    node = (await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))).scalar_one_or_none()
    if node is None or node.status != ClientNodeStatus.online.value:
        raise DeviceResolutionError(
            "worker_offline",
            f"设备 {probe_device.serial} 所属桌面端 '{client_id}' 当前离线，无法执行",
        )
    return f"client:{client_id}", {
        "_target_client_id": client_id,
        "connection_mode": "client_owned",
        "device_id": int(probe_device.id),
        "device_serial": str(probe_device.serial),
        "owner_id": node.owner_id,
    }


async def resolve_android_device_dispatch(
    db: Any,
    *,
    device_id: int | None = None,
    device_serial: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Resolve ``(queue, worker_meta)`` for an Android device, converting Redis errors to 503 codes."""
    client_target = await resolve_client_device_target(db, device_id=device_id, device_serial=device_serial)
    if client_target is not None:
        return client_target

    if not settings.ANDROID_MULTI_NODE_ENABLED:
        return ANDROID_EXECUTION_QUEUE, {}

    from app.services.android_worker_registry import (
        AndroidWorkerRegistryError,
        get_android_worker,
        worker_android_queue,
    )
    from app.services.device_resolution import DeviceResolutionError, resolve_device_async

    device = await resolve_device_async(
        db,
        device_id=device_id,
        serial=device_serial,
        require_claimed=True,
    )
    worker_id = (device.worker_id or "").strip()
    try:
        worker_info = await get_android_worker(worker_id)
    except AndroidWorkerRegistryError as exc:
        raise DeviceResolutionError("worker_registry_unavailable", str(exc)) from exc
    if not worker_info:
        raise DeviceResolutionError(
            "worker_offline",
            f"设备 {device.serial} 所属节点 '{worker_id}' 当前离线，无法执行",
        )
    meta: dict[str, Any] = {
        "_expected_worker_id": worker_id,
        "device_id": int(device.id),
        "device_serial": str(device.serial),
    }
    if worker_info.get("instance_generation") is not None:
        meta["_expected_generation"] = int(worker_info["instance_generation"])
    return worker_android_queue(worker_id), meta


def _mobile_client_route(case: Any, client_id: str, target: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    # 设备仍归桌面端。数据准备与按行编排交给通用 Worker，不能把占位符原样交给设备。
    if getattr(case, "dataset_id", None) is not None:
        return DEFAULT_EXECUTION_QUEUE, {**target, "execution_target": "client"}
    return f"client:{client_id}", target


async def resolve_android_case_dispatch_target(
    db: Any,
    case: Any,
    extra_vars: dict[str, Any] | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Determine ``(queue_override, dispatch_vars_patch)`` before creating an Android or client iOS TestRun."""
    case_type = getattr(case, "case_type", None)
    case_type_val = str(getattr(case_type, "value", case_type or ""))
    cfg = getattr(case, "config", None) or {}
    merged_extra = extra_vars or {}

    if case_type_val == CaseType.ios.value:
        ios_dev_id = merged_extra.get("ios_device_id") or cfg.get("ios_device_id") or cfg.get("device_id")
        ios_udid = merged_extra.get("device_udid") or cfg.get("udid") or merged_extra.get("udid")
        if (ios_dev_id is not None or ios_udid) and callable(getattr(db, "execute", None)):
            from app.models.desktop_client import ClientNode, ClientNodeStatus
            from app.models.ios import IosDevice
            from app.services.device_resolution import DeviceResolutionError

            ios_dev: IosDevice | None = None
            if ios_dev_id is not None:
                ios_dev = await db.get(IosDevice, int(ios_dev_id))
            elif ios_udid:
                ios_dev = (
                    await db.execute(select(IosDevice).where(IosDevice.udid == str(ios_udid)).limit(1))
                ).scalar_one_or_none()
            appium_url = str(getattr(ios_dev, "appium_server_url", "") or "")
            if ios_dev is not None and appium_url.startswith("client://"):
                client_id = appium_url[len("client://") :].split("/", 1)[0].strip()
                node = (
                    await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))
                ).scalar_one_or_none()
                if node is None or node.status != ClientNodeStatus.online.value:
                    raise DeviceResolutionError(
                        "worker_offline",
                        f"iOS 设备 {ios_dev.udid} 所属桌面端 '{client_id}' 当前离线，无法执行",
                    )
                return _mobile_client_route(
                    case,
                    client_id,
                    {
                        "_target_client_id": client_id,
                        "connection_mode": "client_owned",
                        "platform": "ios",
                        "ios_device_id": int(ios_dev.id),
                        "device_serial": str(ios_dev.udid),
                        "wda_local_port": int(ios_dev.wda_local_port or 8100),
                    },
                )
        return None, {}

    if case_type_val != CaseType.android.value:
        return None, {}
    is_matrix_parent = bool(
        cfg.get("device_matrix")
        and not cfg.get("_device_matrix_variant")
        and not merged_extra.get("_device_matrix_variant")
        and not merged_extra.get("device_id")
        and not merged_extra.get("device_serial")
    )
    if is_matrix_parent:
        if settings.ANDROID_MULTI_NODE_ENABLED:
            return DEFAULT_EXECUTION_QUEUE, {}
        return None, {}

    from app.services.device_resolution import DeviceResolutionError, extract_target_device_spec

    target_id, target_serial = extract_target_device_spec(cfg, merged_extra)
    if not settings.ANDROID_MULTI_NODE_ENABLED and target_id is None and not target_serial:
        return None, {}
    queue, meta = await resolve_android_device_dispatch(
        db,
        device_id=target_id,
        device_serial=target_serial,
    )
    if queue.startswith("client:"):
        incompat_reason = android_case_client_incompatibility_reason(case, merged_extra)
        if incompat_reason:
            raise DeviceResolutionError("client_android_unsupported", incompat_reason)
        return _mobile_client_route(case, queue.removeprefix("client:"), meta)
    if not settings.ANDROID_MULTI_NODE_ENABLED:
        return None, {}
    return queue, meta


_LOCAL_ANDROID_UNSUPPORTED_ACTIONS = frozenset(
    {"click_image", "assert_image", "assert_visual_element", "extract_by_ocr"}
)


def android_start_step(cfg: dict[str, Any], extra_vars: dict[str, Any] | None) -> int:
    """续跑起点从 0 计数。错误的输入绝不能退化成从头重跑。"""
    raw = (extra_vars or {}).get("start_step_index")
    if raw is None:
        raw = cfg.get("start_step_index")
    if raw is None:
        return 0
    if isinstance(raw, str) and raw.strip().isascii() and raw.strip().isdigit() and len(raw.strip()) <= 10:
        raw = int(raw)
    if type(raw) is not int or not 0 <= raw < len(cfg.get("steps") or []):
        raise ValueError("start_step_index 必须是用例范围内从 0 开始的整数，已停止执行")
    return raw


def android_case_client_incompatibility_reason(case: Any, extra_vars: dict[str, Any] | None = None) -> str | None:
    """Return a Chinese reason string when an Android case cannot execute on desktop USB client."""
    cfg = getattr(case, "config", None) or {}
    if not isinstance(cfg, dict) or "steps" not in cfg:
        return "Python 脚本模式 Android 用例暂不支持桌面端直连设备执行，请改用低代码步骤或服务端 Worker"
    if cfg.get("apk_id") is not None or cfg.get("apk_object_name") or cfg.get("install_apk"):
        return "桌面直连尚不支持安装和校验指定 APK，请使用接入服务端 Worker 的设备"
    try:
        start = android_start_step(cfg, extra_vars)
    except ValueError as exc:
        return str(exc)
    for idx, step in enumerate(cfg.get("steps") or [], start=1):
        if idx <= start:
            continue
        if not isinstance(step, dict):
            continue
        raw_params = step.get("params")
        params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
        if bool(step.get("disabled")) or bool(params.get("disabled")):
            continue
        action = str(step.get("action") or "").strip().lower()
        if action in _LOCAL_ANDROID_UNSUPPORTED_ACTIONS:
            return f"步骤 {idx} 动作 {action} 暂不支持桌面端本地执行，请改用服务端 Worker"
        has_fallback_locator = any(
            params.get(k) for k in ("resourceId", "resource_id", "text", "contentDesc", "content_desc")
        ) or (params.get("x") is not None and params.get("y") is not None)
        if params.get("xpath") and not has_fallback_locator:
            return f"步骤 {idx} 仅配置了 xpath 定位，桌面端本地引擎暂不支持 xpath，请补充 text/resourceId/contentDesc 或改用服务端 Worker"
    return None


_LOCAL_WEB_UNSUPPORTED_ACTIONS = frozenset(
    {"visual_assert", "assert_visual_element", "upload", "download", "save_storage_state", "page_object"}
)


def web_case_client_incompatibility_reason(case: Any) -> str | None:
    """Return a Chinese reason string when a Web case must execute on server instead of client."""
    cfg = getattr(case, "config", None) or {}
    if not isinstance(cfg, dict) or "steps" not in cfg:
        return "Python 脚本模式 Web 用例由服务端执行"
    browser = str(cfg.get("browser") or "chromium").strip().lower()
    if browser != "chromium":
        return f"本地客户端仅内置 Chromium，{browser} 由服务端执行"
    if cfg.get("browser_matrix") is not None:
        return "浏览器矩阵用例由服务端执行"
    if getattr(case, "dataset_id", None) is not None or cfg.get("parameterized_matrix") or cfg.get("dataset_id"):
        return "参数化数据集矩阵用例由服务端执行"
    if cfg.get("save_storage_state"):
        return "保存登录态需服务端执行"
    for step in cfg.get("steps") or []:
        if not isinstance(step, dict):
            continue
        action = str(step.get("action") or "").strip()
        if action in _LOCAL_WEB_UNSUPPORTED_ACTIONS:
            return f"步骤动作 {action} 需服务端资源支持"
    return None


async def resolve_web_case_dispatch_target(
    db: Any,
    case: Any,
    *,
    execution_target: str | None = None,
    preferred_client_id: str | None = None,
    owner_id: int | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Resolve whether a Web case runs on desktop client or server Celery worker."""
    if execution_target is None and not (preferred_client_id or "").strip():
        return None, {}
    target = (execution_target or "auto").strip().lower()
    if target == "server":
        return None, {"execution_target": "server"}

    incompat_reason = web_case_client_incompatibility_reason(case)
    if incompat_reason:
        if target == "client":
            from app.services.device_resolution import DeviceResolutionError

            raise DeviceResolutionError("client_web_unsupported", incompat_reason)
        return None, {"execution_target": "server", "fallback_reason": incompat_reason}

    if not callable(getattr(db, "execute", None)):
        return None, {"execution_target": "server", "fallback_reason": "服务端调度上下文不可用"}

    from app.models.desktop_client import ClientNode, ClientNodeStatus

    node: ClientNode | None = None
    client_id = (preferred_client_id or "").strip()
    if client_id:
        node = (await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))).scalar_one_or_none()
    elif owner_id is not None:
        node = (
            await db.execute(
                select(ClientNode)
                .where(ClientNode.owner_id == owner_id, ClientNode.status == ClientNodeStatus.online.value)
                .order_by(ClientNode.last_heartbeat_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    unavailable_reason: str | None = None
    if node is None or node.status != ClientNodeStatus.online.value:
        unavailable_reason = "桌面客户端当前离线，已切换回服务端执行"
    elif "web_playwright" not in list(node.capabilities or []):
        unavailable_reason = "桌面端未检测到本地 Playwright Chromium，已切换回服务端执行"

    if unavailable_reason:
        if target == "client":
            from app.services.device_resolution import DeviceResolutionError

            raise DeviceResolutionError("worker_offline", unavailable_reason)
        return None, {"execution_target": "server", "fallback_reason": unavailable_reason}

    assert node is not None
    return f"client:{node.client_id}", {
        "_target_client_id": node.client_id,
        "platform": "web",
        "execution_target": "client",
    }


def enqueue_task(task: Any, args: tuple[Any, ...], queue: str) -> None:
    """Publish a task using the default compatibility path or an explicit queue."""
    if queue.strip().startswith("client:"):
        raise ValueError("client: 是桌面派发地址，不能用作 Celery 队列")
    if queue == DEFAULT_EXECUTION_QUEUE:
        task.delay(*args)
    else:
        task.apply_async(args=args, queue=queue)


async def resolve_suite_execution_queue(db: Any, suite: TestSuite) -> str:
    """Route homogeneous device suites to their dedicated Worker queue.

    Mixed suites stay on the default queue. The orchestrator runs local Web
    and protocol children inline and dispatches those on dedicated Workers.
    """

    case_ids = _json_ids(getattr(suite, "case_ids", None), key="case_id")
    if not case_ids:
        return DEFAULT_EXECUTION_QUEUE
    if not callable(getattr(db, "execute", None)):
        return DEFAULT_EXECUTION_QUEUE

    result = await db.execute(select(TestCase.case_type).where(TestCase.id.in_(case_ids)))
    case_types = list(result.scalars().all())
    queues = {execution_queue_for_case_type(case_type) for case_type in case_types}
    if case_types and len(case_types) == len(case_ids) and len(queues) == 1:
        queue = queues.pop()
        if queue == ANDROID_EXECUTION_QUEUE and settings.ANDROID_MULTI_NODE_ENABLED:
            return DEFAULT_EXECUTION_QUEUE
        if queue != DEFAULT_EXECUTION_QUEUE:
            return queue
    return DEFAULT_EXECUTION_QUEUE


async def resolve_plan_execution_queue(db: Any, plan: TestPlan) -> str:
    """Use the Android queue when every suite in a plan is Android-only."""

    suite_ids = _json_ids(getattr(plan, "suite_ids", None), key="suite_id")
    if not suite_ids:
        return DEFAULT_EXECUTION_QUEUE
    if not callable(getattr(db, "execute", None)):
        return DEFAULT_EXECUTION_QUEUE

    result = await db.execute(select(TestSuite).where(TestSuite.id.in_(suite_ids)))
    suites = list(result.scalars().all())
    if len(suites) != len(suite_ids):
        return DEFAULT_EXECUTION_QUEUE

    queues = [await resolve_suite_execution_queue(db, suite) for suite in suites]
    if queues and len(set(queues)) == 1 and queues[0] != DEFAULT_EXECUTION_QUEUE:
        return queues[0]
    return DEFAULT_EXECUTION_QUEUE


def _json_ids(items: Any, *, key: str) -> list[int]:
    if not isinstance(items, Iterable) or isinstance(items, (str, bytes, dict)):
        return []

    ids: list[int] = []
    for item in items:
        raw_id = item.get(key) if isinstance(item, dict) else item
        if not isinstance(raw_id, (int, str)):
            continue
        try:
            item_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if item_id > 0:
            ids.append(item_id)
    return ids
