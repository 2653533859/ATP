"""Android 低代码设备矩阵：匹配设备、创建子运行、按节点派发和汇总。"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.case import RunStatus, TestCase, TestRun
from app.models.device import Device
from app.services.device_compatibility import DeviceCompatibilityError, build_android_device_matrix
from app.services.device_resolution import DeviceResolutionError
from app.services.web_run_control import is_cancel_requested


def is_matrix_parent(cfg: dict, extra_vars: dict) -> bool:
    return bool(
        cfg.get("device_matrix")
        and not cfg.get("_device_matrix_variant")
        and not (extra_vars or {}).get("_device_matrix_variant")
        and not (extra_vars or {}).get("device_id")
        and not (extra_vars or {}).get("device_serial")
    )


@dataclass(frozen=True)
class _VariantTarget:
    kind: Literal["local", "client", "worker", "unavailable"]
    meta: dict[str, Any]
    queue: str | None = None
    error: str | None = None


async def _resolve_android_device_matrix(db: AsyncSession, requested: list) -> tuple[list[dict], set[int]]:
    # Validate limits and normalize IDs and serials before querying registered devices.
    entries = build_android_device_matrix(requested)
    device_ids = [entry["device_id"] for entry in entries if "device_id" in entry]
    serials = [entry["serial"] for entry in entries if "device_id" not in entry]
    conds = []
    if device_ids:
        conds.append(Device.id.in_(device_ids))
    if serials:
        conds.append(Device.serial.in_(serials))
    if not conds:
        raise DeviceCompatibilityError("设备未注册或不在当前设备池")
    where_clause = conds[0] if len(conds) == 1 else or_(*conds)
    result = await db.execute(select(Device).where(where_clause))
    matched_devices = result.scalars().all()
    if not matched_devices:
        raise DeviceCompatibilityError("设备未注册或不在当前设备池")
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
    client_ids = {item.id for item in matched_devices if getattr(item, "connection_mode", None) == "client_owned"}
    return build_android_device_matrix(entries, available_devices=available), client_ids


async def _resolve_targets(db: AsyncSession, variants: list[dict], client_ids: set[int]) -> list[_VariantTarget]:
    from app.services.execution_routing import resolve_android_device_dispatch

    targets: list[_VariantTarget] = []
    for variant in variants:
        client_owned = variant.get("device_id") in client_ids
        if not client_owned and not settings.ANDROID_MULTI_NODE_ENABLED:
            targets.append(_VariantTarget("local", {}))
            continue
        try:
            queue, meta = await resolve_android_device_dispatch(
                db,
                device_id=variant.get("device_id"),
                device_serial=variant.get("serial"),
            )
        except DeviceResolutionError as exc:
            targets.append(_VariantTarget("unavailable", {}, error=f"{exc.code}: {exc.message}"))
            continue
        if queue.startswith("client:"):
            targets.append(_VariantTarget("client", meta))
        elif client_owned:
            targets.append(_VariantTarget("unavailable", {}, error="桌面设备归属已变更，已停止派发"))
        else:
            targets.append(_VariantTarget("worker", meta, queue=queue))
    return targets


async def run_device_matrix(
    db: AsyncSession,
    parent_run: TestRun,
    case: TestCase,
    extra_vars: dict,
    *,
    run_variant: Callable[..., Awaitable[dict[str, Any]]],
    publish: Callable[[int, dict], Awaitable[None]],
) -> None:
    """Run one isolated child per compatible registered device and aggregate results."""
    config = case.config or {}
    requested = config.get("device_matrix") or []
    try:
        variants, client_ids = await _resolve_android_device_matrix(db, requested)
        targets = await _resolve_targets(db, variants, client_ids)
        if any(item.kind == "client" for item in targets):
            from app.services.execution_routing import android_case_client_incompatibility_reason

            if reason := android_case_client_incompatibility_reason(case, extra_vars):
                raise DeviceCompatibilityError(reason)
    except DeviceCompatibilityError as exc:
        parent_run.status = RunStatus.error
        parent_run.error_message = str(exc)
        parent_run.result_summary = {**(parent_run.result_summary or {}), "device_matrix_error": str(exc)}
        await db.commit()
        await publish(parent_run.id, {"type": "completed", "run_id": parent_run.id, "status": "error"})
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
    # 同一批子运行和父运行状态共同提交，避免中途失败留下部分待执行的子运行。
    children = []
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
        children.append(child)
    await db.commit()
    await publish(parent_run.id, {"type": "run_status", "run_id": parent_run.id, "status": "running"})
    semaphore = asyncio.Semaphore(max(1, int(settings.MATRIX_MAX_CONCURRENCY)))

    async def run_local(child_id: int, index: int, variant: dict) -> dict[str, Any]:
        async with semaphore:
            return await run_variant(
                child_id=child_id,
                case_id=case.id,
                module_id=getattr(case, "module_id", None),
                base_config=config,
                extra_vars=extra_vars,
                index=index,
                variant=variant,
                owner_id=parent_run.triggered_by,
            )

    # 本地变体各自新建会话。远程派发和轮询串行使用父会话，不在多个协程间共享它。
    local = []
    remote = []
    for index, (child, target) in enumerate(zip(children, targets, strict=True)):
        variant = variants[index]
        if target.kind == "local":
            local.append(run_local(child.id, index, variant))
        else:
            remote.append((child.id, index, variant, target))
    remote_results, local_results = await asyncio.gather(
        _dispatch_remote_children(db, parent_run=parent_run, case=case, extra_vars=extra_vars, child_specs=remote),
        asyncio.gather(*local),
    )
    matrix_results = sorted([*remote_results, *local_results], key=lambda item: item["index"])

    counts = {"passed": 0, "failed": 0, "error": 0, "cancelled": 0, "skipped": 0}
    for item in matrix_results:
        status_value = item["status"]
        counts[status_value if status_value in counts else "error"] += 1

    if counts["cancelled"]:
        parent_run.status = RunStatus.cancelled
        parent_run.error_message = parent_run.error_message or "用户取消执行"
    elif counts["skipped"] == len(matrix_results):
        parent_run.status = RunStatus.skipped
        parent_run.error_message = "全部设备执行已跳过"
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
        "device_matrix_skipped": counts["skipped"],
        "device_matrix_results": matrix_results,
    }
    await db.commit()
    await publish(
        parent_run.id,
        {"type": "completed", "run_id": parent_run.id, "status": parent_run.status.value},
    )


async def _dispatch_remote_children(
    db: AsyncSession,
    *,
    parent_run: TestRun,
    case: TestCase,
    extra_vars: dict,
    child_specs: list[tuple[int, int, dict[str, Any], _VariantTarget]],
) -> list[dict[str, Any]]:
    """根据设备归属选择唯一派发路径，保留原序号并汇总终态。"""
    if not child_specs:
        return []
    from app.services.execution_routing import enqueue_case_run
    from app.services.mobile_case_dispatch import dispatch_mobile_child
    from app.worker.tasks import run_test_case

    pending: dict[int, dict[str, Any]] = {}
    results = []

    desktop_jobs: dict[int, int] = {}
    for child_id, index, variant, target in child_specs:
        result = {
            "run_id": child_id,
            "index": index,
            "serial": variant.get("serial"),
            "device_id": variant.get("device_id"),
            "status": RunStatus.error.value,
            "duration_ms": None,
            "error": None,
        }
        results.append(result)
        child = await db.get(TestRun, child_id)
        if child is None:
            result["error"] = "设备矩阵子运行不存在"
            continue

        if child.status != RunStatus.pending:
            result.update(status=RunStatus(child.status).value, error=child.error_message)
            continue
        if target.error:
            child.status = RunStatus.error
            child.error_message = target.error
            await db.commit()
            result["error"] = target.error
            continue

        worker_meta = target.meta
        child_vars = {
            **(extra_vars or {}),
            **worker_meta,
            "_device_matrix_variant": True,
            "device_id": worker_meta.get("device_id") or variant.get("device_id"),
            "device_serial": worker_meta.get("device_serial") or variant.get("serial"),
        }
        try:
            if target.kind == "client":
                job = await dispatch_mobile_child(db, child, case, worker_meta, child_vars)
                desktop_jobs[child_id] = job.id
            elif target.kind == "worker" and target.queue:
                enqueue_case_run(
                    run_test_case,
                    child_id,
                    child_vars,
                    parent_run.trace_id,
                    getattr(case, "case_type", "android"),
                    queue_override=target.queue,
                )
            else:
                raise ValueError("未找到设备矩阵的派发目标")
        except Exception as exc:
            err_text = f"入队设备矩阵子任务失败: {exc}"[:500]
            child.status = RunStatus.error
            child.error_message = err_text
            await db.commit()
            result["error"] = err_text
            continue
        pending[child_id] = result

    terminal = {
        RunStatus.passed,
        RunStatus.failed,
        RunStatus.error,
        RunStatus.skipped,
        RunStatus.cancelled,
    }
    deadline = asyncio.get_running_loop().time() + max(1, int(settings.SUITE_CHILD_TASK_TIMEOUT_SECONDS))
    cancel_sent: set[int] = set()

    async def stop_child(cid: int) -> None:
        if cid in cancel_sent:
            return
        if cid in desktop_jobs:
            from app.services.desktop_dispatch import request_cancel_dispatch_job

            await request_cancel_dispatch_job(db, desktop_jobs[cid])
        else:
            from app.services.web_run_control import request_cancel

            await asyncio.to_thread(request_cancel, cid)
        cancel_sent.add(cid)

    cancelled = False
    while pending and asyncio.get_running_loop().time() < deadline:
        cancelled = cancelled or await asyncio.to_thread(is_cancel_requested, parent_run.id)
        if cancelled:
            for cid in pending:
                try:
                    await stop_child(cid)
                except Exception:
                    # 请求未送达时保留在 pending，下次轮询继续取消。
                    continue
        await asyncio.sleep(0.2)
        for cid in list(pending):
            child = await db.get(TestRun, cid)
            if child is not None:
                await db.refresh(child)
                if child.status in terminal:
                    pending.pop(cid).update(
                        status=RunStatus(child.status).value,
                        duration_ms=child.duration_ms,
                        error=child.error_message,
                    )

    for cid, result in pending.items():
        child = await db.get(TestRun, cid)
        if child is not None and cid not in desktop_jobs and not cancelled:
            from app.services.worker_child_control import timeout_worker_child

            await timeout_worker_child(db, child, "专用 Worker 执行矩阵子任务超时")
            result.update(
                status=RunStatus(child.status).value, error=child.error_message, duration_ms=child.duration_ms
            )
            continue
        target_name = "桌面客户端" if cid in desktop_jobs else "专用 Worker"
        reason = "用户取消执行" if cancelled else f"{target_name} 执行矩阵子任务超时，请检查目标节点是否在线"
        try:
            await stop_child(cid)
        except Exception:
            reason += "，停止信号未送达"
        if child is not None:
            await db.refresh(child)
            if child.status in {RunStatus.passed, RunStatus.failed, RunStatus.skipped, RunStatus.error}:
                result.update(
                    status=RunStatus(child.status).value, error=child.error_message, duration_ms=child.duration_ms
                )
                continue
            child.status = RunStatus.cancelled if cancelled else RunStatus.error
            child.error_message = reason
            await db.commit()
            result["status"] = child.status.value
        result["error"] = reason

    return results
