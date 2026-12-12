"""计划使用 UTC 调度。到期时间是扫描者之间的条件更新依据。"""

import logging
from datetime import datetime, timezone
from typing import Any

from croniter import croniter  # type: ignore[import-untyped]
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tracing import generate_trace_id
from app.models.plan import PlanRun, PlanRunStatus, ScheduleType, TestPlan, TriggerType
from app.models.project import Project
from app.services.execution_context import build_execution_context
from app.services.execution_dispatch import stage_execution
from app.services.execution_routing import resolve_plan_execution_queue

logger = logging.getLogger(__name__)


def next_plan_time(expression: str | None, now: datetime | None = None) -> datetime:
    if not expression or not expression.strip():
        raise ValueError("Cron 表达式不能为空")
    try:
        return croniter(expression, now or datetime.now(timezone.utc)).get_next(datetime)
    except (ValueError, KeyError, OverflowError) as exc:
        raise ValueError("Cron 表达式无效或无法计算下次执行时间") from exc


async def schedule_due_plan(db: AsyncSession, plan: TestPlan, now: datetime) -> bool:
    due = plan.next_run_at
    if not plan.suite_ids or due is None or not plan.is_enabled or plan.schedule_type != ScheduleType.cron:
        return False
    claim = (
        update(TestPlan)
        .where(
            TestPlan.id == plan.id,
            TestPlan.next_run_at == due,
            TestPlan.next_run_at <= now,
            TestPlan.updated_at == plan.updated_at,
            TestPlan.schedule_type == ScheduleType.cron,
            TestPlan.is_enabled.is_(True),
            TestPlan.project_id.in_(select(Project.id).where(Project.status == "active")),
        )
        .execution_options(synchronize_session=False)
    )
    try:
        next_at = next_plan_time(plan.cron_expression, now)
    except ValueError:
        disabled = await db.execute(claim.values(is_enabled=False, next_run_at=None))
        if getattr(disabled, "rowcount", 0) == 1:
            logger.warning("Disabled invalid Cron schedule for plan %s", plan.id)
        return False

    context = await build_execution_context(db, plan.project_id, plan.env_id, {})
    queue = await resolve_plan_execution_queue(db, plan)
    result = await db.execute(claim.values(next_run_at=next_at))
    if getattr(result, "rowcount", 0) != 1:
        return False
    run = PlanRun(
        plan_id=plan.id,
        triggered_by=None,
        trace_id=generate_trace_id(),
        trigger_type=TriggerType.cron,
        status=PlanRunStatus.pending,
    )
    await stage_execution(
        db, task_name="run_test_plan", run=run, project_id=plan.project_id, extra_vars=context.variables, queue=queue
    )
    return True


async def scan_due_plans(session_factory: Any) -> None:
    now = datetime.now(timezone.utc)
    async with session_factory() as db:
        ids = (
            (
                await db.execute(
                    select(TestPlan.id)
                    .join(Project, Project.id == TestPlan.project_id)
                    .where(
                        Project.status == "active",
                        TestPlan.schedule_type == ScheduleType.cron,
                        TestPlan.is_enabled.is_(True),
                        TestPlan.next_run_at <= now,
                    )
                )
            )
            .scalars()
            .all()
        )
    for plan_id in ids:
        try:
            async with session_factory() as db:
                plan = await db.get(TestPlan, plan_id)
                if plan is None or plan.next_run_at is None:
                    continue
                due = plan.next_run_at
                if (due if due.tzinfo else due.replace(tzinfo=timezone.utc)) > now:
                    continue
                await schedule_due_plan(db, plan, now)
                await db.commit()
        except Exception:
            # 单个计划失败时回滚并保留到期时间，后续计划仍可调度。
            logger.error("Schedule transaction failed for plan %s", plan_id)
