"""cases 包 - 执行触发与 run 查询端点。"""

from __future__ import annotations

import base64
import binascii
import asyncio
import re
from datetime import datetime, timezone
from typing import Union

import app.api.v1.cases as _cases
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import assert_project_access, get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.encryption import decrypt_env_vars
from app.models.case import CaseType, RunStatus, TestCase, TestRun
from app.models.environment import Environment, EnvVariable
from app.models.project import Module
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.audit import write_audit_log
from app.services.local_artifact_cleanup import delete_run_artifacts
from app.schemas.case import (
    FailureDiagnosisOut,
    HealingFeedbackRequest,
    PaginatedRunsOut,
    RunCursorPage,
    RunTriggerRequest,
    TestRunListItem,
    TestRunOut,
    RunTriageIn,
)
from app.schemas.android_precheck import (
    AndroidDraftPrecheckIn,
    AndroidPrecheckResponse,
    CasePrecheckIn,
)
from app.services.android_precheck import precheck_android_execution
from app.services.execution_routing import (
    enqueue_case_run,
    http_status_for_device_resolution,
    resolve_android_case_dispatch_target,
    resolve_web_case_dispatch_target,
)
from app.services.device_resolution import DeviceResolutionError
from app.services.failure_diagnosis import generate_failure_diagnosis
from app.services.env_auth import resolve_environment_auth_context
from app.services.project_scope import visible_project_ids
from app.services.variable_loader import load_environment_variables_map, load_global_variables_map
from app.services.web_run_control import request_cancel

router = APIRouter(tags=["用例管理"])


def _encode_cursor(created_at: datetime, run_id: int) -> str:
    payload = f"{created_at.isoformat()}|{run_id}"
    return base64.urlsafe_b64encode(payload.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        decoded = base64.urlsafe_b64decode(cursor.encode()).decode()
        ts_str, id_str = decoded.rsplit("|", 1)
        return datetime.fromisoformat(ts_str), int(id_str)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="cursor 格式无效") from exc


def _normalize_storage_url(url: str | None) -> str | None:
    if not url:
        return None
    match = re.search(r"https?://(?:127\.0\.0\.1|localhost):29000/atp/([^?]+)", url)
    if match:
        return f"/api/v1/storage/media/{match.group(1)}"
    return url


async def _get_run_with_access(
    db: AsyncSession, user: User, run_id: int, required_role: ProjectRole = ProjectRole.viewer
) -> TestRun:
    result = await db.execute(select(TestRun).where(TestRun.id == run_id).options(selectinload(TestRun.steps)))
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    case = await db.get(TestCase, run.case_id)
    module = await db.get(Module, case.module_id) if case else None
    if not module:
        raise HTTPException(status_code=404, detail="用例所属模块不存在")
    await assert_project_access(db, user, module.project_id, required_role)
    run.project_id = module.project_id
    c_type = getattr(case, "case_type", None) if case else None
    if c_type is not None:
        run.case_type = c_type.value if hasattr(c_type, "value") else str(c_type)

    # 规范化历史数据中可能存在的 127.0.0.1:29000 预签名直连地址，转为同源安全代理路径
    for step in run.steps:
        if step.screenshot_url:
            step.screenshot_url = _normalize_storage_url(step.screenshot_url)
    if isinstance(run.result_summary, dict):
        new_summary = dict(run.result_summary)
        for key in ("video_url", "gif_url", "trace_url"):
            if key in new_summary and isinstance(new_summary[key], str):
                new_summary[key] = _normalize_storage_url(new_summary[key])
        run.result_summary = new_summary

    return run


@router.post("/cases/{case_id}/run", response_model=TestRunOut, status_code=status.HTTP_202_ACCEPTED)
async def trigger_run(
    case_id: int,
    body: RunTriggerRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await db.get(TestCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    module = await db.get(Module, case.module_id)
    if module:
        await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)
    _cases._assert_can_trigger_run(case)

    env_name: str | None = None
    global_vars = await load_global_variables_map(db, module.project_id if module else None)
    env_vars: dict[str, str] = {}
    env_obj: Environment | None = None
    if body.env_id is not None:
        env = await db.get(Environment, body.env_id)
        if not env:
            raise HTTPException(status_code=404, detail="环境不存在")
        if not module or env.project_id != module.project_id:
            raise HTTPException(status_code=400, detail="环境不属于用例所在项目")
        env_obj = env
        env_name = env.name
        env_vars = await load_environment_variables_map(db, env.id)
    merged_vars: dict = {**global_vars, **env_vars, **body.extra_vars}
    if env_obj is not None and case.case_type in {CaseType.api, CaseType.graphql, CaseType.websocket, CaseType.grpc}:
        try:
            auth_ctx = await resolve_environment_auth_context(db, env_obj, {**global_vars, **env_vars})
            if auth_ctx.variables:
                merged_vars = {**global_vars, **env_vars, **auth_ctx.variables, **body.extra_vars}
            if auth_ctx.headers:
                merged_vars["_env_auth_headers"] = dict(auth_ctx.headers)
            if auth_ctx.cookies:
                merged_vars["_env_auth_cookies"] = dict(auth_ctx.cookies)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"环境自动登录失败: {exc}") from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"环境自动登录失败: {exc}") from exc

    queue_override: str | None = None
    worker_meta: dict = {}
    try:
        if case.case_type == CaseType.web:
            queue_override, worker_meta = await resolve_web_case_dispatch_target(
                db,
                case,
                execution_target=body.execution_target,
                preferred_client_id=body.client_id,
                owner_id=current_user.id,
            )
        else:
            queue_override, worker_meta = await resolve_android_case_dispatch_target(db, case, merged_vars)
    except DeviceResolutionError as exc:
        raise HTTPException(
            status_code=http_status_for_device_resolution(exc.code),
            detail=f"{exc.code}: {exc.message}",
        ) from exc
    if worker_meta:
        merged_vars = {**merged_vars, **worker_meta}

    initial_summary: dict = {}
    if worker_meta.get("execution_target"):
        initial_summary["execution_target"] = worker_meta["execution_target"]
    if worker_meta.get("fallback_reason"):
        initial_summary["fallback_reason"] = worker_meta["fallback_reason"]

    run = TestRun(
        case_id=case_id,
        triggered_by=current_user.id,
        trace_id=_cases.get_trace_id() or None,
        status=RunStatus.pending,
        environment=env_name,
        result_summary=initial_summary or None,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    if queue_override and queue_override.startswith("client:"):
        from app.services.desktop_client_service import (
            ClientConflictError,
            ClientNotFoundError,
            ClientPermissionError,
            enqueue_client_case_dispatch,
        )

        try:
            await enqueue_client_case_dispatch(
                db,
                user=current_user,
                case=case,
                run=run,
                project_id=module.project_id if module else 0,
                device_id=int(worker_meta["device_id"]) if worker_meta.get("device_id") is not None else None,
                device_serial=str(worker_meta.get("device_serial") or "") or None,
                platform=str(worker_meta.get("platform") or "android"),
                extra_vars=merged_vars,
            )
        except (ClientPermissionError, ClientNotFoundError, ClientConflictError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    elif queue_override:
        enqueue_case_run(
            _cases.run_test_case,
            run.id,
            merged_vars,
            run.trace_id,
            case.case_type,
            queue_override=queue_override,
        )
    else:
        enqueue_case_run(_cases.run_test_case, run.id, merged_vars, run.trace_id, case.case_type)
    result = await db.execute(select(TestRun).where(TestRun.id == run.id).options(selectinload(TestRun.steps)))
    return TestRunOut.model_validate(result.scalar_one())


@router.post("/cases/android/precheck", response_model=AndroidPrecheckResponse)
async def precheck_android_draft(
    body: AndroidDraftPrecheckIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await assert_project_access(db, current_user, body.project_id, ProjectRole.viewer)
    return await precheck_android_execution(
        db,
        device_id=body.device_id,
        device_serial=body.device_serial,
        config=body.config,
        steps=body.steps,
        extra_vars=body.extra_vars,
        env_id=body.env_id,
        project_id=body.project_id,
        ignore_lease_owner_id=current_user.id,
        ignore_lease_token=body.lease_token,
        api_layer=True,
    )


@router.post("/cases/{case_id}/precheck", response_model=AndroidPrecheckResponse)
async def precheck_case(
    case_id: int,
    body: CasePrecheckIn = CasePrecheckIn(),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await db.get(TestCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    module = await db.get(Module, case.module_id)
    if not module:
        raise HTTPException(status_code=404, detail="用例所属模块不存在")
    await assert_project_access(db, current_user, module.project_id, ProjectRole.viewer)

    return await precheck_android_execution(
        db,
        case=case,
        device_id=body.device_id,
        device_serial=body.device_serial,
        config=body.config,
        steps=body.steps,
        extra_vars=body.extra_vars,
        env_id=body.env_id,
        project_id=module.project_id,
        ignore_lease_owner_id=current_user.id,
        ignore_lease_token=body.lease_token,
        api_layer=True,
    )


@router.get("/runs", response_model=Union[PaginatedRunsOut, RunCursorPage])
async def list_runs(
    case_id: int | None = Query(None),
    project_id: int | None = Query(None, description="按用例所属模块的项目过滤"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None, description="Keyset 分页游标；传则忽略 page/page_size"),
    limit: int = Query(20, ge=1, le=100, description="Keyset 分页页大小"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
    case_type: CaseType | None = None,
    module_id: int | None = None,
    keyword: str | None = None,
):
    visible_cases = (
        select(TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .where(Module.project_id.in_(visible_project_ids(_)))
    )
    if case_type is not None:
        visible_cases = visible_cases.where(TestCase.case_type == case_type)
    if module_id is not None:
        visible_cases = visible_cases.where(TestCase.module_id == module_id)
    if keyword:
        like_keyword = f"%{keyword.strip()}%"
        visible_cases = visible_cases.where(
            or_(
                TestCase.name.ilike(like_keyword),
                TestCase.summary.ilike(like_keyword),
                TestCase.case_code.ilike(like_keyword),
            )
        )
    base = select(TestRun).where(TestRun.case_id.in_(visible_cases))
    if case_id:
        base = base.where(TestRun.case_id == case_id)
    if project_id:
        base = base.where(
            TestRun.case_id.in_(
                select(TestCase.id).join(Module, TestCase.module_id == Module.id).where(Module.project_id == project_id)
            )
        )

    if cursor is not None:
        cursor_ts, cursor_id = _decode_cursor(cursor)
        keyset_query = (
            base.where(
                (TestRun.created_at < cursor_ts) | ((TestRun.created_at == cursor_ts) & (TestRun.id < cursor_id))
            )
            .order_by(TestRun.created_at.desc(), TestRun.id.desc())
            .limit(limit + 1)
        )
        result = await db.execute(keyset_query)
        rows = list(result.scalars().all())
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = _encode_cursor(rows[-1].created_at, rows[-1].id) if has_more and rows else None
        return RunCursorPage(
            items=[TestRunListItem.model_validate(item) for item in rows],
            next_cursor=next_cursor,
            has_more=has_more,
        )

    total = await db.scalar(select(func.count()).select_from(base.subquery()))
    query = base.order_by(TestRun.created_at.desc(), TestRun.id.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    return PaginatedRunsOut(
        items=[TestRunListItem.model_validate(item) for item in result.scalars().all()],
        total=total or 0,
        page=page,
        page_size=page_size,
    )


@router.get("/runs/{run_id}", response_model=TestRunOut)
async def get_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return await _get_run_with_access(db, _, run_id)


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)
    if run.status in {RunStatus.pending, RunStatus.running}:
        raise HTTPException(status_code=409, detail="运行中或排队中的记录不能直接删除，请先停止执行")
    child_rows = (await db.execute(select(TestRun.id, TestRun.status).where(TestRun.parent_run_id == run_id))).all()
    if any(row[1] in {RunStatus.pending, RunStatus.running} for row in child_rows):
        raise HTTPException(status_code=409, detail="子执行任务仍在运行或排队中，请先停止执行")
    local_run_ids = [run.id, *(row[0] for row in child_rows)] if settings.ATP_LOCAL_MODE else []
    await db.delete(run)
    await db.commit()
    if local_run_ids:
        await asyncio.to_thread(delete_run_artifacts, local_run_ids)
    await _cases.invalidate_stats_cache()


def _stoppable_run_label(case: TestCase | None) -> str | None:
    """返回支持协作式停止的用例类型标签；Android 仅低代码执行器会轮询取消信号。"""
    if case is None:
        return None
    if case.case_type == _cases.CaseType.web:
        return "Web "
    if case.case_type == _cases.CaseType.android and isinstance(case.config, dict) and "steps" in case.config:
        return "Android "
    return None


@router.post("/runs/{run_id}/stop", response_model=TestRunOut)
async def stop_web_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.models.desktop_client import ClientDispatchJob
    from app.services.desktop_client_service import request_cancel_dispatch_job

    run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)
    case = await db.get(TestCase, run.case_id)
    dispatch_jobs = list(
        (
            await db.execute(
                select(ClientDispatchJob)
                .where(
                    ClientDispatchJob.target_run_id == run.id,
                    ClientDispatchJob.job_type.in_(["case_run", "ios_case_run", "web_case_run"]),
                )
                .order_by(ClientDispatchJob.id.desc())
            )
        )
        .scalars()
        .all()
    )
    label = _stoppable_run_label(case)
    if label is None and dispatch_jobs:
        label = "Desktop iOS " if any(j.job_type == "ios_case_run" for j in dispatch_jobs) else "Desktop Android "
    if label is None:
        raise HTTPException(status_code=409, detail="仅 Web 用例与 Android 低代码用例运行支持此停止入口")
    if run.status not in {RunStatus.pending, RunStatus.running}:
        raise HTTPException(status_code=409, detail=f"{label}运行当前状态为 {run.status.value}，无法停止")
    try:
        await asyncio.to_thread(request_cancel, run.id)
    except Exception as exc:
        if not dispatch_jobs:
            raise HTTPException(status_code=503, detail=f"无法发送{label}运行停止信号") from exc
    for job in dispatch_jobs:
        await request_cancel_dispatch_job(db, job.id)
    if dispatch_jobs:
        await db.refresh(run)
    child_runs = (
        (await db.execute(select(TestRun).where(TestRun.parent_run_id == run.id))).scalars().all()
        if hasattr(db, "execute")
        else []
    )
    needs_commit = False
    for child in child_runs:
        if child.status in {RunStatus.pending, RunStatus.running}:
            try:
                await asyncio.to_thread(request_cancel, child.id)
            except Exception as exc:
                raise HTTPException(status_code=503, detail=f"无法发送{label}子任务停止信号") from exc
            if child.status == RunStatus.pending:
                child.status = RunStatus.cancelled
                child.error_message = "用户在执行开始前取消"
                needs_commit = True
    if run.status == RunStatus.pending:
        run.status = RunStatus.cancelled
        run.error_message = "用户在执行开始前取消"
        needs_commit = True
    if needs_commit:
        await db.commit()
    await db.refresh(run)
    if run.status not in {RunStatus.pending, RunStatus.running, RunStatus.cancelled}:
        from app.services.web_run_control import clear_cancel_request

        await asyncio.to_thread(clear_cancel_request, run.id)
    return run


@router.post("/runs/{run_id}/generate-gif", response_model=TestRunOut)
async def generate_run_gif(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """提取该运行的步骤截图并合成动画 GIF 回放，更新至 result_summary."""
    from app.services.gif_recorder import generate_gif_from_run_step_records

    run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)
    gif_url = await asyncio.to_thread(generate_gif_from_run_step_records, run.id, run.steps)
    if not gif_url:
        raise HTTPException(status_code=400, detail="该运行记录没有可用的步骤截图，无法生成动图回放")

    summary = dict(run.result_summary or {})
    summary["gif_url"] = gif_url
    run.result_summary = summary
    await db.commit()
    await db.refresh(run)
    return run


@router.post("/runs/{run_id}/failure-diagnosis", response_model=FailureDiagnosisOut)
async def diagnose_run_failure(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)

    diagnosis = await generate_failure_diagnosis(db, run_id)
    if diagnosis is None:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    return diagnosis


@router.post(
    "/runs/{run_id}/steps/{step_id}/healing/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def submit_healing_feedback(
    run_id: int,
    step_id: int,
    body: HealingFeedbackRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """对单 step 的 AI 诊断建议给采纳/拒绝反馈（iter3）。

    幂等：重复提交覆盖上一次值；要求 step 的 healing_status=done 才允许反馈。
    """
    from datetime import datetime, timezone

    from app.models.case import StepResult

    await _get_run_with_access(db, _, run_id, ProjectRole.editor)
    result = await db.execute(select(StepResult).where(StepResult.id == step_id, StepResult.run_id == run_id))
    step = result.scalar_one_or_none()
    if step is None:
        raise HTTPException(status_code=404, detail="step 不存在或不属于该 run")
    if step.healing_status != "done":
        raise HTTPException(status_code=400, detail="仅 healing_status=done 的 step 可反馈")

    step.healing_feedback = body.action
    step.healing_feedback_at = datetime.now(timezone.utc)
    await db.commit()


@router.patch("/runs/{run_id}/triage", response_model=TestRunOut)
async def update_run_triage(
    run_id: int,
    body: RunTriageIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    run = await _get_run_with_access(db, current_user, run_id, ProjectRole.editor)
    summary = dict(run.result_summary or {})
    summary["triage"] = {
        "category": body.category,
        "note": body.note.strip() if body.note else None,
        "triaged_by_id": current_user.id,
        "triaged_by_name": current_user.username,
        "triaged_at": datetime.now(timezone.utc).isoformat(),
    }
    run.result_summary = summary
    if hasattr(run, "_sa_instance_state"):
        flag_modified(run, "result_summary")
    await write_audit_log(
        db,
        action="run_triage_updated",
        resource_type="test_run",
        resource_id=run.id,
        user_id=current_user.id,
        username=current_user.username,
        project_id=run.project_id,
        detail=f"人工研判执行记录 {run.id}: 分类={body.category}, 备注={body.note or '-'}",
    )
    await db.commit()
    await db.refresh(run)
    return run
