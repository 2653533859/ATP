"""Unified, safe diagnostics for remote infrastructure and execution workers."""

from __future__ import annotations

import asyncio
import shutil
from datetime import datetime, timezone
from time import perf_counter
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_engineer
from app.api.v1.health import _probe_minio, _probe_postgres, _probe_redis
from app.core.config import settings
from app.core.database import get_db
from app.models.desktop_client import ClientNode, ClientNodeStatus
from app.models.performance_node import PerformanceNode
from app.schemas.remote_toolbox import (
    RemoteToolboxCheck,
    RemoteToolboxOverview,
    RemoteToolboxResource,
)
from app.services.android_worker_registry import AndroidWorkerRegistryError, list_android_workers
from app.services.performance_node import effective_node_status
from app.services.web_recording_transport import WebRecordingTransportError, list_recording_workers

router = APIRouter(prefix="/remote-toolbox", tags=["远程工具箱"])


def _message(code: str) -> str:
    return {
        "ok": "连接正常",
        "timeout": "连接超时",
        "unreachable": "服务不可达",
        "bucket_missing": "MinIO 存储桶不存在",
        "online": "存在可用节点",
        "local_mode": "Web 录制使用本地模式",
        "no_worker": "没有在线 Worker",
        "adb_ready": "ADB 能力已注册",
        "adb_capability_missing": "在线 Worker 未声明 ADB 能力",
        "registry_unreachable": "Worker 注册中心不可用",
        "no_node": "没有注册性能节点",
        "no_online_node": "没有在线性能节点",
        "database_unreachable": "性能节点数据不可读取",
    }.get(code, "检查未通过")


def _check(
    *,
    key: str,
    category: str,
    status: str,
    code: str,
    started: float,
    resources: list[RemoteToolboxResource] | None = None,
) -> RemoteToolboxCheck:
    return RemoteToolboxCheck(
        key=key,
        category=category,
        status=status,
        code=code,
        latency_ms=round((perf_counter() - started) * 1000, 1),
        resources=resources or [],
    )


def _dependency_check(key: str, item: Any) -> RemoteToolboxCheck:
    code = str(item.code)
    return RemoteToolboxCheck(
        key=key,
        category="infrastructure",
        status="ok" if item.status == "ok" else "error",
        code=code,
        latency_ms=float(item.latency_ms),
        resources=[
            RemoteToolboxResource(
                id=key,
                name=key,
                status="ok" if item.status == "ok" else "error",
                summary=_message(code),
            )
        ],
    )


def _safe_performance_capabilities(value: Any) -> dict[str, list[str]]:
    """Keep the diagnostics contract limited to non-sensitive executor names."""

    if not isinstance(value, dict):
        return {}
    raw_executors = value.get("executors")
    if not isinstance(raw_executors, (list, tuple, set)):
        return {}
    executors = [item.strip() for item in raw_executors if isinstance(item, str) and item.strip()]
    return {"executors": executors} if executors else {}


def _android_checks(workers: list[dict[str, Any]], started: float) -> list[RemoteToolboxCheck]:
    resources = [
        RemoteToolboxResource(
            id=str(worker.get("worker_id") or "unknown"),
            name=str(worker.get("worker_id") or "Android Worker"),
            status="ok",
            summary="在线",
            metadata={
                "queues": [str(item) for item in worker.get("queues", []) if item],
                "capabilities": [str(item) for item in worker.get("capabilities", []) if item],
            },
        )
        for worker in workers
    ]
    worker_status = "ok" if workers else "warning"
    worker_code = "online" if workers else "no_worker"
    adb_ready = any("adb" in {str(item).lower() for item in worker.get("capabilities", [])} for worker in workers)
    adb_status = "ok" if adb_ready else "warning"
    adb_code = "adb_ready" if adb_ready else "no_worker" if not workers else "adb_capability_missing"
    return [
        _check(
            key="android_worker",
            category="execution",
            status=worker_status,
            code=worker_code,
            started=started,
            resources=resources,
        ),
        _check(
            key="adb",
            category="execution",
            status=adb_status,
            code=adb_code,
            started=started,
            resources=resources if adb_ready else [],
        ),
    ]


async def _load_android_checks() -> list[RemoteToolboxCheck]:
    started = perf_counter()
    if settings.ATP_LOCAL_MODE:
        adb_path = await asyncio.to_thread(shutil.which, "adb")
        adb_ready = bool(adb_path)
        return [
            _check(
                key="android_worker",
                category="execution",
                status="ok",
                code="local_mode",
                started=started,
            ),
            _check(
                key="adb",
                category="execution",
                status="ok" if adb_ready else "warning",
                code="adb_ready" if adb_ready else "adb_capability_missing",
                started=started,
            ),
        ]
    try:
        workers = await list_android_workers()
    except AndroidWorkerRegistryError:
        return [
            _check(
                key="android_worker",
                category="execution",
                status="error",
                code="registry_unreachable",
                started=started,
            ),
            _check(
                key="adb",
                category="execution",
                status="error",
                code="registry_unreachable",
                started=started,
            ),
        ]
    return _android_checks(workers, started)


async def _load_desktop_client_workers(db: AsyncSession) -> list[dict[str, Any]]:
    """Return online ATP-Desktop client nodes formatted safely for execution diagnostics."""
    if not callable(getattr(db, "execute", None)):
        return []
    try:
        rows = (
            (
                await db.execute(
                    select(ClientNode)
                    .where(ClientNode.status == ClientNodeStatus.online.value)
                    .order_by(ClientNode.last_heartbeat_at.desc())
                )
            )
            .scalars()
            .all()
        )
    except Exception:
        return []
    desktop_workers: list[dict[str, Any]] = []
    for node in rows:
        caps = [str(item).strip() for item in (node.capabilities or []) if isinstance(item, str) and item.strip()]
        if "android" not in {c.lower() for c in caps}:
            caps.insert(0, "android")
        desktop_workers.append(
            {
                "worker_id": str(node.client_id),
                "queues": [f"desktop:{node.platform or 'client'}"],
                "capabilities": caps,
            }
        )
    return desktop_workers


def _merge_desktop_android_checks(
    android_checks: list[RemoteToolboxCheck],
    desktop_workers: list[dict[str, Any]],
    started: float,
) -> list[RemoteToolboxCheck]:
    if not desktop_workers:
        return android_checks
    by_key = {item.key: item for item in android_checks}
    worker_check = by_key.get("android_worker")
    adb_check = by_key.get("adb")
    desktop_resources = _android_checks(desktop_workers, started)[0].resources
    existing_resources = list(worker_check.resources) if worker_check else []
    existing_ids = {res.id for res in existing_resources}
    merged_resources = existing_resources + [res for res in desktop_resources if res.id not in existing_ids]

    desktop_adb_ready = any(
        "adb" in {cap.lower() for cap in (worker.get("capabilities") or [])} for worker in desktop_workers
    )
    existing_adb_ready = bool(adb_check and adb_check.status == "ok")
    adb_ready = existing_adb_ready or desktop_adb_ready
    adb_resources = list(adb_check.resources) if existing_adb_ready and adb_check else []
    adb_ids = {res.id for res in adb_resources}
    if desktop_adb_ready:
        adb_resources.extend(
            res
            for res in desktop_resources
            if res.id not in adb_ids and "adb" in {str(c).lower() for c in res.metadata.get("capabilities", [])}
        )

    return [
        RemoteToolboxCheck(
            key="android_worker",
            category="execution",
            status="ok",
            code="online",
            latency_ms=worker_check.latency_ms if worker_check else 0.0,
            resources=merged_resources,
        ),
        RemoteToolboxCheck(
            key="adb",
            category="execution",
            status="ok" if adb_ready else "warning",
            code="adb_ready" if adb_ready else "adb_capability_missing",
            latency_ms=adb_check.latency_ms if adb_check else 0.0,
            resources=adb_resources if adb_ready else [],
        ),
    ]


def _merge_desktop_web_check(
    web_check: RemoteToolboxCheck,
    desktop_workers: list[dict[str, Any]],
) -> RemoteToolboxCheck:
    """Include online desktop nodes declaring ``web_playwright`` inside the ``web_worker`` diagnostic."""
    web_desktop_resources = [
        RemoteToolboxResource(
            id=str(worker.get("worker_id") or "desktop"),
            name=f"{worker.get('worker_id')} (桌面端本地 Chromium)",
            status="ok",
            summary="本地录制/回放就绪",
            metadata={
                "queues": [str(q) for q in (worker.get("queues") or [])],
                "capabilities": [str(c) for c in (worker.get("capabilities") or [])],
            },
        )
        for worker in desktop_workers
        if "web_playwright" in {str(c).lower() for c in (worker.get("capabilities") or [])}
    ]
    if not web_desktop_resources:
        return web_check
    existing_ids = {res.id for res in web_desktop_resources}
    merged = web_desktop_resources + [res for res in web_check.resources if res.id not in existing_ids]
    return RemoteToolboxCheck(
        key="web_worker",
        category="execution",
        status="ok",
        code="online",
        latency_ms=web_check.latency_ms,
        resources=merged,
    )


async def _load_web_check() -> RemoteToolboxCheck:
    started = perf_counter()
    if settings.ATP_LOCAL_MODE or settings.WEB_RECORDER_MODE.strip().lower() != "worker":
        return _check(
            key="web_worker",
            category="execution",
            status="ok",
            code="local_mode",
            started=started,
        )
    try:
        workers = await list_recording_workers()
    except WebRecordingTransportError:
        return _check(
            key="web_worker",
            category="execution",
            status="error",
            code="registry_unreachable",
            started=started,
        )
    resources: list[RemoteToolboxResource] = []
    available = 0
    for worker in workers:
        try:
            active = max(0, int(worker.get("active_sessions", 0)))
            capacity = max(1, int(worker.get("capacity", 1)))
        except (TypeError, ValueError):
            active, capacity = 0, 1
        is_available = active < capacity
        available += int(is_available)
        resources.append(
            RemoteToolboxResource(
                id=str(worker.get("worker_id") or "unknown"),
                name=str(worker.get("worker_id") or "Web Worker"),
                status="ok" if is_available else "warning",
                summary=f"可用 {max(0, capacity - active)}/{capacity}",
                metadata={"active_sessions": active, "capacity": capacity},
            )
        )
    code = "online" if available else "no_worker"
    return _check(
        key="web_worker",
        category="execution",
        status="ok" if available else "warning",
        code=code,
        started=started,
        resources=resources,
    )


async def _load_performance_check(db: AsyncSession) -> RemoteToolboxCheck:
    started = perf_counter()
    if settings.ATP_LOCAL_MODE:
        return _check(
            key="performance_node",
            category="execution",
            status="ok",
            code="local_mode",
            started=started,
        )
    try:
        result = await db.execute(select(PerformanceNode).order_by(PerformanceNode.name.asc()))
        nodes = result.scalars().all()
    except Exception:
        return _check(
            key="performance_node",
            category="execution",
            status="error",
            code="database_unreachable",
            started=started,
        )
    resources = [
        RemoteToolboxResource(
            id=str(node.node_id),
            name=node.name,
            status="ok" if effective_node_status(node) == "online" else "warning",
            summary=effective_node_status(node),
            metadata={
                "queue_name": node.queue_name,
                "capabilities": _safe_performance_capabilities(node.capabilities),
                "last_heartbeat_at": node.last_heartbeat_at.isoformat() if node.last_heartbeat_at else None,
            },
        )
        for node in nodes
    ]
    online = sum(1 for item in resources if item.status == "ok")
    code = "online" if online else "no_node" if not resources else "no_online_node"
    return _check(
        key="performance_node",
        category="execution",
        status="ok" if online else "warning",
        code=code,
        started=started,
        resources=resources,
    )


@router.get("/overview", response_model=RemoteToolboxOverview)
async def get_remote_toolbox_overview(
    db: AsyncSession = Depends(get_db),
    _engineer=Depends(require_engineer),
) -> RemoteToolboxOverview:
    if settings.ATP_LOCAL_MODE:
        started = perf_counter()

        async def _probe_local_storage() -> RemoteToolboxCheck:
            s = perf_counter()
            try:
                from app.core.local_object_store import ensure_store

                await asyncio.to_thread(ensure_store)
                return _check(
                    key="minio",
                    category="infrastructure",
                    status="ok",
                    code="ok",
                    started=s,
                    resources=[
                        RemoteToolboxResource(
                            id="minio",
                            name="minio",
                            status="ok",
                            summary=_message("ok"),
                        )
                    ],
                )
            except Exception:
                return _check(
                    key="minio",
                    category="infrastructure",
                    status="error",
                    code="unreachable",
                    started=s,
                    resources=[
                        RemoteToolboxResource(
                            id="minio",
                            name="minio",
                            status="error",
                            summary=_message("unreachable"),
                        )
                    ],
                )

        postgres, minio_check, android_checks, web_check, performance_check = await asyncio.gather(
            _probe_postgres(),
            _probe_local_storage(),
            _load_android_checks(),
            _load_web_check(),
            _load_performance_check(db),
        )
        redis_check = _check(
            key="redis",
            category="infrastructure",
            status="ok",
            code="local_mode",
            started=started,
            resources=[
                RemoteToolboxResource(
                    id="redis",
                    name="redis",
                    status="ok",
                    summary=_message("local_mode"),
                )
            ],
        )
        checks = [
            _dependency_check("postgres", postgres),
            redis_check,
            minio_check,
            *android_checks,
            web_check,
            performance_check,
        ]
    else:
        postgres, redis, minio, android_checks, desktop_workers, web_check, performance_check = await asyncio.gather(
            _probe_postgres(),
            _probe_redis(),
            _probe_minio(),
            _load_android_checks(),
            _load_desktop_client_workers(db),
            _load_web_check(),
            _load_performance_check(db),
        )
        android_checks = _merge_desktop_android_checks(android_checks, desktop_workers, perf_counter())
        web_check = _merge_desktop_web_check(web_check, desktop_workers)
        checks = [
            _dependency_check("postgres", postgres),
            _dependency_check("redis", redis),
            _dependency_check("minio", minio),
            *android_checks,
            web_check,
            performance_check,
        ]
    checked_at = datetime.now(timezone.utc)
    if any(item.status == "error" for item in checks):
        overall = "error"
    elif any(item.status == "warning" for item in checks):
        overall = "degraded"
    else:
        overall = "ok"
    return RemoteToolboxOverview(status=overall, checked_at=checked_at, checks=checks)
