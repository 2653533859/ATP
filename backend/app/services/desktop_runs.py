"""桌面运行记录、步骤、结果恢复和通知。"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from croniter import croniter  # type: ignore[import-untyped]
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus as CaseRunStatus
from app.models.case import StepResult, TestCase, TestRun
from app.models.desktop_client import (
    ClientDispatchJob,
    ClientDispatchJobStatus,
)
from app.models.device import Device
from app.models.mobile_special import (
    ArtifactType,
    IncidentType,
    MetricType,
    MobileIncident,
    MobileMetricSample,
    MobileRunArtifact,
    MobileRunEvent,
    MobileSpecialRun,
    MobileSpecialTask,
    TriggerType,
)
from app.models.mobile_special import (
    RunStatus as MobileRunStatus,
)
from app.models.project import Module
from app.models.user import User
from app.schemas.desktop_client import (
    ClientDispatchRecoverIn,
    ClientRunCreateIn,
    ClientRunFinishIn,
    ClientRunStepItemIn,
    ClientRunStepsIn,
    ClientSpecialCreateIn,
    ClientSpecialEventIn,
    ClientSpecialFinishIn,
    ClientSpecialIncidentIn,
    ClientSpecialMetricIn,
)
from app.services.desktop_common import (
    ClientConflictError,
    ClientNotFoundError,
    ClientPermissionError,
    _as_utc,
    _get_client_node_or_raise,
    _get_idempotent_response,
    _now,
    _release_job_device_lease,
    _safe_publish_mobile_event,
    _save_idempotent_response,
    CASE_JOB_TYPES,
    lock_bound_case_run,
    scrub_job_payload_secrets,
)

logger = logging.getLogger(__name__)


async def _upsert_step_results(db: AsyncSession, run_id: int, steps: list[ClientRunStepItemIn]) -> int:
    if not steps:
        return 0
    existing_rows = (await db.execute(select(StepResult).where(StepResult.run_id == run_id))).scalars().all()
    by_index = {row.step_index: row for row in existing_rows}
    count = 0
    for step in steps:
        row = by_index.get(step.step_index)
        if row is None:
            row = StepResult(
                run_id=run_id,
                step_index=step.step_index,
                name=step.name,
                status=CaseRunStatus(step.status),
                duration_ms=step.duration_ms,
                request_data=step.request_data,
                response_data=step.response_data,
                screenshot_url=step.screenshot_url,
                error_message=step.error_message,
            )
            db.add(row)
            by_index[step.step_index] = row
        else:
            row.name = step.name
            row.status = CaseRunStatus(step.status)
            row.duration_ms = step.duration_ms
            row.request_data = step.request_data
            row.response_data = step.response_data
            row.screenshot_url = step.screenshot_url
            row.error_message = step.error_message
        count += 1
    await db.flush()
    return count


async def _finalize_linked_job(
    db: AsyncSession,
    *,
    dispatch_job_id: int | None,
    client_id: str,
    lease_token: str | None,
    final_job_status: str,
    result_summary: dict[str, Any],
    error_message: str | None = None,
) -> None:
    if not dispatch_job_id:
        return
    job = await db.get(ClientDispatchJob, dispatch_job_id)
    if job is None:
        return
    if job.target_client_id != client_id:
        raise ClientPermissionError("无权完成其他桌面客户端的任务")
    if lease_token and job.lease_token and lease_token != job.lease_token:
        raise ClientConflictError("任务租约令牌不匹配")
    job.status = final_job_status
    job.finished_at = _now()
    job.payload_json = scrub_job_payload_secrets(job.payload_json)
    job.result_json = {**(job.result_json or {}), **result_summary}
    if error_message is not None:
        job.error_message = error_message
    await _release_job_device_lease(db, job)


async def _persist_special_telemetry(
    db: AsyncSession,
    *,
    run_id: int,
    metrics: list[ClientSpecialMetricIn],
    incidents: list[ClientSpecialIncidentIn],
    events: list[ClientSpecialEventIn],
    now: datetime,
) -> None:
    """Persist buffered metrics, incidents, and timeline events for a MobileSpecialRun."""
    for metric in metrics:
        db.add(
            MobileMetricSample(
                run_id=run_id,
                sample_time=_as_utc(metric.sample_time) or now,
                metric_type=MetricType(metric.metric_type),
                metric_value=metric.metric_value,
                source=metric.source,
                extra_json=dict(metric.extra),
            )
        )
    for incident in incidents:
        db.add(
            MobileIncident(
                run_id=run_id,
                incident_type=IncidentType(incident.incident_type),
                event_time=_as_utc(incident.event_time) or now,
                title=incident.title,
                detail=incident.detail,
                process_name=incident.process_name,
                thread_name=incident.thread_name,
                artifact_path=incident.artifact_path,
            )
        )
    if events:
        max_seq_row = (
            await db.execute(
                select(func.coalesce(func.max(MobileRunEvent.sequence), 0)).where(MobileRunEvent.run_id == run_id)
            )
        ).scalar_one()
        seq = int(max_seq_row or 0)
        for ev in events:
            seq += 1
            db.add(
                MobileRunEvent(
                    run_id=run_id,
                    sequence=seq,
                    event_time=_as_utc(ev.event_time) or now,
                    event_type=ev.event_type,
                    phase=ev.phase,
                    action=ev.action,
                    level=ev.level,
                    message=ev.message,
                    parameters_json=dict(ev.parameters),
                    result_json=dict(ev.result),
                    duration_ms=ev.duration_ms,
                )
            )


async def _verified_case_outcome(
    db: AsyncSession, run: TestRun, status: CaseRunStatus, error: str | None
) -> tuple[CaseRunStatus, str | None]:
    """旧客户端或离线补报也不能把空执行、全跳过、失败记录覆盖成通过。"""
    if status not in {CaseRunStatus.passed, CaseRunStatus.skipped}:
        return status, error
    statuses = set(
        (await db.execute(select(StepResult.status).where(StepResult.run_id == run.id).distinct())).scalars().all()
    )
    if not statuses:
        return CaseRunStatus.error, "未收到任何步骤结果，无法确认执行成功"
    if statuses == {CaseRunStatus.skipped}:
        run.result_summary = {**(run.result_summary or {}), "warning": "all_steps_skipped", "executed_steps": 0}
        return CaseRunStatus.skipped, "全部步骤已跳过，没有执行有效步骤"
    if CaseRunStatus.error in statuses or statuses - {
        CaseRunStatus.passed,
        CaseRunStatus.failed,
        CaseRunStatus.skipped,
    }:
        return CaseRunStatus.error, "步骤结果包含异常或未完成的步骤"
    if CaseRunStatus.failed in statuses:
        return CaseRunStatus.failed, "存在未通过的步骤"
    if status == CaseRunStatus.skipped:
        return CaseRunStatus.error, "跳过状态与已执行的步骤不一致"
    return status, error


async def recover_dispatch_job(
    db: AsyncSession, user: User, job_id: int, payload: ClientDispatchRecoverIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"recover:{job_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    job = await db.get(ClientDispatchJob, job_id, with_for_update=True, populate_existing=True)
    if job is None:
        raise ClientNotFoundError("调度任务不存在")
    is_case_job = job.job_type in {"case_run", "ios_case_run", "web_case_run"}
    locked_run: TestRun | None = None
    if job.target_run_id and is_case_job:
        locked_run = await lock_bound_case_run(db, job)
        if locked_run is None:
            raise ClientConflictError("运行与桌面任务不匹配")
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached
    if job.target_client_id != payload.client_id:
        raise ClientPermissionError("该任务不属于当前桌面客户端")
    if job.status == ClientDispatchJobStatus.cancelled.value:
        raise ClientConflictError("已取消的任务不能通过 recover 回写结果")
    if locked_run is not None:
        run_summary = locked_run.result_summary or {}
        if run_summary.get("execution_target") == "server":
            raise ClientConflictError("该运行已移交服务端")
        if locked_run.status not in {CaseRunStatus.pending, CaseRunStatus.running} and not (
            job.cancel_requested and locked_run.status == CaseRunStatus.cancelled
        ):
            raise ClientConflictError("该运行已结束，不能通过 recover 回写结果")

    recovered_steps = 0
    if payload.steps and job.target_run_id and is_case_job:
        recovered_steps = await _upsert_step_results(db, job.target_run_id, payload.steps)

    now = _now()
    existing_result = dict(job.result_json or {})
    existing_rounds = list(existing_result.get("rounds") or [])
    seen_round_keys = {
        r.get("round_index") if isinstance(r, dict) and "round_index" in r else None for r in existing_rounds
    }
    added_rounds = 0
    for rnd in payload.rounds:
        idx = rnd.get("round_index") if isinstance(rnd, dict) else None
        if idx is None or idx not in seen_round_keys:
            existing_rounds.append(rnd)
            if idx is not None:
                seen_round_keys.add(idx)
            added_rounds += 1

    existing_result["rounds"] = existing_rounds
    if payload.summary:
        existing_result["summary"] = payload.summary
    job.result_json = existing_result

    special_run: MobileSpecialRun | None = None
    if job.target_run_id and not is_case_job:
        special_run = await db.get(MobileSpecialRun, job.target_run_id)
        if special_run is not None:
            if payload.metrics or payload.incidents:
                await _persist_special_telemetry(
                    db,
                    run_id=special_run.id,
                    metrics=payload.metrics,
                    incidents=payload.incidents,
                    events=[],
                    now=now,
                )
            merged_summary = dict(special_run.summary_json or {})
            if existing_rounds:
                merged_summary["rounds"] = existing_rounds
            if payload.summary:
                merged_summary.update(payload.summary)
            special_run.summary_json = merged_summary
            if payload.duration_ms is not None:
                special_run.duration_ms = payload.duration_ms

    if payload.final_status:
        final_status: str = payload.final_status
        error_message = payload.error_message
        if (job.job_type == "web_case_run" and job.cancel_requested) or (
            locked_run is not None and (job.cancel_requested or locked_run.status == CaseRunStatus.cancelled)
        ):
            final_status = ClientDispatchJobStatus.cancelled.value
            error_message = (locked_run.error_message if locked_run is not None else None) or "用户取消执行"
        job.status = final_status
        job.finished_at = now
        job.payload_json = scrub_job_payload_secrets(job.payload_json)
        if error_message is not None:
            job.error_message = error_message
        if locked_run is not None:
            case_status = (
                CaseRunStatus.passed
                if final_status == "completed"
                else (CaseRunStatus.cancelled if final_status == "cancelled" else CaseRunStatus.failed)
            )
            if payload.duration_ms is not None:
                locked_run.duration_ms = payload.duration_ms
            if payload.summary:
                locked_run.result_summary = {**(locked_run.result_summary or {}), **payload.summary}
            locked_run.status, locked_run.error_message = await _verified_case_outcome(
                db, locked_run, case_status, error_message
            )
            if locked_run.status in {CaseRunStatus.error, CaseRunStatus.failed}:
                job.status = ClientDispatchJobStatus.failed.value
                job.error_message = locked_run.error_message
        elif special_run is not None:
            sp_status = (
                MobileRunStatus.completed
                if payload.final_status == "completed"
                else (MobileRunStatus.stopped if payload.final_status == "cancelled" else MobileRunStatus.failed)
            )
            special_run.status = sp_status
            special_run.finished_at = now

        await _release_job_device_lease(db, job)

    response = {
        "job_id": job.id,
        "status": job.status,
        "recovered_steps": recovered_steps,
        "recovered_rounds": added_rounds,
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    if payload.final_status and special_run is not None:
        await _safe_publish_mobile_event(
            special_run.id,
            {
                "type": "completed",
                "run_id": special_run.id,
                "status": special_run.status.value,
                "duration_ms": special_run.duration_ms,
                "summary": dict(special_run.summary_json or {}),
                "progress": 100,
            },
        )
    return response


async def create_client_run(db: AsyncSession, user: User, payload: ClientRunCreateIn) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_run_create:{payload.project_id}:{payload.case_id}"
    if payload.idempotency_key:
        cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
        if cached is not None:
            cached["deduplicated"] = True
            return cached

    case = await db.get(TestCase, payload.case_id)
    module = await db.get(Module, case.module_id) if case is not None else None
    if case is None or module is None or module.project_id != payload.project_id:
        raise ClientNotFoundError("测试用例不存在或不属于当前项目")

    run = TestRun(
        case_id=case.id,
        triggered_by=user.id,
        status=CaseRunStatus.running,
        environment=payload.environment or f"client:{payload.client_id}",
        result_summary={
            "client_id": payload.client_id,
            "device_id": payload.device_id,
            "device_serial": payload.device_serial,
        },
    )
    db.add(run)
    await db.flush()

    if payload.dispatch_job_id:
        job = await db.get(ClientDispatchJob, payload.dispatch_job_id, with_for_update=True, populate_existing=True)
        if (
            job is None
            or job.target_client_id != payload.client_id
            or job.project_id != payload.project_id
            or job.job_type not in CASE_JOB_TYPES
            or job.target_run_id is not None
            or job.status not in {ClientDispatchJobStatus.claimed.value, ClientDispatchJobStatus.running.value}
        ):
            raise ClientConflictError("任务未领取、已绑定或与当前项目不匹配")
        job.target_run_id = run.id
        run.result_summary = {**(run.result_summary or {}), "execution_target": "client", "dispatch_job_id": job.id}
        if job.status == ClientDispatchJobStatus.claimed.value:
            job.status = ClientDispatchJobStatus.running.value
            job.started_at = _now()

    response = {
        "id": run.id,
        "case_id": run.case_id,
        "status": run.status.value,
        "duration_ms": run.duration_ms,
        "error_message": run.error_message,
        "result_summary": dict(run.result_summary or {}),
        "deduplicated": False,
    }
    if payload.idempotency_key:
        await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(run.id, {"type": "run_status", "run_id": run.id, "status": "running"})
    except Exception:
        pass
    return response


async def _lock_client_run(
    db: AsyncSession,
    run_id: int,
    client_id: str,
    *,
    job: ClientDispatchJob | None = None,
    recheck_idempotency: tuple[str, str] | None = None,
) -> tuple[TestRun, dict[str, Any] | None]:
    run = await db.get(TestRun, run_id, with_for_update=True, populate_existing=True)
    if recheck_idempotency is not None:
        cached = await _get_idempotent_response(db, *recheck_idempotency)
        if cached is not None:
            cached["deduplicated"] = True
            return run, cached  # type: ignore[return-value]
    if run is None:
        raise ClientNotFoundError("测试执行记录不存在")
    summary = run.result_summary or {}
    if summary.get("execution_target") == "server":
        raise ClientConflictError("该执行已结束或已移交服务端")
    if run.status not in {CaseRunStatus.pending, CaseRunStatus.running}:
        active_job = job
        if active_job is None and run.status == CaseRunStatus.cancelled and summary.get("dispatch_job_id"):
            active_job = await db.get(ClientDispatchJob, int(summary["dispatch_job_id"]))
        can_finalize_cancelled = (
            run.status == CaseRunStatus.cancelled
            and active_job is not None
            and active_job.target_run_id == run_id
            and active_job.cancel_requested
            and active_job.status
            in {
                ClientDispatchJobStatus.claimed.value,
                ClientDispatchJobStatus.running.value,
            }
        )
        if not can_finalize_cancelled:
            raise ClientConflictError("该执行已结束或已移交服务端")
    if summary.get("client_id") != client_id:
        raise ClientPermissionError("运行不属于当前客户端")
    return run, None


async def upsert_client_run_steps(
    db: AsyncSession, user: User, run_id: int, payload: ClientRunStepsIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_run_steps:{run_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    run, dup_response = await _lock_client_run(
        db,
        run_id,
        payload.client_id,
        recheck_idempotency=(scope, payload.idempotency_key),
    )
    if dup_response is not None:
        return dup_response
    upserted = await _upsert_step_results(db, run.id, payload.steps)
    response = {"run_id": run.id, "upserted": upserted, "deduplicated": False}
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    try:
        from app.core.redis_client import publish_run_event

        for step in payload.steps:
            await publish_run_event(
                run.id,
                {
                    "type": "step_result",
                    "run_id": run.id,
                    "step": {
                        "step_index": step.step_index,
                        "name": step.name,
                        "status": step.status,
                        "duration_ms": step.duration_ms,
                        "request_data": step.request_data,
                        "response_data": step.response_data,
                        "screenshot_url": step.screenshot_url,
                        "error_message": step.error_message,
                    },
                },
            )
    except Exception:
        pass
    return response


async def _finalize_client_run_notifications(db: AsyncSession, run: TestRun) -> None:
    """Build case HTML report when enabled and dispatch project notifications on run finish."""
    from app.models.group_run_child import GroupRunChild

    suite_child = (
        await db.execute(
            select(GroupRunChild.id)
            .where(GroupRunChild.child_kind == "case", GroupRunChild.child_id == run.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if suite_child is not None:
        return

    case = await db.get(TestCase, run.case_id)
    module = await db.get(Module, case.module_id) if case is not None else None
    if case is None or module is None:
        return

    try:
        from app.services.notifier import email_html_report_enabled, send_notifications

        report_html: str | None = None
        if await email_html_report_enabled(db, module.project_id):
            try:
                from app.services.case_reports import build_report_html

                steps = list(
                    (
                        await db.execute(
                            select(StepResult).where(StepResult.run_id == run.id).order_by(StepResult.step_index.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                case_type_val = getattr(case.case_type, "value", str(case.case_type))
                report_html = await build_report_html(run, steps, case.name, case_type_val)
            except Exception as exc:
                logger.warning("Desktop client run HTML report build failed for run %s: %s", run.id, exc)

        status_val = run.status.value
        await send_notifications(
            db,
            module.project_id,
            {
                "title": f"桌面端用例「{case.name}」执行完成",
                "status": status_val,
                "total": 1,
                "passed": 1 if status_val == "passed" else 0,
                "failed": 1 if status_val == "failed" else 0,
                "error": 1 if status_val == "error" else 0,
                "duration_ms": run.duration_ms or 0,
                "trigger_type": "desktop_client",
                "entity_type": "case",
                "case_id": case.id,
                "run_id": run.id,
            },
            report_html=report_html,
        )
    except Exception as exc:
        logger.warning("Desktop client run notification failed for run %s: %s", run.id, exc)


async def finish_client_run(db: AsyncSession, user: User, run_id: int, payload: ClientRunFinishIn) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_run_finish:{run_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    # 与回退路径保持相同加锁顺序，防止迟到的客户端结果覆盖服务端运行。
    job = None
    if payload.dispatch_job_id:
        job = await db.get(ClientDispatchJob, payload.dispatch_job_id, with_for_update=True, populate_existing=True)
    run, dup_response = await _lock_client_run(
        db,
        run_id,
        payload.client_id,
        job=job,
        recheck_idempotency=(scope, payload.idempotency_key),
    )
    if dup_response is not None:
        return dup_response
    if payload.dispatch_job_id:
        if (
            job is None
            or job.target_run_id != run_id
            or job.job_type not in {"web_case_run", "case_run", "ios_case_run"}
        ):
            raise ClientConflictError("运行与桌面任务不匹配")
        if job.status == ClientDispatchJobStatus.cancelled.value:
            raise ClientConflictError("任务已经取消")
    linked_id = (run.result_summary or {}).get("dispatch_job_id")
    if linked_id and linked_id != payload.dispatch_job_id:
        raise ClientConflictError("运行与桌面任务不匹配")
    run_status = CaseRunStatus(payload.status)
    error_message = payload.error_message
    if (job is not None and job.cancel_requested) or run.status == CaseRunStatus.cancelled:
        run_status = CaseRunStatus.cancelled
        error_message = run.error_message or "用户取消执行"
    run.result_summary = {**(run.result_summary or {}), **payload.result_summary}
    run_status, error_message = await _verified_case_outcome(db, run, run_status, error_message)
    run.status = run_status
    run.duration_ms = payload.duration_ms
    run.error_message = error_message

    final_job_status = {
        CaseRunStatus.passed: ClientDispatchJobStatus.completed.value,
        CaseRunStatus.skipped: ClientDispatchJobStatus.completed.value,
        CaseRunStatus.cancelled: ClientDispatchJobStatus.cancelled.value,
    }.get(run_status, ClientDispatchJobStatus.failed.value)
    await _finalize_linked_job(
        db,
        dispatch_job_id=payload.dispatch_job_id,
        client_id=payload.client_id,
        lease_token=payload.lease_token,
        final_job_status=final_job_status,
        result_summary=dict(run.result_summary or {}),
        error_message=error_message,
    )

    response = {
        "id": run.id,
        "case_id": run.case_id,
        "status": run.status.value,
        "duration_ms": run.duration_ms,
        "error_message": run.error_message,
        "result_summary": dict(run.result_summary or {}),
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(
            run.id,
            {
                "type": "completed",
                "run_id": run.id,
                "status": run.status.value,
                "duration_ms": run.duration_ms,
            },
        )
    except Exception:
        pass
    await _finalize_client_run_notifications(db, run)
    return response


async def claim_server_schedule(db: AsyncSession, task: MobileSpecialTask) -> bool:
    """扫描器已锁住任务行。与桌面共用分钟键，随运行和投递一起提交或回滚。"""
    minute = _as_utc(task.next_run_at)
    if minute is None or len((task.cron_expression or "").split()) != 5:
        return True
    scope = f"client_special_create:{task.id}"
    key = f"cron-special:{task.id}:{minute:%Y-%m-%dT%H:%M}"
    if await _get_idempotent_response(db, scope, key) is not None:
        return False
    await _save_idempotent_response(db, scope, key, {"_server_scheduled": True})
    return True


async def create_client_special_run(db: AsyncSession, user: User, payload: ClientSpecialCreateIn) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_special_create:{payload.task_id}"
    prefix = f"cron-special:{payload.task_id}:"
    scheduled_at = None
    if payload.idempotency_key and payload.idempotency_key.startswith(prefix):
        try:
            scheduled_at = datetime.strptime(payload.idempotency_key[len(prefix) :], "%Y-%m-%dT%H:%M").replace(
                tzinfo=timezone.utc
            )
        except ValueError as exc:
            raise ClientConflictError("无效的专项调度时间") from exc
        if payload.idempotency_key != f"{prefix}{scheduled_at:%Y-%m-%dT%H:%M}":
            raise ClientConflictError("无效的专项调度时间")
    # 同一任务的并发补报先按任务串行化，再查幂等表。
    task = None
    if scheduled_at:
        task = await db.get(MobileSpecialTask, payload.task_id, with_for_update=True, populate_existing=True)
    if payload.idempotency_key:
        cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
        if cached is not None:
            if cached.get("_server_scheduled"):
                raise ClientConflictError("该分钟专项任务已由服务端调度")
            if scheduled_at and (
                cached.get("_claim_id") != payload.claim_id
                or cached.get("_client_id", payload.client_id) != payload.client_id
            ):
                raise ClientConflictError("该分钟的专项任务已被其他执行记录领取")
            cached.pop("_claim_id", None)
            cached.pop("_client_id", None)
            cached["deduplicated"] = True
            return cached

    if not scheduled_at:
        task = await db.get(MobileSpecialTask, payload.task_id)
    if task is None:
        raise ClientNotFoundError("移动专项任务不存在")
    now = _now()
    if scheduled_at:
        current_minute = now.replace(second=0, microsecond=0)
        if scheduled_at > current_minute:
            raise ClientConflictError("专项调度时间不能晚于服务端当前分钟")
        # 当分钟的新领取必须仍属于当前桌面。历史 WAL 补报允许任务已暂停或迁移。
        if scheduled_at == current_minute:
            device = await db.get(Device, task.device_id) if task.device_id is not None else None
            if (
                not task.schedule_enabled
                or device is None
                or not uses_desktop_schedule(task, device)
                or device.client_id != payload.client_id
                or device.id != payload.device_id
                or device.serial != payload.device_serial
                or not croniter.match(task.cron_expression, scheduled_at)
            ):
                raise ClientConflictError("专项任务调度归属已变更，请重新同步")
        # 旧版服务端没有分钟键。离线补报也要检查当时已派发的运行。
        existing = await db.scalar(
            select(MobileSpecialRun.id)
            .where(
                MobileSpecialRun.task_id == task.id,
                MobileSpecialRun.trigger_type == TriggerType.schedule,
                MobileSpecialRun.created_at >= scheduled_at,
                MobileSpecialRun.created_at < scheduled_at + timedelta(minutes=1),
                MobileSpecialRun.triggered_by.is_(None),
            )
            .limit(1)
        )
        if existing is not None:
            raise ClientConflictError("该分钟专项任务已由服务端调度")
        last_run_at = _as_utc(task.last_run_at)
        if last_run_at is None or last_run_at < scheduled_at:
            task.last_run_at = scheduled_at
    run = MobileSpecialRun(
        task_id=task.id,
        task_type=task.task_type,
        status=MobileRunStatus.running,
        device_id=payload.device_id or task.device_id,
        device_serial=payload.device_serial,
        apk_id=task.apk_id,
        app_package=task.app_package,
        started_at=scheduled_at or now,
        trigger_type=TriggerType.schedule if scheduled_at else TriggerType.manual,
        config_snapshot=dict(task.config_json or {}),
        triggered_by=user.id,
    )
    db.add(run)
    await db.flush()

    if payload.dispatch_job_id:
        job = await db.get(ClientDispatchJob, payload.dispatch_job_id)
        if job is not None and job.target_client_id == payload.client_id:
            job.target_run_id = run.id
            if job.status == ClientDispatchJobStatus.claimed.value:
                job.status = ClientDispatchJobStatus.running.value
                job.started_at = now

    response = {
        "id": run.id,
        "task_id": run.task_id,
        "task_type": run.task_type.value,
        "status": run.status.value,
        "device_id": run.device_id,
        "device_serial": run.device_serial,
        "duration_ms": run.duration_ms,
        "summary": dict(run.summary_json or {}),
        "deduplicated": False,
    }
    if payload.idempotency_key:
        record = dict(response)
        if scheduled_at:
            record.update(_claim_id=payload.claim_id, _client_id=payload.client_id)
        await _save_idempotent_response(db, scope, payload.idempotency_key, record)
    await db.commit()
    return response


async def finish_client_special_run(
    db: AsyncSession, user: User, run_id: int, payload: ClientSpecialFinishIn
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, payload.client_id, user)
    scope = f"client_special_finish:{run_id}"
    cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    run = await db.get(MobileSpecialRun, run_id, with_for_update=True, populate_existing=True)
    if run is None:
        raise ClientNotFoundError("专项执行记录不存在")
    if run.status not in (MobileRunStatus.pending, MobileRunStatus.running):
        cached = await _get_idempotent_response(db, scope, payload.idempotency_key)
        if cached is not None:
            cached["deduplicated"] = True
            return cached
        raise ClientConflictError("专项执行记录已结束")

    now = _now()
    run.status = MobileRunStatus(payload.status)
    run.finished_at = now
    run.duration_ms = payload.duration_ms
    run.summary_json = {**(run.summary_json or {}), **payload.summary}

    await _persist_special_telemetry(
        db,
        run_id=run.id,
        metrics=payload.metrics,
        incidents=payload.incidents,
        events=payload.events,
        now=now,
    )

    final_job_status = (
        ClientDispatchJobStatus.completed.value
        if payload.status == "completed"
        else (
            ClientDispatchJobStatus.cancelled.value
            if payload.status == "stopped"
            else ClientDispatchJobStatus.failed.value
        )
    )
    await _finalize_linked_job(
        db,
        dispatch_job_id=payload.dispatch_job_id,
        client_id=payload.client_id,
        lease_token=payload.lease_token,
        final_job_status=final_job_status,
        result_summary=dict(run.summary_json or {}),
    )

    response = {
        "id": run.id,
        "task_id": run.task_id,
        "task_type": run.task_type.value,
        "status": run.status.value,
        "device_id": run.device_id,
        "device_serial": run.device_serial,
        "duration_ms": run.duration_ms,
        "summary": dict(run.summary_json or {}),
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, payload.idempotency_key, response)
    await db.commit()
    await _safe_publish_mobile_event(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": run.duration_ms,
            "summary": dict(run.summary_json or {}),
            "progress": 100,
        },
    )
    return response


async def record_client_special_artifact(
    db: AsyncSession,
    *,
    user: User,
    run_id: int,
    client_id: str,
    idempotency_key: str,
    artifact_type: ArtifactType,
    object_name: str,
    file_name: str,
    file_size: int,
    url: str,
) -> dict[str, Any]:
    await _get_client_node_or_raise(db, client_id, user)
    scope = f"client_special_artifact:{run_id}"
    cached = await _get_idempotent_response(db, scope, idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
        return cached

    artifact = MobileRunArtifact(
        run_id=run_id,
        artifact_type=artifact_type,
        file_path=object_name,
        file_name=file_name,
        file_size=file_size,
    )
    db.add(artifact)
    await db.flush()

    response = {
        "artifact_id": artifact.id,
        "object_name": object_name,
        "url": url,
        "file_name": file_name,
        "file_size": file_size,
        "artifact_type": artifact.artifact_type.value,
        "deduplicated": False,
    }
    await _save_idempotent_response(db, scope, idempotency_key, response)
    await db.commit()
    return response


def uses_desktop_schedule(task: MobileSpecialTask, device: Device | None) -> bool:
    """仅明确绑定的分钟级任务可由本地缓存独立调度，包括客户端离线期间。"""
    fields = (task.cron_expression or "").lower().split()
    return (
        device is not None
        and task.device_id == device.id
        and device.connection_mode == "client_owned"
        and bool((device.client_id or "").strip())
        and len(fields) == 5
        # croniter 每次解析 R 字段都会重新随机取值，只有服务端保留已算出的 next_run_at。
        and not any(field.startswith("r") for field in fields)
    )


async def list_client_scheduled_tasks(db: AsyncSession, user: User, client_id: str) -> list[dict[str, Any]]:
    await _get_client_node_or_raise(db, client_id, user)
    devices = list((await db.execute(select(Device).where(Device.client_id == client_id))).scalars().all())
    if not devices:
        return []
    device_map = {dev.id: dev for dev in devices}
    tasks = list(
        (
            await db.execute(
                select(MobileSpecialTask).where(
                    MobileSpecialTask.device_id.in_(list(device_map.keys())),
                    MobileSpecialTask.schedule_enabled.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "task_id": task.id,
            "name": task.name,
            "project_id": task.project_id,
            "task_type": task.task_type.value,
            "device_id": task.device_id,
            "device_serial": device_map[task.device_id].serial if task.device_id in device_map else None,
            "app_package": task.app_package,
            "apk_id": task.apk_id,
            "cron_expression": task.cron_expression,
            "schedule_enabled": task.schedule_enabled,
            "last_run_at": task.last_run_at,
            "next_run_at": task.next_run_at,
            "config": dict(task.config_json or {}),
        }
        for task in tasks
        if uses_desktop_schedule(task, device_map.get(task.device_id) if task.device_id is not None else None)
    ]
