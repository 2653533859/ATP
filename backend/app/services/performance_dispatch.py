"""Reconcile durable, unstarted distributed runs after a worker or broker outage."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.models.execution_run_lease import ExecutionRunLease
from app.models.performance import PerformanceRun, PerformanceTest
from app.models.performance_node import PerformanceNode
from app.services.k8s_performance_operator import ensure_shard_job, persisted_shard_job
from app.services.performance_executor import node_supports_executor
from app.services.performance_node import effective_node_status, node_has_capacity

logger = logging.getLogger(__name__)


async def _route_ha(db: Any, parent: PerformanceRun, child: PerformanceRun, executor: str) -> str | None:
    available = list(parent.summary.get("standby_node_ids", []))
    for node_id in [child.performance_node_id, *available]:
        if node_id is None:
            continue
        node = await db.get(PerformanceNode, node_id, with_for_update=True)
        if node is None or effective_node_status(node) != "online" or not node_supports_executor(node, executor):
            continue
        if not await node_has_capacity(db, node, exclude_run_id=child.id):
            continue
        if node_id != child.performance_node_id:
            available.remove(node_id)
            parent.summary = {**parent.summary, "standby_node_ids": available}
            child.summary = {**child.summary, "shard_reassigned_from": child.performance_node_id}
            child.performance_node_id = node_id
        return node.queue_name
    return None


async def plan_dispatch(db: Any, parent_id: int) -> list[dict[str, Any]]:
    parent = await db.get(PerformanceRun, parent_id, with_for_update=True, populate_existing=True)
    if parent is None or parent.status not in {"pending", "running"}:
        return []
    mode = parent.summary.get("dispatch")
    if mode not in {"kubernetes", "ha"}:
        return []
    test = await db.get(PerformanceTest, parent.performance_test_id)
    if test is None:
        return []
    children = (
        (
            await db.execute(
                select(PerformanceRun)
                .where(PerformanceRun.parent_run_id == parent_id, PerformanceRun.status == "pending")
                .order_by(PerformanceRun.id)
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    pending = []
    for child in children:
        if await db.scalar(
            select(ExecutionRunLease.id).where(
                ExecutionRunLease.task_type == "performance",
                ExecutionRunLease.run_id == child.id,
            )
        ):
            continue
        entry: dict[str, Any] = {"id": child.id}
        if mode == "kubernetes":
            entry["job"] = persisted_shard_job(
                parent_id, child.id, child.summary["shard_index"], child.summary["shard_count"], test.executor
            )
        else:
            entry["queue"] = await _route_ha(db, parent, child, test.executor)
            entry["node"] = child.performance_node_id
        created = child.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        entry["expired"] = (datetime.now(timezone.utc) - created).total_seconds() > 300
        pending.append(entry)
    return pending


async def submit_pending(entry: dict[str, Any], task: Any) -> str | None:
    if entry["expired"]:
        return "压测节点或 Kubernetes Job 等待启动超过 5 分钟"
    try:
        if "job" in entry:
            if not await asyncio.to_thread(ensure_shard_job, entry["job"]):
                return "Kubernetes Job 已结束，分片未启动"
        elif entry["queue"]:
            await asyncio.to_thread(task.apply_async, args=(entry["id"], entry["node"]), queue=entry["queue"])
    except Exception:
        logger.exception("Will retry pending performance shard %s", entry["id"])
    return None
