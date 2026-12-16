"""
测试计划管理 API

POST   /plans                创建测试计划
GET    /plans                计划列表
GET    /plans/{id}           计划详情
PATCH  /plans/{id}           更新计划
DELETE /plans/{id}           删除计划
POST   /plans/{id}/run       手动触发执行
POST   /plans/webhook        Webhook 触发执行
GET    /plan-runs            计划执行记录列表
GET    /plan-runs/{id}       计划执行记录详情
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Header, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.execution_context import request_execution_context
from app.services.execution_dispatch import stage_execution, wake_dispatcher
from app.core.tracing import get_trace_id
from app.models.environment import Environment
from app.models.plan import TestPlan, PlanRun, PlanRunStatus, ScheduleType, TriggerType
from app.models.project import Project
from app.models.suite import TestSuite
from app.models.user import User
from app.schemas.plan import (
    TestPlanCreate,
    TestPlanUpdate,
    TestPlanOut,
    PlanRunTrigger,
    PlanRunOut,
    WebhookTriggerRequest,
    PlanBatchDeleteIn,
    PlanBatchToggleIn,
    PlanBatchOpOut,
    PlanSubRunsPageOut,
    PlanSubRunsSummary,
)
from app.api.deps import assert_project_access, get_current_user
from app.models.user_project import ProjectRole
from app.services.execution_routing import resolve_plan_execution_queue
from app.services.plan_schedule import next_plan_time
from app.services.project_scope import scope_to_visible_projects

router = APIRouter(tags=["测试计划"])


def _normalize_suite_items(suite_items: list[object]) -> list[dict]:
    return [item if isinstance(item, dict) else item.model_dump() for item in suite_items]


async def _validate_plan_suite_ids(db: AsyncSession, project_id: int, suite_items: list[object]) -> list[dict]:
    normalized = _normalize_suite_items(suite_items)
    suite_ids = [item["suite_id"] for item in normalized]

    if len(suite_ids) != len(set(suite_ids)):
        raise HTTPException(status_code=400, detail="计划中包含重复套件")

    if not suite_ids:
        return normalized

    result = await db.execute(select(TestSuite).where(TestSuite.id.in_(suite_ids)))
    suites = result.scalars().all()
    suite_map = {suite.id: suite for suite in suites}

    missing_suite_id = next((suite_id for suite_id in suite_ids if suite_id not in suite_map), None)
    if missing_suite_id is not None:
        raise HTTPException(status_code=400, detail=f"测试套件不存在: {missing_suite_id}")

    wrong_project_suite_id = next(
        (suite_id for suite_id in suite_ids if suite_map[suite_id].project_id != project_id),
        None,
    )
    if wrong_project_suite_id is not None:
        raise HTTPException(status_code=400, detail=f"测试套件 {wrong_project_suite_id} 不属于当前项目")

    return normalized


async def _validate_plan_environment(db: AsyncSession, project_id: int, env_id: int | None) -> None:
    if env_id is None:
        return

    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    if env.project_id != project_id:
        raise HTTPException(status_code=400, detail=f"环境 {env_id} 不属于当前项目")


@router.post("/plans", response_model=TestPlanOut, status_code=status.HTTP_201_CREATED)
async def create_plan(
    body: TestPlanCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    project = await db.get(Project, body.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    suite_ids = await _validate_plan_suite_ids(db, body.project_id, body.suite_ids)
    await _validate_plan_environment(db, body.project_id, body.env_id)

    plan = TestPlan(
        name=body.name,
        description=body.description,
        project_id=body.project_id,
        suite_ids=suite_ids,
        schedule_type=body.schedule_type,
        cron_expression=body.cron_expression,
        is_enabled=body.is_enabled,
        auto_create_bugs=body.auto_create_bugs,
        env_id=body.env_id,
        config=body.config or {},
        creator_id=current_user.id,
    )
    # Webhook 类型自动生成 secret
    if body.schedule_type == ScheduleType.webhook:
        plan.generate_webhook_secret()
    # Cron 类型计算下次执行时间
    if body.schedule_type == ScheduleType.cron:
        plan.next_run_at = _calc_next_run(body.cron_expression)

    db.add(plan)
    await db.commit()
    await db.refresh(plan)
    return plan


@router.get("/plans", response_model=list[TestPlanOut])
async def list_plans(
    project_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    if project_id is not None:
        await assert_project_access(db, user, project_id, ProjectRole.viewer)
    q = scope_to_visible_projects(select(TestPlan), TestPlan.project_id, user, project_id).order_by(
        TestPlan.created_at.desc()
    )
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/plans/{plan_id}", response_model=TestPlanOut)
async def get_plan(
    plan_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    plan = await db.get(TestPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, user, plan.project_id, ProjectRole.viewer)
    return plan


@router.patch("/plans/{plan_id}", response_model=TestPlanOut)
async def update_plan(
    plan_id: int,
    body: TestPlanUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    plan = await db.get(TestPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, user, plan.project_id, ProjectRole.editor)

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if value is None and key not in {"description", "env_id", "cron_expression"}:
            raise HTTPException(status_code=422, detail=f"{key} 不允许为空")
    if "suite_ids" in update_data:
        update_data["suite_ids"] = await _validate_plan_suite_ids(db, plan.project_id, update_data["suite_ids"])
    if "env_id" in update_data:
        await _validate_plan_environment(db, plan.project_id, update_data["env_id"])
    cron_config_changed = any(
        getattr(plan, key) != update_data[key] for key in {"schedule_type", "cron_expression"} & update_data.keys()
    )
    enabling = bool(update_data.get("is_enabled")) and not plan.is_enabled
    for k, v in update_data.items():
        setattr(plan, k, v)

    # 切换为 webhook 时自动生成 secret
    if body.schedule_type == ScheduleType.webhook and not plan.webhook_secret:
        plan.generate_webhook_secret()
    if plan.schedule_type != ScheduleType.cron:
        plan.next_run_at = None
    elif cron_config_changed or (plan.is_enabled and (enabling or plan.next_run_at is None)):
        plan.next_run_at = _calc_next_run(plan.cron_expression)

    await db.commit()
    await db.refresh(plan)
    return plan


@router.delete("/plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_plan(
    plan_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    plan = await db.get(TestPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, user, plan.project_id, ProjectRole.editor)
    await db.delete(plan)
    await db.commit()


@router.post("/plans/batch/delete", response_model=PlanBatchOpOut)
async def batch_delete_plans(
    body: PlanBatchDeleteIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    requested_ids = list(dict.fromkeys(body.plan_ids))
    rows = (await db.execute(select(TestPlan).where(TestPlan.id.in_(requested_ids)))).scalars().all()
    for plan in rows:
        await assert_project_access(db, current_user, plan.project_id, ProjectRole.editor)
    found_ids = {row.id for row in rows}
    skipped_ids = [pid for pid in requested_ids if pid not in found_ids]
    for plan in rows:
        await db.delete(plan)
    await db.commit()
    return PlanBatchOpOut(
        requested=len(requested_ids),
        processed=len(rows),
        skipped_ids=skipped_ids,
    )


@router.post("/plans/batch/toggle", response_model=PlanBatchOpOut)
async def batch_toggle_plans(
    body: PlanBatchToggleIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    requested_ids = list(dict.fromkeys(body.plan_ids))
    rows = (await db.execute(select(TestPlan).where(TestPlan.id.in_(requested_ids)))).scalars().all()
    for plan in rows:
        await assert_project_access(db, current_user, plan.project_id, ProjectRole.editor)
    found_ids = {row.id for row in rows}
    skipped_ids = [pid for pid in requested_ids if pid not in found_ids]
    changed: list[int] = []
    for plan in rows:
        if plan.is_enabled != body.is_enabled:
            if body.is_enabled and plan.schedule_type == ScheduleType.cron:
                plan.next_run_at = _calc_next_run(plan.cron_expression)
            plan.is_enabled = body.is_enabled
            changed.append(plan.id)
        else:
            skipped_ids.append(plan.id)
    await db.commit()
    return PlanBatchOpOut(
        requested=len(requested_ids),
        processed=len(changed),
        skipped_ids=skipped_ids,
    )


@router.post("/plans/{plan_id}/run", response_model=PlanRunOut, status_code=status.HTTP_202_ACCEPTED)
async def trigger_plan_run(
    plan_id: int,
    body: PlanRunTrigger,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    plan = await db.get(TestPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, current_user, plan.project_id, ProjectRole.editor)
    if not plan.suite_ids:
        raise HTTPException(status_code=400, detail="计划中没有测试套件")

    context = await request_execution_context(
        db, plan.project_id, body.env_id if body.env_id is not None else plan.env_id, body.extra_vars
    )
    plan_run = PlanRun(
        plan_id=plan_id,
        triggered_by=current_user.id,
        trace_id=get_trace_id() or None,
        trigger_type=TriggerType.manual,
        status=PlanRunStatus.pending,
    )
    queue = await resolve_plan_execution_queue(db, plan)
    await stage_execution(
        db,
        task_name="run_test_plan",
        run=plan_run,
        project_id=plan.project_id,
        extra_vars=context.variables,
        queue=queue,
    )
    await db.commit()
    wake_dispatcher()
    await db.refresh(plan_run)
    return plan_run


@router.post("/plans/webhook", response_model=PlanRunOut, status_code=status.HTTP_202_ACCEPTED)
async def webhook_trigger(
    body: WebhookTriggerRequest,
    x_webhook_secret: str = Header(...),
    db: AsyncSession = Depends(get_db),
):
    """Webhook 触发执行（无需登录，通过 secret 认证）"""
    plan = await db.get(TestPlan, body.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    if plan.schedule_type != ScheduleType.webhook:
        raise HTTPException(status_code=400, detail="该计划不支持 Webhook 触发")
    if not plan.webhook_secret or plan.webhook_secret != x_webhook_secret:
        raise HTTPException(status_code=403, detail="Webhook Secret 验证失败")
    if not plan.is_enabled:
        raise HTTPException(status_code=409, detail="测试计划已禁用，无法通过 Webhook 触发")
    if not plan.suite_ids:
        raise HTTPException(status_code=400, detail="计划中没有测试套件")
    project = await db.get(Project, plan.project_id)
    if not project or project.status == "archived":
        raise HTTPException(status_code=409, detail="项目已归档，无法触发执行")

    env_id = body.env_id if body.env_id is not None else plan.env_id
    context = await request_execution_context(db, plan.project_id, env_id, body.extra_vars)
    plan_run = PlanRun(
        plan_id=plan.id,
        triggered_by=None,
        trace_id=get_trace_id() or None,
        trigger_type=TriggerType.webhook,
        status=PlanRunStatus.pending,
    )
    queue = await resolve_plan_execution_queue(db, plan)
    await stage_execution(
        db,
        task_name="run_test_plan",
        run=plan_run,
        project_id=plan.project_id,
        extra_vars=context.variables,
        queue=queue,
    )
    await db.commit()
    wake_dispatcher()
    await db.refresh(plan_run)
    return plan_run


@router.get("/plan-runs", response_model=list[PlanRunOut])
async def list_plan_runs(
    plan_id: int | None = Query(None),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = scope_to_visible_projects(
        select(PlanRun).join(TestPlan, PlanRun.plan_id == TestPlan.id),
        TestPlan.project_id,
        _,
    ).order_by(PlanRun.created_at.desc())
    if plan_id is not None:
        q = q.where(PlanRun.plan_id == plan_id)
    result = await db.execute(q.offset(offset).limit(limit))
    return result.scalars().all()


@router.get("/plan-runs/{run_id}", response_model=PlanRunOut)
async def get_plan_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    plan_run = await db.get(PlanRun, run_id)
    if not plan_run:
        raise HTTPException(status_code=404, detail="计划执行记录不存在")
    plan = await db.get(TestPlan, plan_run.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, _, plan.project_id, ProjectRole.viewer)
    return plan_run


@router.get("/plan-runs/{run_id}/sub-runs", response_model=PlanSubRunsPageOut)
async def get_plan_run_sub_runs(
    run_id: int,
    limit: int = Query(50, ge=1, le=500, description="单页最大子套件数量"),
    offset: int = Query(0, ge=0, description="子套件偏移量"),
    status_filter: str | None = Query(None, description="子套件状态过滤"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    plan_run = await db.get(PlanRun, run_id)
    if not plan_run:
        raise HTTPException(status_code=404, detail="计划执行记录不存在")
    plan = await db.get(TestPlan, plan_run.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, user, plan.project_id, ProjectRole.viewer)

    raw_items = list(plan_run.suite_run_ids or [])
    summary = PlanSubRunsSummary(
        total=len(raw_items),
        pending=sum(1 for item in raw_items if item.get("status") == "pending"),
        passed=sum(1 for item in raw_items if item.get("status") == "passed"),
        failed=sum(1 for item in raw_items if item.get("status") == "failed"),
        error=sum(1 for item in raw_items if item.get("status") == "error"),
        running=sum(1 for item in raw_items if item.get("status") == "running"),
        skipped=sum(1 for item in raw_items if item.get("status") == "skipped"),
    )

    filtered_items = raw_items
    if status_filter:
        filtered_items = [item for item in filtered_items if item.get("status") == status_filter]

    paged_items = filtered_items[offset : offset + limit]

    return PlanSubRunsPageOut(
        total=len(filtered_items),
        offset=offset,
        limit=limit,
        items=paged_items,
        summary=summary,
    )


def _calc_next_run(cron_expression: str | None):
    try:
        return next_plan_time(cron_expression)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
