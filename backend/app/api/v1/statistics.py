from datetime import datetime, timedelta, timezone
import csv
from io import StringIO
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, case as sql_case
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.cache_decorator import cached_json
from app.core.database import get_db
from app.core.redis_client import delete_json_cache_pattern, get_json_cache, set_json_cache
import logging
from app.models.case import TestCase, TestRun, RunStatus, CaseType
from app.models.defect import Defect
from app.models.plan import TestPlan, PlanRun, PlanRunStatus
from app.models.suite import TestSuite, SuiteRun, SuiteRunStatus
from app.models.project import Module
from app.models.user import User
from app.services.project_scope import scope_to_visible_projects
from app.schemas.statistics import (
    OverviewOut,
    PassRateTrendItem,
    DurationTrendItem,
    FailureTopItem,
    ExecutorTopItem,
    TriggerTypeStatItem,
    AggregateTrendItem,
    CaseTypeDistributionItem,
    ModuleDefectItem,
)

router = APIRouter(tags=["statistics"])
logger = logging.getLogger(__name__)
ExportChart = Literal[
    "pass_rate_trend",
    "duration_trend",
    "failure_top",
    "executor_top",
    "trigger_type",
    "plan_trend",
    "suite_trend",
    "case_type_distribution",
    "module_defects",
]
Aggregate = Literal["daily", "weekly", "monthly"]

# 终态：只统计已结束的执行
_FINISHED = [RunStatus.passed, RunStatus.failed, RunStatus.error]
_PLAN_FINISHED = [PlanRunStatus.passed, PlanRunStatus.failed, PlanRunStatus.error]
_SUITE_FINISHED = [SuiteRunStatus.passed, SuiteRunStatus.failed, SuiteRunStatus.error]
_STATS_CACHE_TTL = 300
_DASHBOARD_TZ = timezone(timedelta(hours=8))


def _since(days: int) -> datetime:
    """近 N 天包含今天，从首个北京时间自然日的零点开始。保留 created_at 的索引查询。"""
    today = datetime.now(_DASHBOARD_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return (today - timedelta(days=days - 1)).astimezone(timezone.utc)


def _cache_key(name: str, **kwargs) -> str:
    items = ":".join(f"{key}={kwargs[key]}" for key in sorted(kwargs))
    return f"atp:stats:{name}:{items}"


def _build_stats_cache_key(name: str, *fields: str):
    def builder(**kwargs) -> str:
        values = {field: kwargs.get(field) for field in fields}
        user = kwargs.get("user") or kwargs.get("_")
        values["user_id"] = getattr(user, "id", None)
        # 总览、排行和趋势使用相同的自然日窗口，统一在北京零点切换缓存。
        values["calendar"] = datetime.now(_DASHBOARD_TZ).strftime("utc8-days-%Y%m%d")
        return _cache_key(name, **values)

    return builder


def _serialize_model(model):
    return model.model_dump()


def _deserialize_model(model_cls):
    return lambda payload: model_cls(**payload)


def _serialize_model_list(items):
    return [item.model_dump() for item in items]


def _deserialize_model_list(model_cls):
    return lambda payload: [model_cls(**item) for item in payload]


async def _safe_get_stats_cache(key: str):
    try:
        value = await get_json_cache(key)
        result = "hit" if value is not None else "miss"
        logger.debug("stats cache %s: %s", result, key)
        try:
            from app.core.metrics import STATS_CACHE

            STATS_CACHE.labels(result=result).inc()
        except Exception:
            pass
        return value
    except Exception:
        logger.exception("Failed to read statistics cache: %s", key)
        try:
            from app.core.metrics import STATS_CACHE

            STATS_CACHE.labels(result="error").inc()
        except Exception:
            pass
        return None


async def _safe_set_stats_cache(key: str, value) -> None:
    try:
        await set_json_cache(key, value, _STATS_CACHE_TTL)
        logger.debug("stats cache write: %s", key)
    except Exception:
        logger.exception("Failed to write statistics cache: %s", key)


async def invalidate_stats_cache() -> None:
    try:
        await delete_json_cache_pattern("atp:stats:*")
    except Exception:
        logger.exception("Failed to invalidate statistics cache")


def _resolve_date_col(created_at_col, aggregate: str):
    """首页趋势统一按北京时间的日、周或自然月分组。"""
    from app.services.date_bucket import date_bucket

    return date_bucket(created_at_col, aggregate, beijing_time=True).label("date")


def _apply_project_filter(stmt, project_id: int | None, user: User):
    stmt = stmt.join(TestCase, TestRun.case_id == TestCase.id).join(Module, TestCase.module_id == Module.id)
    return scope_to_visible_projects(stmt, Module.project_id, user, project_id)


def _apply_run_filters(stmt, project_id: int | None, case_type: CaseType | None, user: User):
    stmt = stmt.join(TestCase, TestRun.case_id == TestCase.id).join(Module, TestCase.module_id == Module.id)
    stmt = scope_to_visible_projects(stmt, Module.project_id, user, project_id)
    if case_type is not None:
        stmt = stmt.where(TestCase.case_type == case_type)
    return stmt


def _apply_plan_run_project_filter(stmt, project_id: int | None, user: User):
    stmt = stmt.join(TestPlan, PlanRun.plan_id == TestPlan.id)
    return scope_to_visible_projects(stmt, TestPlan.project_id, user, project_id)


def _apply_suite_run_project_filter(stmt, project_id: int | None, user: User):
    stmt = stmt.join(TestSuite, SuiteRun.suite_id == TestSuite.id)
    return scope_to_visible_projects(stmt, TestSuite.project_id, user, project_id)


# ── 总览 ────────────────────────────────────────────────
@router.get("/statistics/overview", response_model=OverviewOut)
@cached_json(
    key_builder=_build_stats_cache_key("overview", "project_id", "days", "case_type"),
    serializer=_serialize_model,
    deserializer=_deserialize_model(OverviewOut),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_overview(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
    case_type: CaseType | None = None,
):
    case_q = scope_to_visible_projects(
        select(func.count(TestCase.id), func.sum(sql_case((TestCase.review_status == "pending", 1), else_=0))).join(
            Module, TestCase.module_id == Module.id
        ),
        Module.project_id,
        _,
        project_id,
    )
    if case_type is not None:
        case_q = case_q.where(TestCase.case_type == case_type)
    total_cases, pending_reviews = (await db.execute(case_q)).one()

    since = _since(days)

    run_q = select(
        func.count(TestRun.id),
        func.sum(sql_case((TestRun.status == RunStatus.passed, 1), else_=0)),
    ).where(TestRun.status.in_(_FINISHED), TestRun.created_at >= since)
    run_q = _apply_run_filters(run_q, project_id, case_type, _)
    row = (await db.execute(run_q)).one()
    total_runs = row[0] or 0
    total_passed = row[1] or 0
    pass_rate = round(total_passed / total_runs * 100, 1) if total_runs else 0.0

    recent_q = select(func.count(TestRun.id)).where(
        TestRun.status.in_(_FINISHED),
        TestRun.created_at >= _since(7),
    )
    recent_q = _apply_run_filters(recent_q, project_id, case_type, _)
    recent_runs_7d = (await db.execute(recent_q)).scalar() or 0

    return OverviewOut(
        total_cases=total_cases or 0,
        pending_reviews=pending_reviews or 0,
        total_runs=total_runs,
        pass_rate=pass_rate,
        recent_runs_7d=recent_runs_7d,
    )


# ── 通过率趋势 ──────────────────────────────────────────
@router.get("/statistics/pass-rate-trend", response_model=list[PassRateTrendItem])
@cached_json(
    key_builder=_build_stats_cache_key("pass-rate-trend", "project_id", "days", "case_type", "aggregate"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(PassRateTrendItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_pass_rate_trend(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    case_type: CaseType | None = Query(None),
    aggregate: Aggregate = Query("daily"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    date_col = _resolve_date_col(TestRun.created_at, aggregate)

    stmt = (
        select(
            date_col,
            func.count(TestRun.id).label("total"),
            func.sum(sql_case((TestRun.status == RunStatus.passed, 1), else_=0)).label("passed"),
        )
        .where(TestRun.status.in_(_FINISHED), TestRun.created_at >= since)
        .group_by(date_col)
        .order_by(date_col)
    )

    stmt = _apply_run_filters(stmt, project_id, case_type, _)

    rows = (await db.execute(stmt)).all()
    return [
        PassRateTrendItem(
            date=str(r.date)[:10],
            total=r.total,
            passed=r.passed,
            rate=round(r.passed / r.total * 100, 1) if r.total else 0.0,
        )
        for r in rows
    ]


# ── 执行时长趋势 ────────────────────────────────────────
@router.get("/statistics/duration-trend", response_model=list[DurationTrendItem])
@cached_json(
    key_builder=_build_stats_cache_key("duration-trend", "project_id", "days", "case_type", "aggregate"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(DurationTrendItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_duration_trend(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    case_type: CaseType | None = Query(None),
    aggregate: Aggregate = Query("daily"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    date_col = _resolve_date_col(TestRun.created_at, aggregate)

    stmt = (
        select(
            date_col,
            func.avg(TestRun.duration_ms).label("avg_ms"),
            func.max(TestRun.duration_ms).label("max_ms"),
            func.count(TestRun.id).label("cnt"),
        )
        .where(
            TestRun.status.in_(_FINISHED),
            TestRun.created_at >= since,
            TestRun.duration_ms.isnot(None),
        )
        .group_by(date_col)
        .order_by(date_col)
    )

    stmt = _apply_run_filters(stmt, project_id, case_type, _)

    rows = (await db.execute(stmt)).all()
    return [
        DurationTrendItem(
            date=str(r.date)[:10],
            avg_duration_ms=round(float(r.avg_ms), 0),
            max_duration_ms=int(r.max_ms),
            run_count=r.cnt,
        )
        for r in rows
    ]


# ── 失败 Top N ──────────────────────────────────────────
@router.get("/statistics/failure-top", response_model=list[FailureTopItem])
@cached_json(
    key_builder=_build_stats_cache_key("failure-top", "project_id", "days", "top", "case_type"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(FailureTopItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_failure_top(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    top: int = Query(10, ge=1, le=50),
    case_type: CaseType | None = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    fail_count = func.count(TestRun.id).label("failure_count")

    stmt = (
        select(
            TestCase.id.label("case_id"),
            Module.project_id.label("project_id"),
            TestCase.module_id.label("module_id"),
            TestCase.name.label("case_name"),
            TestCase.case_type.label("case_type"),
            fail_count,
        )
        .join(TestCase, TestRun.case_id == TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .where(
            TestRun.status.in_([RunStatus.failed, RunStatus.error]),
            TestRun.created_at >= since,
        )
        .group_by(TestCase.id, Module.project_id, TestCase.module_id, TestCase.name, TestCase.case_type)
        .order_by(fail_count.desc())
        .limit(top)
    )

    stmt = scope_to_visible_projects(stmt, Module.project_id, _, project_id)
    if case_type is not None:
        stmt = stmt.where(TestCase.case_type == case_type)

    rows = (await db.execute(stmt)).all()
    return [
        FailureTopItem(
            case_id=r.case_id,
            project_id=r.project_id,
            module_id=r.module_id,
            case_name=r.case_name,
            case_type=r.case_type.value if hasattr(r.case_type, "value") else str(r.case_type),
            failure_count=r.failure_count,
        )
        for r in rows
    ]


@router.get("/statistics/executor-top", response_model=list[ExecutorTopItem])
@cached_json(
    key_builder=_build_stats_cache_key("executor-top", "project_id", "days", "top", "case_type"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(ExecutorTopItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_executor_top(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    top: int = Query(10, ge=1, le=50),
    case_type: CaseType | None = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    run_count = func.count(TestRun.id).label("run_count")
    stmt = (
        select(
            User.id.label("user_id"),
            User.username.label("username"),
            run_count,
        )
        .join(User, TestRun.triggered_by == User.id)
        .where(TestRun.status.in_(_FINISHED), TestRun.created_at >= since)
        .group_by(User.id, User.username)
        .order_by(run_count.desc(), User.id.asc())
        .limit(top)
    )
    stmt = _apply_run_filters(stmt, project_id, case_type, _)

    rows = (await db.execute(stmt)).all()
    return [
        ExecutorTopItem(
            user_id=r.user_id,
            username=r.username,
            run_count=r.run_count,
        )
        for r in rows
    ]


@router.get("/statistics/trigger-type-stats", response_model=list[TriggerTypeStatItem])
@cached_json(
    key_builder=_build_stats_cache_key("trigger-type-stats", "project_id", "days"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(TriggerTypeStatItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_trigger_type_stats(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    stmt = (
        select(
            PlanRun.trigger_type.label("trigger_type"),
            func.count(PlanRun.id).label("count"),
        )
        .where(PlanRun.status.in_(_PLAN_FINISHED), PlanRun.created_at >= since)
        .group_by(PlanRun.trigger_type)
        .order_by(func.count(PlanRun.id).desc())
    )
    stmt = _apply_plan_run_project_filter(stmt, project_id, _)

    rows = (await db.execute(stmt)).all()
    return [
        TriggerTypeStatItem(
            trigger_type=r.trigger_type.value if hasattr(r.trigger_type, "value") else str(r.trigger_type),
            count=r.count,
        )
        for r in rows
    ]


@router.get("/statistics/plan-trend", response_model=list[AggregateTrendItem])
@cached_json(
    key_builder=_build_stats_cache_key("plan-trend", "project_id", "days", "aggregate"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(AggregateTrendItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_plan_trend(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    aggregate: Aggregate = Query("daily"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    date_col = _resolve_date_col(PlanRun.created_at, aggregate)
    stmt = (
        select(
            date_col,
            func.count(PlanRun.id).label("total"),
            func.sum(sql_case((PlanRun.status == PlanRunStatus.passed, 1), else_=0)).label("passed"),
        )
        .where(PlanRun.status.in_(_PLAN_FINISHED), PlanRun.created_at >= since)
        .group_by(date_col)
        .order_by(date_col)
    )
    stmt = _apply_plan_run_project_filter(stmt, project_id, _)

    rows = (await db.execute(stmt)).all()
    return [
        AggregateTrendItem(
            date=str(r.date)[:10],
            total=r.total,
            passed=r.passed or 0,
            rate=round((r.passed or 0) / r.total * 100, 1) if r.total else 0.0,
        )
        for r in rows
    ]


@router.get("/statistics/suite-trend", response_model=list[AggregateTrendItem])
@cached_json(
    key_builder=_build_stats_cache_key("suite-trend", "project_id", "days", "aggregate"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(AggregateTrendItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_suite_trend(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    aggregate: Aggregate = Query("daily"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    since = _since(days)
    date_col = _resolve_date_col(SuiteRun.created_at, aggregate)
    stmt = (
        select(
            date_col,
            func.count(SuiteRun.id).label("total"),
            func.sum(sql_case((SuiteRun.status == SuiteRunStatus.passed, 1), else_=0)).label("passed"),
        )
        .where(SuiteRun.status.in_(_SUITE_FINISHED), SuiteRun.created_at >= since)
        .group_by(date_col)
        .order_by(date_col)
    )
    stmt = _apply_suite_run_project_filter(stmt, project_id, _)

    rows = (await db.execute(stmt)).all()
    return [
        AggregateTrendItem(
            date=str(r.date)[:10],
            total=r.total,
            passed=r.passed or 0,
            rate=round((r.passed or 0) / r.total * 100, 1) if r.total else 0.0,
        )
        for r in rows
    ]


# ── 用例类型分布（饼图）─────────────────────────────────
@router.get("/statistics/case-type-distribution", response_model=list[CaseTypeDistributionItem])
@cached_json(
    key_builder=_build_stats_cache_key("case-type-distribution", "project_id", "days"),
    serializer=_serialize_model_list,
    deserializer=_deserialize_model_list(CaseTypeDistributionItem),
    read_cache=_safe_get_stats_cache,
    write_cache=_safe_set_stats_cache,
)
async def get_case_type_distribution(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """按用例类型（api/web/android/...）分组返回执行数 + 通过/失败/错误数 + 通过率，用于看板饼图。"""
    since = _since(days)
    stmt = (
        select(
            TestCase.case_type.label("case_type"),
            func.count(TestRun.id).label("total"),
            func.sum(sql_case((TestRun.status == RunStatus.passed, 1), else_=0)).label("passed"),
            func.sum(sql_case((TestRun.status == RunStatus.failed, 1), else_=0)).label("failed"),
            func.sum(sql_case((TestRun.status == RunStatus.error, 1), else_=0)).label("error"),
        )
        .join(TestCase, TestRun.case_id == TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .where(TestRun.status.in_(_FINISHED), TestRun.created_at >= since)
        .group_by(TestCase.case_type)
        .order_by(func.count(TestRun.id).desc())
    )
    stmt = scope_to_visible_projects(stmt, Module.project_id, _, project_id)

    rows = (await db.execute(stmt)).all()
    return [
        CaseTypeDistributionItem(
            case_type=r.case_type.value if hasattr(r.case_type, "value") else str(r.case_type),
            total=int(r.total or 0),
            passed=int(r.passed or 0),
            failed=int(r.failed or 0),
            error=int(r.error or 0),
            pass_rate=round((r.passed or 0) / r.total * 100, 1) if r.total else 0.0,
        )
        for r in rows
    ]


@router.get("/statistics/module-defects", response_model=list[ModuleDefectItem])
async def get_module_defects(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """按缺陷主用例归属模块统计新增缺陷，缺失关联时按项目保留未分配组。"""
    total = func.count(Defect.id).label("total")
    stmt = (
        select(Defect.project_id, Module.id.label("module_id"), Module.name.label("module_name"), total)
        .select_from(Defect)
        .outerjoin(TestCase, Defect.case_id == TestCase.id)
        .outerjoin(Module, (TestCase.module_id == Module.id) & (Module.project_id == Defect.project_id))
        .where(Defect.created_at >= _since(days))
        .group_by(Defect.project_id, Module.id, Module.name)
        .order_by(total.desc(), Defect.project_id, Module.id)
    )
    stmt = scope_to_visible_projects(stmt, Defect.project_id, _, project_id)
    return [ModuleDefectItem(**row) for row in (await db.execute(stmt)).mappings()]


def _csv_response(filename: str, rows: list[dict]) -> StreamingResponse:
    output = StringIO()
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)

    writer = csv.DictWriter(output, fieldnames=fieldnames or ["empty"])
    writer.writeheader()
    for row in rows:
        writer.writerow(row)

    content = output.getvalue()
    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _dump_items(items) -> list[dict]:
    return [item.model_dump() if hasattr(item, "model_dump") else dict(item) for item in items]


@router.get("/statistics/export/csv")
async def export_statistics_csv(
    chart: ExportChart = Query(...),
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    aggregate: Aggregate = Query("daily"),
    case_type: CaseType | None = Query(None),
    top: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if chart == "pass_rate_trend":
        items = await get_pass_rate_trend(project_id, days, case_type, aggregate, db, _)
    elif chart == "duration_trend":
        items = await get_duration_trend(project_id, days, case_type, aggregate, db, _)
    elif chart == "failure_top":
        items = await get_failure_top(project_id, days, top, case_type, db, _)
    elif chart == "executor_top":
        items = await get_executor_top(project_id, days, top, case_type, db, _)
    elif chart == "trigger_type":
        items = await get_trigger_type_stats(project_id, days, db, _)
    elif chart == "plan_trend":
        items = await get_plan_trend(project_id, days, aggregate, db, _)
    elif chart == "suite_trend":
        items = await get_suite_trend(project_id, days, aggregate, db, _)
    elif chart == "module_defects":
        items = await get_module_defects(project_id, days, db, _)
    else:
        items = await get_case_type_distribution(project_id, days, db, _)

    return _csv_response(f"{chart}.csv", _dump_items(items))
