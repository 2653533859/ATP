import logging

from celery import Celery
from celery.schedules import crontab
from celery.signals import (
    task_failure,
    task_postrun,
    task_prerun,
    task_revoked,
    worker_ready,
    worker_process_init,
    worker_process_shutdown,
    worker_shutdown,
)

from app.core.config import settings
from app.worker.timeout_alerts import on_task_failure, on_task_revoked

logger = logging.getLogger(__name__)

celery_app = Celery(
    "atp",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.worker.tasks",
        "app.worker.tasks_device",
        "app.worker.tasks_cleanup",
        "app.worker.tasks_mobile_special",
        "app.worker.tasks_ios",
        "app.worker.tasks_db_backup",
        "app.worker.tasks_healing",
        "app.worker.tasks_performance",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_default_queue="default",
    task_create_missing_queues=True,
    task_routes={
        # 高频普通执行入口
        "run_test_case": {"queue": "default"},
        "run_test_suite": {"queue": "default"},
        "run_test_plan": {"queue": "default"},
        "check_cron_plans": {"queue": "default"},
        "check_performance_schedules": {"queue": "performance"},
        "reconcile_performance_dispatch": {"queue": "performance"},
        "heartbeat_performance_node": {"queue": "performance"},
        # Android 专项与设备扫描，通常受真机资源约束
        "run_mobile_special_task": {"queue": "mobile_special"},
        "reclaim_expired_ios_device_leases": {"queue": "ios"},
        "check_mobile_special_schedules": {"queue": "maintenance"},
        "cleanup_stale_mobile_special_runs": {"queue": "maintenance"},
        "reclaim_expired_device_leases": {"queue": "maintenance"},
        "reconcile_desktop_clients": {"queue": "maintenance"},
        "dispatch_android_device_scan": {"queue": "maintenance"},
        "scan_adb_devices": {"queue": "android"},
        "heartbeat_android_worker": {"queue": "android"},
        "run_android_device_operation": {"queue": "android"},
        # 外部 LLM 调用，便于独立限流与降级
        "diagnose_step_failure": {"queue": "ai"},
        "diagnose_run_failure": {"queue": "ai"},
        "aggregate_healing_feedback": {"queue": "ai"},
        # HTTP 压测任务，预留独立 worker 与资源配额
        "run_performance_test": {"queue": "performance"},
        # 清理、备份、告警等后台维护任务
        "cleanup_expired_files": {"queue": "maintenance"},
        "cleanup_stale_pending_runs": {"queue": "maintenance"},
        "reconcile_stale_execution_commands": {"queue": "maintenance"},
        "reconcile_expired_execution_run_leases": {"queue": "maintenance"},
        "cleanup_old_completed_runs": {"queue": "maintenance"},
        "cleanup_old_notification_deliveries": {"queue": "maintenance"},
        "cleanup_old_audit_logs": {"queue": "maintenance"},
        "check_storage_usage": {"queue": "maintenance"},
        "check_dashboard_alerts": {"queue": "maintenance"},
        "backup_postgres_daily": {"queue": "maintenance"},
        "backup_postgres_weekly": {"queue": "maintenance"},
    },
    # These runs are fenced by renewable database leases. A fixed wall-clock
    # limit would incorrectly terminate legitimate long suites and load tests.
    task_annotations={
        "run_test_case": {"soft_time_limit": 0, "time_limit": 0},
        "run_test_suite": {"soft_time_limit": 0, "time_limit": 0},
        "run_test_plan": {"soft_time_limit": 0, "time_limit": 0},
        "run_mobile_special_task": {"soft_time_limit": 0, "time_limit": 0},
        "run_performance_test": {"soft_time_limit": 0, "time_limit": 0},
    },
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={
        "socket_connect_timeout": settings.REDIS_CONNECT_TIMEOUT_SECONDS,
        "socket_timeout": settings.REDIS_CONNECT_TIMEOUT_SECONDS,
    },
    result_backend_transport_options={
        "socket_connect_timeout": settings.REDIS_CONNECT_TIMEOUT_SECONDS,
        "socket_timeout": settings.REDIS_CONNECT_TIMEOUT_SECONDS,
    },
    # 资源隔离: 单任务最大执行时间 30 分钟，软限制 25 分钟
    task_time_limit=1800,
    task_soft_time_limit=1500,
    # 每个 worker 处理 50 个任务后回收，防止内存泄漏
    worker_max_tasks_per_child=50,
    beat_schedule={
        "scan-adb-devices": {
            "task": "dispatch_android_device_scan",
            "schedule": settings.ADB_SCAN_INTERVAL,
        },
        "check-cron-plans": {
            "task": "check_cron_plans",
            "schedule": 60.0,
        },
        "check-performance-schedules": {
            "task": "check_performance_schedules",
            "schedule": 60.0,
        },
        "reconcile-performance-dispatch": {
            "task": "reconcile_performance_dispatch",
            "schedule": 30.0,
        },
        "cleanup-expired-files": {
            "task": "cleanup_expired_files",
            "schedule": 86400.0,  # 每 24 小时执行一次
        },
        "cleanup-old-completed-runs": {
            "task": "cleanup_old_completed_runs",
            "schedule": 86400.0,  # 每 24 小时执行一次
        },
        "cleanup-old-notification-deliveries": {
            "task": "cleanup_old_notification_deliveries",
            "schedule": 86400.0,  # 每 24 小时执行一次
        },
        "cleanup-old-audit-logs": {
            "task": "cleanup_old_audit_logs",
            "schedule": 86400.0,  # 每 24 小时执行一次
        },
        "check-storage-usage": {
            "task": "check_storage_usage",
            "schedule": 3600.0,  # 每小时一次
        },
        "check-dashboard-alerts": {
            "task": "check_dashboard_alerts",
            "schedule": 3600.0,  # 每小时一次
        },
        "cleanup-stale-pending-runs": {
            "task": "cleanup_stale_pending_runs",
            "schedule": settings.STALE_PENDING_CLEANUP_INTERVAL_SECONDS,
        },
        "reconcile-stale-execution-commands": {
            "task": "reconcile_stale_execution_commands",
            "schedule": settings.EXECUTION_COMMAND_RECONCILE_INTERVAL_SECONDS,
        },
        "reconcile-expired-execution-run-leases": {
            "task": "reconcile_expired_execution_run_leases",
            "schedule": settings.EXECUTION_RUN_LEASE_RECONCILE_INTERVAL_SECONDS,
        },
        "check-mobile-special-schedules": {
            "task": "check_mobile_special_schedules",
            "schedule": 60.0,
        },
        "cleanup-stale-mobile-special-runs": {
            "task": "cleanup_stale_mobile_special_runs",
            "schedule": 1800.0,
        },
        "reclaim-expired-ios-device-leases": {
            "task": "reclaim_expired_ios_device_leases",
            "schedule": 60.0,
        },
        "reclaim-expired-device-leases": {
            "task": "reclaim_expired_device_leases",
            "schedule": 60.0,
        },
        "reconcile-desktop-clients": {
            "task": "reconcile_desktop_clients",
            "schedule": 30.0,
        },
        "backup-postgres-daily": {
            "task": "backup_postgres_daily",
            # 每日凌晨 03:17（错峰，避免与其他备份扎堆）
            "schedule": crontab(hour=3, minute=17),
        },
        "backup-postgres-weekly": {
            "task": "backup_postgres_weekly",
            # 每周一凌晨 04:33
            "schedule": crontab(hour=4, minute=33, day_of_week=1),
        },
        "aggregate-healing-feedback": {
            "task": "aggregate_healing_feedback",
            # 每周一凌晨 04:17，供 prompt 示例库与反馈报表复用
            "schedule": crontab(hour=4, minute=17, day_of_week=1),
        },
    },
)


# OTel 必须在每个 worker 子进程内初始化（pre-fork 模型决定）。
@worker_process_init.connect
def _init_otel(**_kwargs):
    from opentelemetry.instrumentation.celery import CeleryInstrumentor

    from app.core.otel import init_tracer

    init_tracer("atp-worker")
    CeleryInstrumentor().instrument()


# Prometheus /metrics 端点：每个 worker 子进程尝试启动；首个成功绑定，其余 OSError 静默
# （多 worker 进程共享同一物理端口）。可通过 WORKER_METRICS_PORT=0 关闭。
@worker_process_init.connect
def _init_worker_metrics(**_kwargs):
    from app.core.metrics import start_worker_metrics_server

    start_worker_metrics_server(settings.WORKER_METRICS_PORT)


@worker_process_shutdown.connect
def _shutdown_otel(**_kwargs):
    from app.core.otel import shutdown_tracer

    shutdown_tracer()


@worker_process_shutdown.connect
def _shutdown_browser_pool(**_kwargs):
    """关闭池化浏览器进程，避免 worker 退出后残留 Chromium/Playwright 子进程。"""
    try:
        from app.services.browser_pool import close_all_browsers
        from app.worker.async_runner import run_async

        run_async(close_all_browsers())
    except Exception:
        logger.warning("Browser pool shutdown failed", exc_info=True)


@worker_ready.connect
def _schedule_performance_node_heartbeat(**_kwargs):
    """Start one self-rescheduling heartbeat chain for each explicitly configured worker."""
    if not settings.PERFORMANCE_NODE_ENABLED or not settings.PERFORMANCE_NODE_ID.strip():
        return
    from app.services.performance_node import worker_node_queue
    from app.worker.tasks_performance import heartbeat_performance_node

    queue = worker_node_queue()
    heartbeat_performance_node.apply_async(queue=queue)
    # A prior Worker may have claimed the short Redis lease and then exited
    # before enqueuing its successor. Seed once more after lease expiry.
    interval = max(5, settings.PERFORMANCE_NODE_HEARTBEAT_TIMEOUT_SECONDS // 3)
    heartbeat_performance_node.apply_async(countdown=interval + 1, queue=queue)


_android_heartbeat_thread = None
_android_local_identity_server = None
_android_scrcpy_relay_agent = None


@worker_ready.connect
def _schedule_android_worker_heartbeat(sender=None, **_kwargs):
    """Start an independent daemon heartbeat thread for explicitly identified Android Workers."""
    global _android_heartbeat_thread, _android_local_identity_server, _android_scrcpy_relay_agent
    worker_id = settings.ANDROID_WORKER_ID.strip()
    if not worker_id:
        return
    from app.services.android_worker_local_identity import AndroidWorkerLocalIdentityServer
    from app.services.android_worker_registry import (
        AndroidWorkerHeartbeatThread,
        claim_android_worker_sync,
        generate_instance_identity,
        get_current_worker_generation,
        is_slot_busy,
        mark_worker_runtime_conflict,
        normalize_worker_id,
        set_current_worker_runtime,
        worker_queues_for,
        _sync_redis_client,
    )
    from app.services.scrcpy_relay import ScrcpyWorkerRelayAgent

    client = None
    try:
        normalized_id = normalize_worker_id(worker_id)
        generation, token = generate_instance_identity()
        queues = worker_queues_for(normalized_id)
        client = _sync_redis_client()
        claim_android_worker_sync(
            client,
            normalized_id,
            instance_generation=generation,
            instance_token=token,
            queues=queues,
        )
        set_current_worker_runtime(normalized_id, generation, token)

        def _stop_conflicted_worker() -> None:
            global _android_local_identity_server, _android_scrcpy_relay_agent
            if _android_scrcpy_relay_agent is not None:
                _android_scrcpy_relay_agent.stop()
                _android_scrcpy_relay_agent = None
            if _android_local_identity_server is not None:
                _android_local_identity_server.stop()
                _android_local_identity_server = None
            logger.critical(
                "Android Worker '%s' lost registry ownership to another instance; stopping consumer",
                normalized_id,
            )
            parent = getattr(sender, "parent", None)
            stop_fn = getattr(parent, "stop", None) or getattr(sender, "stop", None)
            if callable(stop_fn):
                try:
                    stop_fn()
                    return
                except Exception:
                    logger.warning("Graceful consumer stop failed after registry conflict", exc_info=True)
            import _thread

            _thread.interrupt_main()

        thread = AndroidWorkerHeartbeatThread(
            worker_id=normalized_id,
            instance_token=token,
            instance_generation=generation,
            queues=queues,
            redis_client=client,
            owns_client=True,
            busy_fn=is_slot_busy,
            on_conflict=_stop_conflicted_worker,
        )
        thread._initialized = True
        thread.start()
        _android_heartbeat_thread = thread
        identity_port = int(settings.ANDROID_WORKER_LOCAL_IDENTITY_PORT)
        if identity_port > 0:
            identity_server = AndroidWorkerLocalIdentityServer(
                worker_id=normalized_id,
                queues=queues,
                port=identity_port,
                generation_fn=get_current_worker_generation,
            )
            if identity_server.start():
                _android_local_identity_server = identity_server

        relay_agent = ScrcpyWorkerRelayAgent(
            worker_id=normalized_id,
            instance_generation=generation,
        )
        relay_agent.start()
        _android_scrcpy_relay_agent = relay_agent
    except Exception as exc:
        mark_worker_runtime_conflict()
        if client is not None:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
        logger.critical("Android Worker '%s' failed startup registration and must exit: %s", worker_id, exc)
        # Celery Signal.send swallows Exception subclasses; raise SystemExit (BaseException)
        # so a duplicate or unregistrable Android Worker never stays alive consuming queues.
        raise SystemExit(1) from exc


@worker_shutdown.connect
@worker_process_shutdown.connect
def _shutdown_android_worker_heartbeat(**_kwargs):
    global _android_heartbeat_thread, _android_local_identity_server, _android_scrcpy_relay_agent
    if _android_scrcpy_relay_agent is not None:
        _android_scrcpy_relay_agent.stop()
        _android_scrcpy_relay_agent = None
    if _android_local_identity_server is not None:
        _android_local_identity_server.stop()
        _android_local_identity_server = None
    if _android_heartbeat_thread is not None:
        _android_heartbeat_thread.stop(release=True)
        _android_heartbeat_thread = None
    from app.services.android_worker_registry import clear_current_worker_runtime

    clear_current_worker_runtime()


@task_prerun.connect
def _on_task_prerun(**_kwargs):
    if settings.ANDROID_WORKER_ID.strip():
        from app.services.android_worker_registry import increment_active_tasks

        increment_active_tasks(1)


@task_postrun.connect
def _on_task_postrun(**_kwargs):
    if settings.ANDROID_WORKER_ID.strip():
        from app.services.android_worker_registry import increment_active_tasks

        increment_active_tasks(-1)


# Soft / Hard 超时告警桥接到独立 handler 模块（便于单测）
@task_failure.connect
def _on_task_failure(sender=None, task_id=None, exception=None, **_):
    sender_name = getattr(sender, "name", str(sender))
    on_task_failure(sender_name, task_id, exception)


@task_revoked.connect
def _on_task_revoked(sender=None, request=None, terminated=False, signum=None, expired=False, **_):
    sender_name = getattr(sender, "name", str(sender))
    task_id = getattr(request, "id", None) if request is not None else None
    on_task_revoked(sender_name, task_id, terminated, signum, expired)
