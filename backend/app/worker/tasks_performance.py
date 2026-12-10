"""Celery tasks for HTTP performance testing."""

from __future__ import annotations

from datetime import datetime, timezone
import logging

import redis
from sqlalchemy import select, update

from app.core.config import settings
from app.core.encryption import decrypt
from app.models.bootstrap import load_all_models
from app.models.performance import PerformanceRun
from app.models.performance_node import PerformanceNode
from app.services.performance_control import clear_cancel_request, create_control_client, is_cancel_requested
from app.services.performance_options import ENVIRONMENT_SNAPSHOT_KEY
from app.services.performance_node import (
    PerformanceNodeConstraintError,
    effective_node_status,
    enqueue_performance_run,
    node_has_capacity,
    parse_egress_allowlist,
    validate_node_options,
    worker_node_id,
    worker_node_name,
    worker_node_queue,
)
from app.services.performance_executor import (
    configured_performance_executors,
    node_supports_executor,
    run_performance_executor,
)
from app.services.performance_sharding import aggregate_performance_summaries
from app.services.performance_notifications import build_performance_notification_summary
from app.services.performance_metric_boundary import build_metric_boundary
from app.services.execution_run_leases import ExecutionLeaseConflict, execution_run_lease
from app.services.performance_dataset import (
    PerformanceDatasetBindingError,
    load_dataset_rows,
    resolve_dataset_binding,
    serialize_dataset_rows,
)
from app.worker.async_runner import run_async
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)

load_all_models()


def _node_is_worker_managed(node: PerformanceNode) -> bool:
    labels = getattr(node, "labels", None)
    return isinstance(labels, dict) and labels.get("managed_by") == "worker_env"


async def _claim_performance_notification(db, run_id: int) -> bool:
    """原子占用通知资格。

    分片聚合会用新 dict 重写 run.summary，因此不能把已发送标记放在 summary 里；
    这里改存独立列，并用 ``UPDATE ... WHERE notified_at IS NULL`` 保证并发/重复调用
    只有一次能拿到 rowcount=1。
    """
    claimed = await db.execute(
        update(PerformanceRun)
        .where(PerformanceRun.id == run_id, PerformanceRun.notified_at.is_(None))
        .values(notified_at=datetime.now(timezone.utc))
    )
    if claimed.rowcount != 1:
        await db.rollback()
        return False
    await db.commit()
    return True


async def _release_performance_notification(db, run_id: int) -> None:
    """发送失败时释放占用，让后续重试仍有机会推送。"""
    await db.execute(update(PerformanceRun).where(PerformanceRun.id == run_id).values(notified_at=None))
    await db.commit()


async def _notify_performance_run(db, run, test, metric_samples: list[dict]) -> None:
    """Send performance notifications best-effort after the run is persisted."""

    run_id = getattr(run, "id", None)
    if run_id is None:
        return
    if not await _claim_performance_notification(db, run_id):
        return

    try:
        from app.services.notifier import send_notifications
        from app.services.performance_report import build_baseline_comparison, build_performance_gate

        baseline_regression = False
        baseline_run_id = getattr(test, "baseline_run_id", None)
        if baseline_run_id and baseline_run_id != run.id:
            baseline = await db.get(type(run), baseline_run_id)
            if baseline is not None:
                comparison = build_baseline_comparison(
                    baseline_run_id,
                    run.id,
                    baseline.summary,
                    run.summary,
                )
                baseline_regression = any(item.get("direction") == "regression" for item in comparison["metrics"])

        gate = build_performance_gate(run.status, run.summary)
        node_issue = bool(run.error_message and "节点" in run.error_message)
        resource_issue = any(bool(sample.get("errors")) for sample in metric_samples)
        notification = build_performance_notification_summary(
            test_name=getattr(test, "name", None) or f"Run #{run.id}",
            run_id=run.id,
            status=run.status,
            duration_ms=run.duration_ms,
            summary=run.summary,
            gate=gate,
            baseline_regression=baseline_regression,
            node_issue=node_issue,
            resource_issue=resource_issue,
        )
        await send_notifications(db, run.project_id, notification)
    except Exception:
        logger.exception("Failed to send performance notification for run %s", run_id)
        await _release_performance_notification(db, run_id)


async def _finish_and_notify_performance_run(db, run, test, *, status: str, error_message: str) -> None:
    """Persist an early terminal state and keep it on the same notification path as normal runs."""

    run.status = status
    run.error_message = error_message
    run.finished_at = datetime.now(timezone.utc)
    await db.commit()
    await _notify_performance_run(db, run, test, [])


async def _heartbeat_worker_node(db):
    """Register explicitly configured performance workers without touching generic workers."""
    if not settings.PERFORMANCE_NODE_ENABLED or not settings.PERFORMANCE_NODE_ID.strip():
        return None
    now = datetime.now(timezone.utc)
    executors = configured_performance_executors()
    result = await db.execute(select(PerformanceNode).where(PerformanceNode.node_id == worker_node_id()))
    node = result.scalar_one_or_none()
    if node is None:
        node = PerformanceNode(
            node_id=worker_node_id(),
            name=worker_node_name(),
            queue_name=worker_node_queue(),
            status="online",
            enabled=True,
            labels={"managed_by": "worker_env"},
            capabilities={"executors": executors},
            max_vus=settings.PERFORMANCE_NODE_MAX_VUS or None,
            max_concurrency=settings.PERFORMANCE_NODE_MAX_CONCURRENCY or None,
            egress_allowlist=parse_egress_allowlist(settings.PERFORMANCE_NODE_EGRESS_ALLOWLIST),
            last_heartbeat_at=now,
        )
        db.add(node)
    elif node.enabled:
        if _node_is_worker_managed(node):
            if node.status != "draining":
                node.status = "online"
            node.name = worker_node_name()
            node.queue_name = worker_node_queue()
            node.capabilities = {"executors": executors}
            node.max_vus = settings.PERFORMANCE_NODE_MAX_VUS or None
            node.max_concurrency = settings.PERFORMANCE_NODE_MAX_CONCURRENCY or None
            node.egress_allowlist = parse_egress_allowlist(settings.PERFORMANCE_NODE_EGRESS_ALLOWLIST)
            node.last_error = None
        elif node.queue_name != worker_node_queue():
            node.status = "offline"
            node.last_error = f"节点队列 {node.queue_name} 与 Worker 队列 {worker_node_queue()} 不一致"
        elif node.status != "draining":
            node.status = "online"
            node.last_error = None
        node.last_heartbeat_at = now
    else:
        node.status = "disabled"
    await db.flush()
    return node


async def _aggregate_sharded_run(db, parent_run_id: int) -> None:
    """Finalize a parent run once all node shards have reached a terminal state."""
    from app.models.performance import PerformanceRun, PerformanceRunStatus

    try:
        parent = await db.get(PerformanceRun, parent_run_id, with_for_update=True)
    except TypeError:
        parent = await db.get(PerformanceRun, parent_run_id)
    if parent is None:
        return
    result = await db.execute(
        select(PerformanceRun).where(PerformanceRun.parent_run_id == parent_run_id).with_for_update()
    )
    shards = result.scalars().all()
    terminal = {
        PerformanceRunStatus.success.value,
        PerformanceRunStatus.failed.value,
        PerformanceRunStatus.cancelled.value,
    }
    if not shards or any(shard.status not in terminal for shard in shards):
        return
    ordered = sorted(
        shards,
        key=lambda shard: (shard.summary or {}).get(
            "shard_index", (shard.summary or {}).get("__shard_index", shard.id)
        ),
    )
    parent.summary = aggregate_performance_summaries(
        [
            {
                "run_id": shard.id,
                "node_id": shard.performance_node_id,
                "status": shard.status,
                **(shard.summary or {}),
            }
            for shard in ordered
        ]
    )
    parent.status = (
        PerformanceRunStatus.failed.value
        if any(shard.status == PerformanceRunStatus.failed.value for shard in shards)
        else PerformanceRunStatus.cancelled.value
        if any(shard.status == PerformanceRunStatus.cancelled.value for shard in shards)
        else PerformanceRunStatus.success.value
    )
    parent.started_at = min((shard.started_at for shard in shards if shard.started_at), default=parent.started_at)
    parent.finished_at = max((shard.finished_at for shard in shards if shard.finished_at), default=parent.finished_at)
    parent.duration_ms = max((shard.duration_ms or 0 for shard in shards), default=0)
    parent.error_message = next((shard.error_message for shard in shards if shard.error_message), None)
    await db.commit()


@celery_app.task(bind=True, name="run_performance_test")
def run_performance_test(self, run_id: int):
    from app.core.database import AsyncSessionLocal
    from app.models.performance import PerformanceMetricSample, PerformanceRun, PerformanceRunStatus, PerformanceTest
    from app.services.performance_metrics import PerformanceResourceSampler
    from app.services.performance import PerformanceRunCancelled
    from app.services.performance_target_metrics import build_target_metric_sampler

    async def _execute():
        control_client = None
        executor = "k6"
        script_object_name = ""
        test_id: int | None = None
        parent_run_id: int | None = None
        shard_metadata: dict = {}
        runtime_options: dict = {}
        metric_boundary: dict = {}
        target_metric_allowlist: list[str] = []
        prep_error: str | None = None

        async with AsyncSessionLocal() as db:
            try:
                run = await db.get(PerformanceRun, run_id, with_for_update=True)
            except TypeError:
                run = await db.get(PerformanceRun, run_id)
            if run is None:
                logger.error("PerformanceRun %s not found", run_id)
                return

            test = await db.get(PerformanceTest, run.performance_test_id)
            if test is None:
                await _finish_and_notify_performance_run(
                    db,
                    run,
                    None,
                    status=PerformanceRunStatus.failed.value,
                    error_message="Performance test not found",
                )
                return

            test_id = getattr(test, "id", getattr(run, "performance_test_id", None))
            script_object_name = test.script_object_name
            parent_run_id = getattr(run, "parent_run_id", None)
            shard_metadata = {key: value for key, value in (run.summary or {}).items() if key.startswith("shard_")}

            worker_node = await _heartbeat_worker_node(db)
            assigned_node_id = getattr(run, "performance_node_id", None)
            executor = getattr(test, "executor", "k6")
            if executor not in configured_performance_executors():
                await _finish_and_notify_performance_run(
                    db,
                    run,
                    test,
                    status=PerformanceRunStatus.failed.value,
                    error_message=f"当前 worker 未启用 {executor} 性能执行器",
                )
                return
            if assigned_node_id is not None:
                if worker_node is None or worker_node.id != assigned_node_id:
                    await _finish_and_notify_performance_run(
                        db,
                        run,
                        test,
                        status=PerformanceRunStatus.failed.value,
                        error_message="指定的性能压测节点与当前 worker 不匹配",
                    )
                    return
                if effective_node_status(worker_node) != "online":
                    await _finish_and_notify_performance_run(
                        db,
                        run,
                        test,
                        status=PerformanceRunStatus.failed.value,
                        error_message="指定的性能压测节点当前不可用",
                    )
                    return
                if not node_supports_executor(worker_node, executor):
                    await _finish_and_notify_performance_run(
                        db,
                        run,
                        test,
                        status=PerformanceRunStatus.failed.value,
                        error_message=f"指定的性能压测节点不支持 {executor} 执行器",
                    )
                    return
                if not await node_has_capacity(db, worker_node, exclude_run_id=run.id):
                    await _finish_and_notify_performance_run(
                        db,
                        run,
                        test,
                        status=PerformanceRunStatus.failed.value,
                        error_message="性能压测节点并发容量已满",
                    )
                    return

            control_client = create_control_client()
            if run.status in {
                PerformanceRunStatus.cancelled.value,
                PerformanceRunStatus.cancelling.value,
            } or is_cancel_requested(run_id, client=control_client):
                try:
                    await _finish_and_notify_performance_run(
                        db,
                        run,
                        test,
                        status=PerformanceRunStatus.cancelled.value,
                        error_message="用户已停止压测",
                    )
                finally:
                    clear_cancel_request(run_id, client=control_client)
                    control_client.close()
                return

            run.status = PerformanceRunStatus.running.value
            run.started_at = datetime.now(timezone.utc)
            await db.commit()

            try:
                runtime_options = dict(run.options_snapshot or {})
                encrypted_environment = runtime_options.pop(ENVIRONMENT_SNAPSHOT_KEY, None)
                if encrypted_environment is not None:
                    if not isinstance(encrypted_environment, dict):
                        raise RuntimeError("压测环境快照格式无效")
                    environment_values = {str(key): decrypt(str(value)) for key, value in encrypted_environment.items()}
                    merged_env = dict(environment_values)
                    merged_env.update(runtime_options.get("env") or {})
                    if merged_env:
                        runtime_options["env"] = merged_env
                elif getattr(run, "environment_id", None):
                    # Backward compatibility for runs created before environment values
                    # were captured at trigger time. New runs always use the encrypted snapshot.
                    from app.core.encryption import decrypt_env_vars
                    from app.models.environment import EnvVariable

                    env_result = await db.execute(select(EnvVariable).where(EnvVariable.env_id == run.environment_id))
                    environment_values = decrypt_env_vars(env_result.scalars().all())
                    merged_env = dict(environment_values)
                    merged_env.update(runtime_options.get("env") or {})
                    if merged_env:
                        runtime_options["env"] = merged_env

                if getattr(run, "dataset_id", None) is not None:
                    dataset_rows = await load_dataset_rows(
                        db,
                        run.dataset_id,
                        getattr(run, "dataset_version", None),
                    )
                    dataset_env = dict(runtime_options.get("env") or {})
                    dataset_env["ATP_DATASET_JSON"] = serialize_dataset_rows(dataset_rows)
                    runtime_options["env"] = dataset_env

                if worker_node is not None:
                    try:
                        validate_node_options(runtime_options, worker_node, executor=executor)
                    except PerformanceNodeConstraintError as exc:
                        raise RuntimeError(str(exc)) from exc

                metric_boundary = build_metric_boundary(runtime_options)
                target_metric_allowlist = (
                    parse_egress_allowlist(getattr(worker_node, "egress_allowlist", []))
                    if worker_node is not None
                    else parse_egress_allowlist(settings.PERFORMANCE_NODE_EGRESS_ALLOWLIST)
                )
            except Exception as exc:
                logger.exception("Performance run %s preparation failed", run_id)
                prep_error = str(exc)[:1000]

        # DB session is closed during long-running load execution to avoid holding pool connections
        # or failing on idle connection drops when persisting final metrics.
        metric_samples: list[dict] = []
        final_status = PerformanceRunStatus.failed.value
        final_summary: dict | None = None
        final_raw_object_name: str | None = None
        final_duration_ms: int | None = None
        final_error: str | None = prep_error

        try:
            if prep_error is None:
                resource_sampler = PerformanceResourceSampler() if settings.PERFORMANCE_METRICS_ENABLED else None
                target_metric_sampler = build_target_metric_sampler(
                    runtime_options,
                    allowed_hosts=target_metric_allowlist,
                )

                def collect_metric_sample() -> None:
                    if resource_sampler is not None:
                        metric_samples.append(resource_sampler.sample())
                    if target_metric_sampler is not None:
                        target_sample = target_metric_sampler()
                        target_sample["captured_at"] = datetime.now(timezone.utc)
                        target_sample["node_id"] = worker_node_id()
                        metric_samples.append(target_sample)

                try:
                    summary, raw_object_name, duration_ms = run_performance_executor(
                        executor=executor,
                        run_id=run_id,
                        script_object_name=script_object_name,
                        options=runtime_options,
                        cancel_check=lambda: is_cancel_requested(run_id, client=control_client),
                        metric_callback=collect_metric_sample
                        if resource_sampler is not None or target_metric_sampler is not None
                        else None,
                        metric_interval_seconds=settings.PERFORMANCE_METRICS_INTERVAL_SECONDS,
                        max_metric_samples=settings.PERFORMANCE_METRICS_MAX_SAMPLES,
                    )
                    merged_summary = {**shard_metadata, **summary}
                    if "target_metrics" in runtime_options:
                        merged_summary["metric_boundary"] = metric_boundary
                    final_summary = merged_summary
                    final_raw_object_name = raw_object_name
                    final_duration_ms = duration_ms
                    if is_cancel_requested(run_id, client=control_client):
                        final_status = PerformanceRunStatus.cancelled.value
                        final_error = "用户已停止压测"
                    else:
                        final_status = (
                            PerformanceRunStatus.success.value
                            if summary.get("exit_code") == 0
                            else PerformanceRunStatus.failed.value
                        )
                        final_error = (
                            summary.get("k6_error")
                            or summary.get("locust_error")
                            or summary.get("jmeter_error")
                            or summary.get("grpc_error")
                        )
                except PerformanceRunCancelled:
                    final_status = PerformanceRunStatus.cancelled.value
                    final_error = "用户已停止压测"
                except Exception as exc:
                    logger.exception("Performance run %s failed", run_id)
                    final_status = PerformanceRunStatus.failed.value
                    final_error = str(exc)[:1000]
        finally:
            if control_client is not None:
                clear_cancel_request(run_id, client=control_client)
                control_client.close()

        async with AsyncSessionLocal() as db:
            run = await db.get(PerformanceRun, run_id)
            if run is None:
                logger.error("PerformanceRun %s disappeared before finalization", run_id)
                return
            test = await db.get(PerformanceTest, test_id) if test_id is not None else None
            if final_summary is not None:
                run.summary = final_summary
            if final_raw_object_name is not None:
                run.raw_result_object_name = final_raw_object_name
            if final_duration_ms is not None:
                run.duration_ms = final_duration_ms
            run.status = final_status
            run.error_message = final_error
            for sample in metric_samples:
                db.add(
                    PerformanceMetricSample(
                        run_id=run.id,
                        captured_at=sample["captured_at"],
                        node_id=sample["node_id"],
                        source=sample["source"],
                        metrics=sample["metrics"],
                        errors=sample["errors"],
                    )
                )
            run.finished_at = datetime.now(timezone.utc)
            await db.commit()

            if parent_run_id:
                await _aggregate_sharded_run(db, parent_run_id)
                parent = await db.get(type(run), parent_run_id)
                if parent is not None and parent.status in {
                    PerformanceRunStatus.success.value,
                    PerformanceRunStatus.failed.value,
                    PerformanceRunStatus.cancelled.value,
                }:
                    await _notify_performance_run(db, parent, test, [])
            else:
                await _notify_performance_run(db, run, test, metric_samples)

    try:
        with execution_run_lease("performance", run_id, self):
            run_async(_execute())
    except ExecutionLeaseConflict as exc:
        logger.warning("Skipped duplicate performance run delivery %s: %s", run_id, exc)


@celery_app.task(bind=True, name="heartbeat_performance_node")
def heartbeat_performance_node(self):
    """Refresh this worker's node heartbeat and schedule the next refresh locally."""
    from app.core.database import AsyncSessionLocal

    interval = max(5, settings.PERFORMANCE_NODE_HEARTBEAT_TIMEOUT_SECONDS // 3)
    client = None
    try:
        client = create_control_client()
        # ETA messages survive Worker replacements. Only one of the old chains
        # may refresh and enqueue a successor in each heartbeat interval.
        claimed = bool(client.set(f"atp:performance:heartbeat:lease:{worker_node_id()}", "1", nx=True, ex=interval - 1))
    except redis.RedisError:
        # The broker may still be usable when the control DB is not. Preserve
        # node liveness and retry deduplication on the next heartbeat.
        logger.warning("Performance heartbeat deduplication unavailable; continuing without it")
        claimed = True
    finally:
        if client is not None:
            try:
                client.close()
            except redis.RedisError:
                pass
    if not claimed:
        return

    async def _heartbeat():
        async with AsyncSessionLocal() as db:
            await _heartbeat_worker_node(db)
            await db.commit()

    try:
        run_async(_heartbeat())
    except Exception:
        # A transient database outage must not permanently stop this worker's heartbeat chain.
        logger.exception("Performance node heartbeat failed")
    finally:
        if settings.PERFORMANCE_NODE_ENABLED and settings.PERFORMANCE_NODE_ID.strip():
            self.apply_async(countdown=interval, queue=worker_node_queue())


@celery_app.task(name="check_performance_schedules")
def check_performance_schedules():
    """每分钟触发到期的压测计划，并防止同一压测重复并发执行。"""
    from app.core.database import AsyncSessionLocal
    from app.core.encryption import decrypt_env_vars
    from app.models.environment import EnvVariable
    from app.models.performance import PerformanceRun, PerformanceRunStatus, PerformanceTest
    from app.api.v1.performance import _validate_performance_options
    from app.services.performance_runtime import build_options_snapshot
    from app.services.performance_schedule import next_schedule_time

    async def _check():
        async with AsyncSessionLocal() as db:
            now = datetime.now(timezone.utc)
            result = await db.execute(
                select(PerformanceTest)
                .where(
                    PerformanceTest.schedule_enabled.is_(True),
                    PerformanceTest.cron_expression.isnot(None),
                    PerformanceTest.next_run_at.isnot(None),
                    PerformanceTest.next_run_at <= now,
                )
                .with_for_update(skip_locked=True)
            )
            tests = result.scalars().all()

            for test in tests:
                if not test.cron_expression:
                    continue
                active_result = await db.execute(
                    select(PerformanceRun.id)
                    .where(
                        PerformanceRun.performance_test_id == test.id,
                        PerformanceRun.status.in_(
                            [
                                PerformanceRunStatus.pending.value,
                                PerformanceRunStatus.running.value,
                                PerformanceRunStatus.cancelling.value,
                            ]
                        ),
                    )
                    .limit(1)
                )
                if active_result.scalar_one_or_none() is not None:
                    test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                    await db.commit()
                    continue

                environment_values: dict = {}
                secret_keys: set[str] = set()
                if test.schedule_environment_id is not None:
                    environment_result = await db.execute(
                        select(EnvVariable).where(EnvVariable.env_id == test.schedule_environment_id)
                    )
                    variables = environment_result.scalars().all()
                    environment_values = decrypt_env_vars(variables)
                    secret_keys = {variable.key for variable in variables if variable.is_secret}

                options_snapshot, runtime_options = build_options_snapshot(
                    test.default_options,
                    test.schedule_options,
                    environment_values,
                    secret_keys,
                )
                dataset_binding = None
                validation_options = runtime_options
                if getattr(test, "dataset_id", None) is not None:
                    try:
                        dataset_binding = await resolve_dataset_binding(db, test.dataset_id, test.project_id)
                        dataset_rows = await load_dataset_rows(db, dataset_binding[0], dataset_binding[1])
                        validation_options = dict(runtime_options)
                        validation_env = dict(runtime_options.get("env") or {})
                        validation_env["ATP_DATASET_JSON"] = serialize_dataset_rows(dataset_rows)
                        validation_options["env"] = validation_env
                    except PerformanceDatasetBindingError as exc:
                        logger.error("Scheduled performance test %s has invalid dataset: %s", test.id, exc)
                        test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                        await db.commit()
                        continue
                executor = getattr(test, "executor", "k6")
                try:
                    _validate_performance_options(validation_options, executor)
                except Exception as exc:
                    logger.error("Scheduled performance test %s has invalid runtime options: %s", test.id, exc)
                    test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                    await db.commit()
                    continue
                node = None
                if test.schedule_node_id is not None:
                    # Keep the scheduled node locked through the run insert and
                    # commit so concurrent beat/API dispatch cannot oversell
                    # its max_concurrency capacity.
                    node = await db.get(PerformanceNode, test.schedule_node_id, with_for_update=True)
                    if node is None or effective_node_status(node) != "online":
                        logger.warning("Scheduled performance test %s has no available node", test.id)
                        test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                        await db.commit()
                        continue
                    if not node_supports_executor(node, executor):
                        logger.warning("Scheduled performance test %s node does not support %s", test.id, executor)
                        test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                        await db.commit()
                        continue
                    try:
                        validate_node_options(validation_options, node, executor=test.executor)
                    except PerformanceNodeConstraintError as exc:
                        logger.error("Scheduled performance test %s violates node constraints: %s", test.id, exc)
                        test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                        await db.commit()
                        continue
                    if not await node_has_capacity(db, node):
                        logger.warning("Scheduled performance test %s has a full node", test.id)
                        test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                        await db.commit()
                        continue
                run = PerformanceRun(
                    performance_test_id=test.id,
                    project_id=test.project_id,
                    environment_id=test.schedule_environment_id,
                    performance_node_id=node.id if node else None,
                    dataset_id=dataset_binding[0] if dataset_binding else None,
                    dataset_version=dataset_binding[1] if dataset_binding else None,
                    status=PerformanceRunStatus.pending.value,
                    triggered_by=None,
                    options_snapshot=options_snapshot,
                    summary={},
                )
                db.add(run)
                test.last_scheduled_run_at = now
                test.next_run_at = next_schedule_time(test.cron_expression, test.schedule_timezone, now)
                await db.commit()
                await db.refresh(run)
                enqueue_performance_run(run_performance_test, run.id, node.queue_name if node else None)
                logger.info("Scheduled performance test %s -> run %s", test.id, run.id)

    run_async(_check())
