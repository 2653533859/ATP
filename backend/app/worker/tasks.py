import asyncio
import logging
from time import monotonic

from app.services.local_group_control import is_group_cancelled
from app.services.web_run_control import is_cancel_requested

from app.worker.celery_app import celery_app
from app.worker.case_dispatch import dispatch_case
from app.models.bootstrap import load_all_models
from app.core.redis_client import publish_run_event, delete_json_cache_pattern
from app.core.tracing import (
    attach_app_trace_id_to_current_span,
    generate_trace_id,
    reset_trace_id,
    set_trace_id,
)
from app.worker.async_runner import run_async
from app.services.execution_run_leases import (
    ExecutionLeaseConflict,
    check_case_action,
    current_case_lease,
    execution_run_lease,
)

logger = logging.getLogger(__name__)

load_all_models()


async def _safe_publish_run_event(run_id: int, payload: dict) -> None:
    try:
        await publish_run_event(run_id, payload)
    except Exception:
        logger.exception(f"Failed to publish run event for run {run_id}: {payload.get('type')}")


from app.services.suite_orchestrator import (
    _new_parallel_session,
    execute_case_run,
    execute_suite_cases,
    execute_suite_inline as _execute_suite_inline_service,
    mark_flaky_case_results as _mark_flaky_case_results,
)
from app.services.plan_orchestrator import (
    execute_plan_suite as _execute_plan_suite_service,
    execute_plan_suites,
    plan_run_should_stop as _plan_run_should_stop,  # noqa: F401 - re-exported for task modules/tests
    normalize_plan_config as _normalize_plan_config,  # noqa: F401 - re-exported for task modules/tests
)
from app.services.suite_orchestrator import (
    normalize_suite_config as _normalize_suite_config,  # noqa: F401 - re-exported for task modules/tests
    suite_run_should_stop as _suite_run_should_stop,  # noqa: F401 - re-exported for task modules/tests
)


def _celery_task_queue(task: object) -> str:
    """Return the queue that delivered a bound Celery task.

    Direct unit-test calls and older task contexts have no delivery metadata;
    those calls intentionally behave like the default orchestration Worker.
    """

    request = getattr(task, "request", None)
    delivery_info = getattr(request, "delivery_info", None)
    if not isinstance(delivery_info, dict):
        return "default"
    queue = delivery_info.get("routing_key") or delivery_info.get("queue")
    return str(queue).strip() if queue else "default"


async def _execute_case_run(db, suite_run, case, extra_vars: dict, *, route_to_worker: bool = False, **kwargs) -> dict:
    # 保持静态契约与执行下沉解耦：已将套件内用例执行下沉至 execute_case_run；其内部调用 await dispatch_case(db, case_run, case, extra_vars)
    kwargs.setdefault("run_case_task", run_test_case)
    kwargs.setdefault("dispatch_case_fn", dispatch_case)
    kwargs.setdefault("record_outcome_fn", _record_run_outcome)
    return await execute_case_run(
        db,
        suite_run,
        case,
        extra_vars,
        route_to_worker=route_to_worker,
        **kwargs,
    )


async def _execute_suite_cases(db, suite_run, suite, extra_vars: dict, *, execution_queue: str = "default", **kwargs):
    kwargs.setdefault("run_case_task", run_test_case)
    kwargs.setdefault("execute_case_fn", _execute_case_run)
    kwargs.setdefault("mark_flaky_fn", _mark_flaky_case_results)
    kwargs.setdefault("is_cancelled_fn", is_group_cancelled)
    kwargs.setdefault("new_parallel_session_fn", _new_parallel_session)
    return await execute_suite_cases(
        db,
        suite_run,
        suite,
        extra_vars,
        execution_queue=execution_queue,
        **kwargs,
    )


async def _safe_invalidate_stats_cache() -> None:
    try:
        await delete_json_cache_pattern("atp:stats:*")
    except Exception:
        logger.exception("Failed to invalidate stats cache")


from app.services.run_metrics import record_run_outcome as _record_run_outcome


@celery_app.task(bind=True, name="run_test_case")
def run_test_case(self, run_id: int, extra_vars: dict, trace_id: str | None = None):
    """统一执行入口，根据用例类型路由到对应执行器。

    P3.B MVP-B：若 case 绑定了 dataset 且当前 run 不是 child run（无 parent_run_id），
    则将当前 run 作为 parent 容器：按 dataset.rows 创建 N 个 child run，每个 child
    单独 dispatch_case；child 之间的失败互不影响。parent 状态根据 child 聚合。
    """
    from app.core.database import AsyncSessionLocal
    from app.models.case import TestRun, TestCase, RunStatus
    from app.services.suite_delivery import accept_delivery, SuiteDeliveryRejected

    try:
        run_identity = accept_delivery("run_test_case", self, run_id, extra_vars, trace_id)
    except SuiteDeliveryRejected as exc:
        logger.warning("Skipped case delivery %s: %s", run_id, exc)
        return

    async def _execute():
        token = set_trace_id(trace_id or generate_trace_id())
        attach_app_trace_id_to_current_span()
        lease_context = current_case_lease.set(guard)
        try:
            async with AsyncSessionLocal() as db:
                run = await db.get(TestRun, run_id)
                if not run:
                    logger.error(f"Run {run_id} not found")
                    return

                if run.status != RunStatus.pending:
                    return

                from sqlalchemy import select, update
                from app.core.case_readiness import execution_block_reason

                # 租约阻止重复消费，条件更新同时防止排队清理或取消先一步完成。
                claimed = await db.execute(
                    update(TestRun)
                    .where(
                        TestRun.id == run_id,
                        TestRun.identity_token == run_identity,
                        TestRun.status == RunStatus.pending,
                    )
                    .values(status=RunStatus.running)
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount != 1:
                    await db.rollback()
                    return
                if not run.trace_id:
                    run.trace_id = trace_id or generate_trace_id()
                await db.commit()
                await db.refresh(run)
                if guard is not None:
                    guard.protect_case_writes(db.sync_session)

                from app.services.web_run_control import clear_cancel_request, is_cancel_requested

                case = await db.get(TestCase, run.case_id)
                case_type = getattr(case, "case_type", None)
                case_type_value = getattr(case_type, "value", case_type)
                # Web 与 Android 低代码共用协作式停止信号；开跑前已请求停止则不再占用设备/浏览器。
                stoppable = case_type_value == "web" or (
                    case_type_value == "android" and isinstance(getattr(case, "config", None), dict)
                )
                cancel_requested = stoppable and await asyncio.to_thread(is_cancel_requested, run_id)
                if run.status == RunStatus.cancelled or cancel_requested:
                    run.status = RunStatus.cancelled
                    run.error_message = run.error_message or "用户取消执行"
                    await db.commit()
                    await asyncio.to_thread(clear_cancel_request, run_id)
                    await _safe_publish_run_event(
                        run_id, {"type": "completed", "run_id": run_id, "status": RunStatus.cancelled.value}
                    )
                    return

                try:
                    if reason := execution_block_reason(case):
                        is_agent_replay = False
                        if case is not None and hasattr(db, "scalar"):
                            from app.models.android_agent import AndroidAgentReplay

                            is_agent_replay = (
                                await db.scalar(
                                    select(AndroidAgentReplay.id)
                                    .where(
                                        AndroidAgentReplay.run_id == run_id,
                                        AndroidAgentReplay.case_id == run.case_id,
                                    )
                                    .limit(1)
                                )
                                is not None
                            )
                        if not is_agent_replay:
                            run.status = RunStatus.error
                            run.error_message = reason
                            await db.commit()
                            _record_run_outcome("case", run.status)
                            await _safe_publish_run_event(
                                run_id, {"type": "completed", "run_id": run_id, "status": "error"}
                            )
                            return
                    from app.services.case_execution_binding import execution_case

                    case = await execution_case(db, run)
                    # ── P3.B 参数化分支 ──────────────────────────
                    if case is not None and case.dataset_id is not None and run.parent_run_id is None:
                        await _execute_parameterized(db, run, case, extra_vars)
                        return

                    # 通知前端开始执行（发布失败不影响执行状态）
                    await _safe_publish_run_event(run_id, {"type": "run_status", "run_id": run_id, "status": "running"})

                    dispatched = await dispatch_case(db, run, case, extra_vars)
                    await db.refresh(run)
                    _record_run_outcome("case", run.status)
                    if not dispatched:
                        await _safe_publish_run_event(
                            run_id,
                            {
                                "type": "completed",
                                "run_id": run_id,
                                "status": "error",
                            },
                        )
                except ExecutionLeaseConflict:
                    raise
                except Exception as e:
                    logger.exception(f"Run {run_id} failed with error: {e}")
                    run.status = RunStatus.error
                    run.error_message = str(e)
                    await db.commit()
                    _record_run_outcome("case", run.status)
                    await _safe_publish_run_event(
                        run_id,
                        {
                            "type": "completed",
                            "run_id": run_id,
                            "status": "error",
                        },
                    )
                finally:
                    await _safe_invalidate_stats_cache()
        finally:
            current_case_lease.reset(lease_context)
            reset_trace_id(token)

    try:
        with execution_run_lease("case", run_id, self, run_identity=run_identity) as guard:
            run_async(_execute())
    except ExecutionLeaseConflict as exc:
        logger.warning("Stopped case run delivery %s: %s", run_id, exc)


async def _execute_parameterized(
    db,
    parent_run,
    case,
    extra_vars: dict,
    *,
    dispatch_case_fn=None,
    record_parent_outcome: bool = True,
) -> None:
    """按 case.dataset 的 rows 依次执行 N 次 child runs，聚合状态写回 parent。"""
    from app.models.case import RunStatus, TestRun
    from app.models.dataset import TestDataset, TestDatasetVersion
    from app.services.dataset_execution import DatasetExecutionError, build_dataset_iterations, redact_dataset_row
    from app.services.dataset_storage import DatasetStorageError, rows_from_source
    from sqlalchemy import select
    from app.services.dataset_schema import DatasetSchemaField, validate_dataset_rows

    # 从 Worker 接手数据集开始计时，包含数据准备和迭代，不计入排队等待。
    started = monotonic()

    async def finish_parent() -> None:
        parent_run.duration_ms = int((monotonic() - started) * 1000)
        await db.commit()
        if record_parent_outcome:
            _record_run_outcome("case", parent_run.status)
        if parent_run.status == RunStatus.cancelled:
            await _safe_publish_run_event(
                parent_run.id,
                {"type": "run_status", "run_id": parent_run.id, "status": RunStatus.cancelled.value},
            )
        await _safe_publish_run_event(
            parent_run.id,
            {
                "type": "completed",
                "run_id": parent_run.id,
                "status": parent_run.status.value,
                "duration_ms": parent_run.duration_ms,
            },
        )
        await _safe_invalidate_stats_cache()

    mobile_target = getattr(case, "_execution_mobile_target", None)
    dataset = await db.get(TestDataset, case.dataset_id)
    dataset_source = dataset
    dataset_version = getattr(case, "dataset_version", None)
    if dataset_version is not None:
        version_result = await db.execute(
            select(TestDatasetVersion)
            .where(
                TestDatasetVersion.dataset_id == case.dataset_id,
                TestDatasetVersion.version == dataset_version,
            )
            .limit(1)
        )
        dataset_source = version_result.scalar_one_or_none()
        if dataset_source is None:
            parent_run.status = RunStatus.error
            parent_run.error_message = f"Dataset version {dataset_version} not found"
            parent_run.result_summary = {
                **(parent_run.result_summary or {}),
                "dataset_version": dataset_version,
                "dataset_version_missing": True,
            }
            await finish_parent()
            return

    expected_data = getattr(case, "_execution_dataset", None)
    if expected_data:
        from app.services.case_execution_binding import dataset_fingerprint

        if not dataset_source or dataset_fingerprint(dataset_source) != expected_data:
            parent_run.status = RunStatus.error
            parent_run.error_message = "排队时的数据集版本已变更或不可用，请重新发起运行"
            await finish_parent()
            return

    from app.services.dataset_preparation import DatasetPreparationError, execute_dataset_preparation

    try:
        rows = rows_from_source(dataset_source)
    except DatasetStorageError as exc:
        parent_run.status = RunStatus.error
        parent_run.error_message = str(exc)
        await finish_parent()
        return
    if mobile_target and not rows:
        parent_run.status = RunStatus.error
        parent_run.error_message = "移动端数据集为空，未派发任何设备动作"
        await finish_parent()
        return

    case_config = getattr(case, "config", None) or {}
    prepared_vars = dict(extra_vars or {})
    preparation_actions = case_config.get("dataset_prepare_actions")
    preparation_summary: dict | None = None
    if preparation_actions is not None:
        try:
            action_summaries = await execute_dataset_preparation(preparation_actions, prepared_vars)
            preparation_summary = {
                "status": "passed",
                "action_count": len(action_summaries),
                "actions": action_summaries,
            }
        except DatasetPreparationError as exc:
            parent_run.status = RunStatus.error
            parent_run.error_message = str(exc)
            parent_run.result_summary = {
                **(parent_run.result_summary or {}),
                "dataset_preparation": {"status": "failed", "error": str(exc)[:500]},
            }
            await finish_parent()
            return
    try:
        rows = build_dataset_iterations(
            rows,
            strategy=case_config.get("dataset_strategy", "sequential"),
            fixed_count=case_config.get("dataset_fixed_count"),
            seed=case_config.get("dataset_seed"),
            max_iterations=case_config.get("dataset_max_iterations", 1000),
            combination_fields=case_config.get("dataset_combination_fields"),
        )
    except DatasetExecutionError as exc:
        parent_run.status = RunStatus.error
        parent_run.error_message = str(exc)
        parent_run.result_summary = {
            **(parent_run.result_summary or {}),
            "dataset_execution_strategy": case_config.get("dataset_strategy", "sequential"),
            "dataset_execution_error": str(exc),
        }
        await finish_parent()
        return
    if not rows and mobile_target:
        parent_run.status = RunStatus.error
        parent_run.error_message = "数据集没有可执行的移动端迭代"
        await finish_parent()
        return
    if not rows:
        # 数据集空 → 直接降级为单次执行（保留旧行为，避免空入参）
        parent_run.status = RunStatus.running
        if preparation_summary is not None:
            parent_run.result_summary = {
                **(parent_run.result_summary or {}),
                "dataset_preparation": preparation_summary,
            }
        await db.commit()
        if dispatch_case_fn is not None:
            await dispatch_case_fn(db, parent_run, case, prepared_vars)
        else:
            await dispatch_case(db, parent_run, case, prepared_vars)
        await db.refresh(parent_run)
        if record_parent_outcome:
            _record_run_outcome("case", parent_run.status)
        await _safe_invalidate_stats_cache()
        return

    schema_fields = [
        DatasetSchemaField(
            name=str(field.get("name", "")),
            type=field.get("type", "string"),
            required=bool(field.get("required", False)),
            default=field.get("default"),
        )
        for field in (getattr(dataset_source, "schema_fields", None) or [])
        if isinstance(field, dict) and field.get("name")
    ]
    strict_schema = bool((getattr(case, "config", None) or {}).get("dataset_strict_schema")) or (
        getattr(dataset_source, "validation_policy", "soft") == "hard"
    )
    validation = validate_dataset_rows(rows=rows, schema=schema_fields, preview_limit=0)
    if strict_schema and not validation.valid:
        parent_run.status = RunStatus.error
        parent_run.error_message = f"Dataset schema validation failed: {len(validation.issues)} issue(s)"
        parent_run.result_summary = {
            **(parent_run.result_summary or {}),
            "iteration_total": len(rows),
            "iteration_passed": 0,
            "iteration_failed": 0,
            "iteration_error": 0,
            "dataset_schema_valid": False,
            "dataset_schema_issue_count": len(validation.issues),
            "dataset_strict_schema": True,
        }
        await finish_parent()
        return

    parent_run.status = RunStatus.running
    parent_run.result_summary = {
        **(parent_run.result_summary or {}),
        "iteration_total": len(rows),
        "iteration_passed": 0,
        "iteration_failed": 0,
        "iteration_error": 0,
        "dataset_execution_strategy": case_config.get("dataset_strategy", "sequential"),
        "dataset_id": case.dataset_id,
        "dataset_version": dataset_version,
        "dataset_schema_valid": validation.valid,
        "dataset_schema_issue_count": len(validation.issues),
        "dataset_strict_schema": strict_schema,
    }
    if preparation_summary is not None:
        parent_run.result_summary["dataset_preparation"] = preparation_summary
    await db.commit()
    await _safe_publish_run_event(
        parent_run.id,
        {
            "type": "run_status",
            "run_id": parent_run.id,
            "status": "running",
        },
    )

    summary_counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0, "cancelled": 0}
    redact_fields = case_config.get("dataset_redact_fields") or []

    for idx, row in enumerate(rows):
        await check_case_action()
        if await asyncio.to_thread(is_cancel_requested, parent_run.id):
            parent_run.status = RunStatus.cancelled
            break
        raw_iteration_data = row if isinstance(row, dict) else {"value": row}
        persisted_iteration_data = redact_dataset_row(raw_iteration_data, redact_fields)
        child = TestRun(
            case_id=case.id,
            triggered_by=parent_run.triggered_by,
            trace_id=parent_run.trace_id,
            status=RunStatus.pending if mobile_target else RunStatus.running,
            environment=parent_run.environment,
            iteration_index=idx,
            iteration_data=persisted_iteration_data,
            parent_run_id=parent_run.id,
        )
        db.add(child)
        await db.commit()
        await db.refresh(child)

        merged_vars = {**prepared_vars, **raw_iteration_data}
        try:
            if mobile_target:
                from app.services.mobile_case_dispatch import execute_mobile_iteration, mobile_iteration_variables

                merged_vars = mobile_iteration_variables(
                    extra_vars, {**prepared_vars, **raw_iteration_data}, mobile_target
                )
                await execute_mobile_iteration(db, child, case, mobile_target, merged_vars, is_cancel_requested)
            elif dispatch_case_fn is not None:
                await dispatch_case_fn(db, child, case, merged_vars)
            else:
                await dispatch_case(db, child, case, merged_vars)
            await db.refresh(child)
            status_str = child.status.value if hasattr(child.status, "value") else str(child.status)
        except ExecutionLeaseConflict:
            raise
        except Exception as exc:
            logger.exception(f"Parameterized child run {child.id} failed: {exc}")
            child.status = RunStatus.error
            child.error_message = str(exc)[:500]
            await db.commit()
            status_str = "error"
        _record_run_outcome("case", child.status)

        summary_counts[status_str if status_str in summary_counts else "error"] += 1
        if status_str == "cancelled":
            parent_run.status = RunStatus.cancelled
            break

    # 末行可能先写入自己的终态，随后才收到父运行停止信号。保留已完成的真实统计。
    if parent_run.status == RunStatus.cancelled or await asyncio.to_thread(is_cancel_requested, parent_run.id):
        parent_run.status = RunStatus.cancelled
        parent_run.result_summary = {**(parent_run.result_summary or {}), "iteration_cancelled": True}
        parent_run.error_message = "用户取消执行"
    else:
        if summary_counts["error"] > 0:
            parent_run.status = RunStatus.error
        elif summary_counts["failed"] > 0:
            parent_run.status = RunStatus.failed
        elif not summary_counts["passed"]:
            parent_run.status = RunStatus.skipped
            parent_run.error_message = "没有实际执行的数据迭代"
        else:
            parent_run.status = RunStatus.passed

    parent_run.result_summary = {
        **(parent_run.result_summary or {}),
        "iteration_total": len(rows),
        "iteration_passed": summary_counts["passed"],
        "iteration_failed": summary_counts["failed"],
        "iteration_error": summary_counts["error"],
        "iteration_skipped": summary_counts["skipped"],
        "iteration_cancelled_count": summary_counts["cancelled"],
        "iteration_not_started": len(rows) - sum(summary_counts.values()),
    }
    await finish_parent()


@celery_app.task(bind=True, name="run_test_suite")
def run_test_suite(self, suite_run_id: int, extra_vars: dict, trace_id: str | None = None):
    """套件执行入口：按配置顺序或分批并发执行套件内用例"""
    from app.core.database import AsyncSessionLocal
    from app.models.suite import TestSuite, SuiteRun, SuiteRunStatus
    import time
    from sqlalchemy import update
    from app.services.suite_delivery import SUITE_DELIVERY_SKIPPED, SuiteDeliveryRejected, accept_suite_delivery

    try:
        run_identity = accept_suite_delivery(self, suite_run_id, extra_vars, trace_id)
    except SuiteDeliveryRejected as exc:
        logger.warning("Skipped suite delivery %s: %s", suite_run_id, exc)
        return dict(SUITE_DELIVERY_SKIPPED)

    async def _execute():
        token = set_trace_id(trace_id or generate_trace_id())
        attach_app_trace_id_to_current_span()
        try:
            async with AsyncSessionLocal() as db:
                suite_run = await db.get(SuiteRun, suite_run_id)
                if not suite_run or suite_run.identity_token != run_identity:
                    logger.error(f"SuiteRun {suite_run_id} not found")
                    return

                suite = await db.get(TestSuite, suite_run.suite_id)
                if not suite:
                    suite_run.status = SuiteRunStatus.error
                    suite_run.error_message = "套件不存在"
                    await db.commit()
                    _record_run_outcome("suite", suite_run.status)
                    return

                claimed = await db.execute(
                    update(SuiteRun)
                    .where(
                        SuiteRun.id == suite_run_id,
                        SuiteRun.identity_token == run_identity,
                        SuiteRun.status == SuiteRunStatus.pending,
                    )
                    .values(status=SuiteRunStatus.running)
                    .execution_options(synchronize_session=False)
                )
                if getattr(claimed, "rowcount", 0) != 1:
                    await db.rollback()
                    return
                await db.commit()
                await db.refresh(suite_run)
                if not suite_run.trace_id:
                    suite_run.trace_id = trace_id or generate_trace_id()
                    await db.commit()

                total_start = time.monotonic()
                completed = await _execute_suite_cases(
                    db,
                    suite_run,
                    suite,
                    extra_vars,
                    execution_queue=_celery_task_queue(self),
                )
                if completed is False:
                    await db.rollback()
                    return
                suite_run.duration_ms = int((time.monotonic() - total_start) * 1000)
                await db.commit()
                _record_run_outcome("suite", suite_run.status)

                counts = suite_run.result_summary or {}

                try:
                    from app.services.notifier import (
                        email_html_report_enabled,
                        send_notifications,
                    )

                    report_html = None
                    if await email_html_report_enabled(db, suite.project_id):
                        try:
                            from app.services.group_reports import build_suite_run_report_html

                            report_html = await build_suite_run_report_html(db, suite_run)
                        except Exception as exc:
                            logger.warning(f"Suite report HTML build failed: {exc}")
                    await send_notifications(
                        db,
                        suite.project_id,
                        {
                            "title": f"测试套件「{suite.name}」执行完成",
                            "status": suite_run.status.value,
                            "total": counts.get("total", 0),
                            "passed": counts.get("passed", 0),
                            "failed": counts.get("failed", 0),
                            "error": counts.get("error", 0),
                            "duration_ms": suite_run.duration_ms,
                            "trigger_type": "manual",
                            "entity_type": "suite",
                            "suite_id": suite.id,
                        },
                        report_html=report_html,
                    )
                except Exception as e:
                    logger.warning(f"Suite notification failed: {e}")
                finally:
                    await _safe_invalidate_stats_cache()
        finally:
            reset_trace_id(token)

    try:
        with execution_run_lease("suite", suite_run_id, self, run_identity=run_identity):
            run_async(_execute())
    except ExecutionLeaseConflict as exc:
        logger.warning("Skipped duplicate suite run delivery %s: %s", suite_run_id, exc)
        return dict(SUITE_DELIVERY_SKIPPED)


@celery_app.task(bind=True, name="run_test_plan")
def run_test_plan(self, plan_run_id: int, extra_vars: dict, trace_id: str | None = None):
    """测试计划执行入口：按配置顺序或分批并发执行计划内所有套件"""
    from app.core.database import AsyncSessionLocal
    from app.models.plan import TestPlan, PlanRun, PlanRunStatus
    from app.models.suite import SuiteRun
    from datetime import datetime, timezone
    from sqlalchemy import update
    from app.services.suite_delivery import accept_delivery, SuiteDeliveryRejected

    try:
        run_identity = accept_delivery("run_test_plan", self, plan_run_id, extra_vars, trace_id)
    except SuiteDeliveryRejected as exc:
        logger.warning("Skipped plan delivery %s: %s", plan_run_id, exc)
        return

    async def _execute():
        token = set_trace_id(trace_id or generate_trace_id())
        attach_app_trace_id_to_current_span()
        try:
            async with AsyncSessionLocal() as db:
                plan_run = await db.get(PlanRun, plan_run_id)
                if not plan_run or plan_run.identity_token != run_identity:
                    logger.error(f"PlanRun {plan_run_id} not found")
                    return

                if not plan_run.trace_id:
                    plan_run.trace_id = trace_id or generate_trace_id()
                    await db.commit()

                plan = await db.get(TestPlan, plan_run.plan_id)
                if not plan:
                    plan_run.status = PlanRunStatus.error
                    plan_run.error_message = "测试计划不存在"
                    await db.commit()
                    _record_run_outcome("plan", plan_run.status)
                    return

                claimed = await db.execute(
                    update(PlanRun)
                    .where(
                        PlanRun.id == plan_run_id,
                        PlanRun.identity_token == run_identity,
                        PlanRun.status == PlanRunStatus.pending,
                    )
                    .values(status=PlanRunStatus.running)
                    .execution_options(synchronize_session=False)
                )
                if getattr(claimed, "rowcount", 0) != 1:
                    await db.rollback()
                    return
                await db.commit()
                await db.refresh(plan_run)

                execution_queue = _celery_task_queue(self)
                plan_result = await execute_plan_suites(
                    db,
                    plan_run,
                    plan,
                    extra_vars,
                    execution_queue=execution_queue,
                    run_case_task=run_test_case,
                    execute_plan_suite_fn=_execute_plan_suite,
                    is_cancelled_fn=is_group_cancelled,
                )
                if plan_result is None:
                    await db.rollback()
                    return
                counts = plan_result["counts"]
                plan_config = plan_result["plan_config"]
                suite_run_results = plan_result["suite_run_results"]
                await db.commit()
                _record_run_outcome("plan", plan_run.status)
                if plan.auto_create_bugs and suite_run_results:
                    try:
                        from sqlalchemy import select
                        from app.models.case import TestCase, TestRun
                        from app.models.bug_tracker import BugTracker
                        from app.services.bug_reporter import (
                            create_bug,
                            find_duplicate_bug,
                            upload_attachment,
                            build_bug_description,
                        )
                        from app.core.minio_client import read_bytes
                        from app.core.encryption import decrypt_config
                        from app.core.object_refs import extract_object_name

                        bug_trackers_result = await db.execute(
                            select(BugTracker).where(
                                BugTracker.project_id == plan.project_id, BugTracker.is_enabled == True
                            )
                        )
                        tracker = bug_trackers_result.scalars().first()
                        bug_results = []
                        if tracker:
                            for suite_result in suite_run_results:
                                suite_run_id = suite_result.get("suite_run_id")
                                if not suite_run_id:
                                    continue
                                suite_run = await db.get(SuiteRun, suite_run_id)
                                for case_result in suite_run.case_run_ids or []:
                                    if case_result.get("status") not in {"failed", "error"}:
                                        continue
                                    case_run_id = case_result.get("run_id")
                                    case_run = await db.get(TestRun, case_run_id) if case_run_id else None
                                    if not case_run:
                                        continue
                                    case = await db.get(TestCase, case_result.get("case_id"))
                                    if not case:
                                        continue
                                    title = f"[ATP] {case.name} 执行失败"
                                    duplicate = await find_duplicate_bug(
                                        tracker.tracker_type.value,
                                        decrypt_config(tracker.config),
                                        title,
                                    )
                                    if duplicate:
                                        bug_results.append(
                                            {"case_id": case.id, "bug_id": duplicate["bug_id"], "duplicate": True}
                                        )
                                        continue
                                    description = build_bug_description(
                                        run_id=case_run.id,
                                        case_name=case.name,
                                        environment=case_run.environment,
                                        error_message=case_run.error_message,
                                    )
                                    created = await create_bug(
                                        tracker.tracker_type.value,
                                        decrypt_config(tracker.config),
                                        title,
                                        description,
                                        tracker.field_mapping or {},
                                    )
                                    attachment_uploaded = False
                                    screenshot_url = None
                                    step_result_query = await db.execute(
                                        select(__import__("app.models.case", fromlist=["StepResult"]).StepResult).where(
                                            __import__("app.models.case", fromlist=["StepResult"]).StepResult.run_id
                                            == case_run.id,
                                            __import__(
                                                "app.models.case", fromlist=["StepResult"]
                                            ).StepResult.screenshot_url.isnot(None),
                                        )
                                    )
                                    first_step = step_result_query.scalars().first()
                                    screenshot_url = first_step.screenshot_url if first_step else None
                                    if screenshot_url:
                                        object_name = extract_object_name(screenshot_url)
                                        if object_name:
                                            try:
                                                attachment_uploaded = await upload_attachment(
                                                    tracker.tracker_type.value,
                                                    decrypt_config(tracker.config),
                                                    created["bug_id"],
                                                    f"run-{case_run.id}-screenshot.png",
                                                    read_bytes(object_name),
                                                )
                                            except Exception:
                                                attachment_uploaded = False
                                    bug_results.append(
                                        {
                                            "case_id": case.id,
                                            "bug_id": created["bug_id"],
                                            "bug_url": created["bug_url"],
                                            "duplicate": False,
                                            "attachment_uploaded": attachment_uploaded,
                                        }
                                    )
                        else:
                            from app.services.plan_auto_defect import auto_create_internal_defects_for_plan_run

                            if hasattr(db, "begin_nested"):
                                async with db.begin_nested():
                                    bug_results = await auto_create_internal_defects_for_plan_run(
                                        db,
                                        plan=plan,
                                        plan_run=plan_run,
                                        suite_run_results=suite_run_results,
                                    )
                            else:
                                bug_results = await auto_create_internal_defects_for_plan_run(
                                    db,
                                    plan=plan,
                                    plan_run=plan_run,
                                    suite_run_results=suite_run_results,
                                )
                        plan_run.result_summary = {**counts, **plan_config, "auto_bugs": bug_results}
                    except Exception as e:
                        logger.warning(f"Auto create bugs for plan failed: {e}")
                        plan_run.result_summary = {**counts, **plan_config, "auto_bugs_error": str(e)[:500]}

                plan.last_run_at = datetime.now(timezone.utc)
                await db.commit()

                # 发送通知
                try:
                    from app.services.notifier import (
                        email_html_report_enabled,
                        send_notifications,
                    )

                    report_html = None
                    if await email_html_report_enabled(db, plan.project_id):
                        try:
                            from app.services.group_reports import build_plan_run_report_html

                            report_html = await build_plan_run_report_html(db, plan_run)
                        except Exception as exc:
                            logger.warning(f"Plan report HTML build failed: {exc}")
                    await send_notifications(
                        db,
                        plan.project_id,
                        {
                            "title": f"测试计划「{plan.name}」执行完成",
                            "status": plan_run.status.value,
                            **counts,
                            "duration_ms": plan_run.duration_ms,
                            "trigger_type": plan_run.trigger_type.value,
                            "entity_type": "plan",
                            "plan_id": plan.id,
                        },
                        report_html=report_html,
                    )
                except Exception as e:
                    logger.warning(f"Plan notification failed: {e}")
                finally:
                    await _safe_invalidate_stats_cache()
        finally:
            reset_trace_id(token)

    try:
        with execution_run_lease("plan", plan_run_id, self, run_identity=run_identity):
            run_async(_execute())
    except ExecutionLeaseConflict as exc:
        logger.warning("Skipped duplicate plan run delivery %s: %s", plan_run_id, exc)


async def _execute_suite_inline(db, suite_run, suite, extra_vars, *, execution_queue: str = "default", **kwargs):
    kwargs.setdefault("run_case_task", run_test_case)
    kwargs.setdefault("execute_case_fn", _execute_case_run)
    kwargs.setdefault("execute_suite_cases_fn", _execute_suite_cases)
    kwargs.setdefault("mark_flaky_fn", _mark_flaky_case_results)
    kwargs.setdefault("is_cancelled_fn", is_group_cancelled)
    kwargs.setdefault("record_outcome_fn", _record_run_outcome)
    return await _execute_suite_inline_service(
        db,
        suite_run,
        suite,
        extra_vars,
        execution_queue=execution_queue,
        **kwargs,
    )


async def _execute_plan_suite(
    *,
    plan_meta: dict,
    suite_id: int,
    extra_vars: dict,
    execution_queue: str = "default",
    **kwargs,
) -> dict:
    kwargs.setdefault("run_case_task", run_test_case)
    kwargs.setdefault("execute_suite_inline_fn", _execute_suite_inline)
    kwargs.setdefault("is_cancelled_fn", is_group_cancelled)
    return await _execute_plan_suite_service(
        plan_meta=plan_meta,
        suite_id=suite_id,
        extra_vars=extra_vars,
        execution_queue=execution_queue,
        **kwargs,
    )


@celery_app.task(name="check_cron_plans")
def check_cron_plans():
    """每分钟检查启用的 Cron 计划，到期则触发执行"""
    from app.core.database import AsyncSessionLocal
    from app.services.plan_schedule import scan_due_plans

    run_async(scan_due_plans(AsyncSessionLocal))


@celery_app.task(name="check_dashboard_alerts")
def check_dashboard_alerts():
    """每小时检查启用的看板告警规则，触发事件并发送通知。"""
    from app.core.database import AsyncSessionLocal
    from app.services.dashboard_alerts import evaluate_dashboard_alerts

    async def _check():
        async with AsyncSessionLocal() as db:
            return await evaluate_dashboard_alerts(db)

    try:
        return run_async(_check())
    except Exception:
        logger.exception("Dashboard alert check failed")
        return {"error": True}
