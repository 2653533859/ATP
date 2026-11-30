"""Project-level report center APIs."""

from __future__ import annotations

from difflib import SequenceMatcher
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case as sql_case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user
from app.core.database import get_db
from app.models.case import CaseType, RunStatus, StepResult, TestCase, TestRun
from app.models.defect import Defect
from app.models.project import Module
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.reports import (
    ReportCompareMetric,
    ReportCompareOut,
    ReportCompareStepRow,
    ReportCompareStepSide,
    ReportCompareStepSummary,
    ReportCaseTypeItem,
    ReportOverviewOut,
    ReportRunItem,
    ReportRunSnapshot,
    ReportTrendItem,
)
from app.services.project_scope import scope_to_visible_projects
from app.services.date_bucket import date_bucket

router = APIRouter(tags=["测试报告"])

_FINISHED_STATUSES = {RunStatus.passed, RunStatus.failed, RunStatus.error}
_ACTIVE_DEFECT_STATUSES = {"open", "in_progress", "reopened"}
_SENSITIVE_PATTERN = re.compile(
    r"(?i)(authorization|cookie|set-cookie|password|passwd|token|secret|api[_-]?key)\s*[:=]\s*(?:bearer\s+)?[^,;\n]+"
)


def _value(value: Any) -> str:
    return str(getattr(value, "value", value))


def _safe_error(value: Any, limit: int = 500) -> str | None:
    if value is None:
        return None
    text = _SENSITIVE_PATTERN.sub(lambda match: f"{match.group(1)}=[REDACTED]", str(value))
    return text[:limit]


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def _quality_score(
    pass_rate: float, coverage_rate: float, open_defects: int, total_cases: int, total_runs: int
) -> tuple[float, float]:
    """Return transparent rule-based quality score and defect health percentage."""
    if total_runs == 0:
        return 0.0, 100.0 if open_defects == 0 else 0.0
    defect_health = max(0.0, 100.0 - min(open_defects / max(total_cases, 1), 1.0) * 100.0)
    score = pass_rate * 0.6 + coverage_rate * 0.25 + defect_health * 0.15
    return round(score, 1), round(defect_health, 1)


def _project_run_query(project_id: int | None, user: User):
    stmt = select(TestRun).join(TestCase, TestRun.case_id == TestCase.id).join(Module, TestCase.module_id == Module.id)
    return scope_to_visible_projects(stmt, Module.project_id, user, project_id)


async def _ensure_project_access(db: AsyncSession, user: User, project_id: int | None) -> None:
    if project_id is not None:
        await assert_project_access(db, user, project_id, ProjectRole.viewer)


async def _load_run_snapshot(db: AsyncSession, user: User, run_id: int) -> ReportRunSnapshot:
    result = await db.execute(
        select(TestRun, TestCase.name, TestCase.case_type, Module.project_id)
        .join(TestCase, TestRun.case_id == TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .where(TestRun.id == run_id)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    run, case_name, case_type, project_id = row
    await assert_project_access(db, user, project_id, ProjectRole.viewer)
    if run.status not in _FINISHED_STATUSES:
        raise HTTPException(status_code=409, detail="只能对已完成的执行记录进行报告对比")
    steps_result = await db.execute(select(StepResult.status).where(StepResult.run_id == run.id))
    statuses = [_value(value) for value in steps_result.scalars().all()]
    if not statuses:
        child_steps_result = await db.execute(
            select(StepResult.status)
            .join(TestRun, StepResult.run_id == TestRun.id)
            .where(TestRun.parent_run_id == run.id)
        )
        statuses = [_value(value) for value in child_steps_result.scalars().all()]
    passed_steps = statuses.count(RunStatus.passed.value)
    failed_steps = statuses.count(RunStatus.failed.value)
    error_steps = statuses.count(RunStatus.error.value)
    return ReportRunSnapshot(
        id=run.id,
        project_id=project_id,
        case_id=run.case_id,
        case_name=str(case_name),
        case_type=_value(case_type),
        status=_value(run.status),
        duration_ms=run.duration_ms,
        total_steps=len(statuses),
        passed_steps=passed_steps,
        failed_steps=failed_steps,
        error_steps=error_steps,
        error_message=_safe_error(run.error_message),
        created_at=run.created_at,
    )


def _compare_metrics(baseline: ReportRunSnapshot, current: ReportRunSnapshot) -> list[ReportCompareMetric]:
    values = (
        ("duration_ms", "执行时长", baseline.duration_ms or 0, current.duration_ms or 0, "ms"),
        ("total_steps", "步骤数", baseline.total_steps, current.total_steps, "步"),
        ("failed_steps", "失败步骤", baseline.failed_steps, current.failed_steps, "步"),
        ("error_steps", "异常步骤", baseline.error_steps, current.error_steps, "步"),
    )
    return [
        ReportCompareMetric(
            key=key,
            label=label,
            baseline=float(old),
            current=float(new),
            delta=float(new - old),
            unit=unit,
        )
        for key, label, old, new, unit in values
    ]


@router.get("/reports/overview", response_model=ReportOverviewOut)
async def get_report_overview(
    project_id: int | None = Query(default=None, ge=1),
    days: int = Query(default=30, ge=1, le=365),
    recent_limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project_access(db, user, project_id)
    since = _since(days)

    case_query = scope_to_visible_projects(
        select(func.count(TestCase.id)).join(Module, TestCase.module_id == Module.id),
        Module.project_id,
        user,
        project_id,
    )
    total_cases = int((await db.execute(case_query)).scalar_one() or 0)

    run_base = _project_run_query(project_id, user).where(
        TestRun.status.in_(_FINISHED_STATUSES),
        TestRun.created_at >= since,
    )
    run_subquery = run_base.subquery("finished_runs")
    run_columns = run_subquery.c
    run_summary = await db.execute(
        select(
            func.count(run_columns.id).label("total"),
            func.sum(sql_case((run_columns.status == RunStatus.passed, 1), else_=0)).label("passed"),
            func.sum(sql_case((run_columns.status == RunStatus.failed, 1), else_=0)).label("failed"),
            func.sum(sql_case((run_columns.status == RunStatus.error, 1), else_=0)).label("error"),
            func.avg(run_columns.duration_ms).label("avg_duration"),
            func.count(func.distinct(run_columns.case_id)).label("executed_cases"),
        ).select_from(run_subquery)
    )
    summary = run_summary.one()
    total_runs = int(summary.total or 0)
    passed_runs = int(summary.passed or 0)
    failed_runs = int(summary.failed or 0)
    error_runs = int(summary.error or 0)
    executed_cases = int(summary.executed_cases or 0)
    pass_rate = round(passed_runs / total_runs * 100, 1) if total_runs else 0.0
    coverage_rate = round(executed_cases / total_cases * 100, 1) if total_cases else 0.0
    avg_duration = round(float(summary.avg_duration), 0) if summary.avg_duration is not None else None

    case_type_query = (
        select(
            TestCase.case_type.label("case_type"),
            func.count(TestRun.id).label("total"),
            func.sum(sql_case((TestRun.status == RunStatus.passed, 1), else_=0)).label("passed"),
            func.sum(sql_case((TestRun.status == RunStatus.failed, 1), else_=0)).label("failed"),
            func.sum(sql_case((TestRun.status == RunStatus.error, 1), else_=0)).label("error"),
        )
        .select_from(TestRun)
        .join(TestCase, TestRun.case_id == TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .where(TestRun.status.in_(_FINISHED_STATUSES), TestRun.created_at >= since)
    )
    case_type_query = scope_to_visible_projects(case_type_query, Module.project_id, user, project_id)
    case_type_rows = (await db.execute(case_type_query.group_by(TestCase.case_type).order_by(TestCase.case_type))).all()
    case_type_stats = [
        ReportCaseTypeItem(
            case_type=_value(row.case_type),
            total_runs=int(row.total or 0),
            passed_runs=int(row.passed or 0),
            failed_runs=int(row.failed or 0),
            error_runs=int(row.error or 0),
            pass_rate=round((row.passed or 0) / row.total * 100, 1) if row.total else 0.0,
        )
        for row in case_type_rows
    ]

    defect_query = select(func.count(Defect.id)).where(Defect.status.in_(_ACTIVE_DEFECT_STATUSES))
    defect_query = scope_to_visible_projects(defect_query, Defect.project_id, user, project_id)
    open_defects = int((await db.execute(defect_query)).scalar_one() or 0)
    quality_score, defect_health = _quality_score(pass_rate, coverage_rate, open_defects, total_cases, total_runs)

    date_col = date_bucket(run_columns.created_at, "daily").label("date")
    trend_query = (
        select(
            date_col,
            func.count(run_columns.id).label("total"),
            func.sum(sql_case((run_columns.status == RunStatus.passed, 1), else_=0)).label("passed"),
            func.sum(sql_case((run_columns.status == RunStatus.failed, 1), else_=0)).label("failed"),
            func.sum(sql_case((run_columns.status == RunStatus.error, 1), else_=0)).label("error"),
            func.avg(run_columns.duration_ms).label("avg_duration"),
        )
        .select_from(run_subquery)
        .group_by(date_col)
        .order_by(date_col)
    )
    trend_rows = (await db.execute(trend_query)).all()
    trend = [
        ReportTrendItem(
            date=str(row.date)[:10],
            total=int(row.total or 0),
            passed=int(row.passed or 0),
            failed=int(row.failed or 0),
            error=int(row.error or 0),
            pass_rate=round((row.passed or 0) / row.total * 100, 1) if row.total else 0.0,
            avg_duration_ms=round(float(row.avg_duration), 0) if row.avg_duration is not None else None,
        )
        for row in trend_rows
    ]

    recent_query = (
        select(TestRun, TestCase.name, TestCase.case_type, Module.project_id)
        .join(TestCase, TestRun.case_id == TestCase.id)
        .join(Module, TestCase.module_id == Module.id)
        .where(TestRun.status.in_(_FINISHED_STATUSES), TestRun.created_at >= since)
    )
    recent_query = scope_to_visible_projects(recent_query, Module.project_id, user, project_id)
    recent_rows = (await db.execute(recent_query.order_by(TestRun.created_at.desc()).limit(recent_limit))).all()
    recent_runs = [
        ReportRunItem(
            id=run.id,
            project_id=run_project_id,
            case_id=run.case_id,
            case_name=str(case_name),
            case_type=_value(case_type),
            status=_value(run.status),
            duration_ms=run.duration_ms,
            error_message=_safe_error(run.error_message),
            created_at=run.created_at,
        )
        for run, case_name, case_type, run_project_id in recent_rows
    ]

    return ReportOverviewOut(
        project_id=project_id,
        days=days,
        total_cases=total_cases,
        executed_cases=executed_cases,
        coverage_rate=coverage_rate,
        total_runs=total_runs,
        passed_runs=passed_runs,
        failed_runs=failed_runs,
        error_runs=error_runs,
        pass_rate=pass_rate,
        avg_duration_ms=avg_duration,
        open_defects=open_defects,
        defect_health_rate=defect_health,
        quality_score=quality_score,
        trend=trend,
        case_type_stats=case_type_stats,
        recent_runs=recent_runs,
    )


_FAILING_STEP_STATUSES = {RunStatus.failed.value, RunStatus.error.value}


async def _load_compare_steps(db: AsyncSession, run_id: int) -> list[StepResult]:
    if not callable(getattr(db, "execute", None)):
        return []
    result = await db.execute(
        select(StepResult).where(StepResult.run_id == run_id).order_by(StepResult.step_index.asc(), StepResult.id.asc())
    )
    steps = list(result.scalars().all())
    if steps:
        return steps
    # Parameterized / matrix parent runs store StepResult rows on child runs
    child_result = await db.execute(
        select(StepResult)
        .join(TestRun, StepResult.run_id == TestRun.id)
        .where(TestRun.parent_run_id == run_id)
        .order_by(TestRun.iteration_index.asc(), TestRun.id.asc(), StepResult.step_index.asc(), StepResult.id.asc())
    )
    child_steps = list(child_result.scalars().all())
    if child_steps:
        run_group_map: dict[int, int] = {}
        for step in child_steps:
            step_run_id = getattr(step, "run_id", None)
            group_key = int(step_run_id) if step_run_id is not None else -1
            group_idx = run_group_map.setdefault(group_key, len(run_group_map))
            try:
                setattr(step, "_compare_group", group_idx)
            except AttributeError:
                pass
    return child_steps


def _step_to_compare_side(step: StepResult, fallback_index: int) -> ReportCompareStepSide:
    step_name = str(getattr(step, "name", "") or f"Step {fallback_index}").strip()
    raw_idx = getattr(step, "step_index", None)
    step_index = fallback_index if raw_idx is None else int(raw_idx)
    return ReportCompareStepSide(
        id=getattr(step, "id", None),
        step_index=step_index,
        step_name=step_name or f"Step {fallback_index}",
        status=_value(getattr(step, "status", RunStatus.passed.value)),
        duration_ms=getattr(step, "duration_ms", None),
        error_message=_safe_error(getattr(step, "error_message", None), limit=300),
    )


def _classify_pair_change(base_status: str, current_status: str) -> str:
    base_fail = base_status in _FAILING_STEP_STATUSES
    curr_fail = current_status in _FAILING_STEP_STATUSES
    if not base_fail and curr_fail:
        return "regressed"
    if base_fail and not curr_fail:
        return "fixed"
    if base_fail and curr_fail:
        return "still_failing"
    if base_status != current_status:
        return "status_changed"
    return "unchanged"


def _build_step_diffs(
    base_steps: list[StepResult],
    current_steps: list[StepResult],
) -> tuple[ReportCompareStepSummary, list[ReportCompareStepRow]]:
    rows: list[ReportCompareStepRow] = []
    counts = {
        "regressed": 0,
        "fixed": 0,
        "still_failing": 0,
        "status_changed": 0,
        "unchanged": 0,
        "added": 0,
        "removed": 0,
    }
    order = 0

    def append_pair(b_step: StepResult, c_step: StepResult) -> None:
        nonlocal order
        order += 1
        base_side = _step_to_compare_side(b_step, order)
        curr_side = _step_to_compare_side(c_step, order)
        change = _classify_pair_change(base_side.status, curr_side.status)
        counts[change] += 1
        delta_ms = (
            int(curr_side.duration_ms) - int(base_side.duration_ms)
            if base_side.duration_ms is not None and curr_side.duration_ms is not None
            else None
        )
        rows.append(
            ReportCompareStepRow(
                step_order=order,
                step_name=curr_side.step_name or base_side.step_name,
                change=change,
                name_changed=base_side.step_name != curr_side.step_name,
                duration_delta_ms=delta_ms,
                base=base_side,
                current=curr_side,
            )
        )

    def append_removed(b_step: StepResult) -> None:
        nonlocal order
        order += 1
        base_side = _step_to_compare_side(b_step, order)
        counts["removed"] += 1
        rows.append(
            ReportCompareStepRow(
                step_order=order,
                step_name=base_side.step_name,
                change="removed",
                name_changed=False,
                duration_delta_ms=None,
                base=base_side,
                current=None,
            )
        )

    def append_added(c_step: StepResult) -> None:
        nonlocal order
        order += 1
        curr_side = _step_to_compare_side(c_step, order)
        counts["added"] += 1
        rows.append(
            ReportCompareStepRow(
                step_order=order,
                step_name=curr_side.step_name,
                change="added",
                name_changed=False,
                duration_delta_ms=None,
                base=None,
                current=curr_side,
            )
        )

    def diff_slice(b_slice: list[StepResult], c_slice: list[StepResult]) -> None:
        base_names = [str(getattr(item, "name", "") or "").strip() for item in b_slice]
        curr_names = [str(getattr(item, "name", "") or "").strip() for item in c_slice]
        matcher = SequenceMatcher(None, base_names, curr_names, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                for b_idx, c_idx in zip(range(i1, i2), range(j1, j2)):
                    append_pair(b_slice[b_idx], c_slice[c_idx])
            elif tag == "replace":
                pair_len = min(i2 - i1, j2 - j1)
                for offset in range(pair_len):
                    append_pair(b_slice[i1 + offset], c_slice[j1 + offset])
                for b_idx in range(i1 + pair_len, i2):
                    append_removed(b_slice[b_idx])
                for c_idx in range(j1 + pair_len, j2):
                    append_added(c_slice[c_idx])
            elif tag == "delete":
                for b_idx in range(i1, i2):
                    append_removed(b_slice[b_idx])
            elif tag == "insert":
                for c_idx in range(j1, j2):
                    append_added(c_slice[c_idx])

    has_grouped_steps = any(getattr(s, "_compare_group", None) is not None for s in (*base_steps, *current_steps))
    if not has_grouped_steps:
        diff_slice(base_steps, current_steps)
    else:

        def _split_groups(items: list[StepResult]) -> list[list[StepResult]]:
            grouped: list[list[StepResult]] = []
            index_by_key: dict[Any, int] = {}
            for item in items:
                key = getattr(item, "_compare_group", 0)
                pos = index_by_key.get(key)
                if pos is None:
                    pos = len(grouped)
                    index_by_key[key] = pos
                    grouped.append([])
                grouped[pos].append(item)
            return grouped

        base_groups = _split_groups(base_steps)
        curr_groups = _split_groups(current_steps)
        for idx in range(max(len(base_groups), len(curr_groups))):
            b_slice = base_groups[idx] if idx < len(base_groups) else []
            c_slice = curr_groups[idx] if idx < len(curr_groups) else []
            if b_slice and c_slice:
                diff_slice(b_slice, c_slice)
            elif b_slice:
                for b_item in b_slice:
                    append_removed(b_item)
            elif c_slice:
                for c_item in c_slice:
                    append_added(c_item)

    return ReportCompareStepSummary(**counts), rows


@router.get("/reports/compare", response_model=ReportCompareOut)
async def compare_report_runs(
    baseline_run_id: int = Query(..., ge=1),
    current_run_id: int = Query(..., ge=1),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if baseline_run_id == current_run_id:
        raise HTTPException(status_code=422, detail="基线运行和当前运行不能相同")
    baseline = await _load_run_snapshot(db, user, baseline_run_id)
    current = await _load_run_snapshot(db, user, current_run_id)
    if baseline.project_id != current.project_id:
        raise HTTPException(status_code=400, detail="只能比较同一项目的执行记录")
    if baseline.case_id != current.case_id:
        raise HTTPException(status_code=400, detail="只能比较同一用例的执行记录")
    metrics = _compare_metrics(baseline, current)
    base_steps = await _load_compare_steps(db, baseline_run_id)
    current_steps = await _load_compare_steps(db, current_run_id)
    step_summary, step_diffs = _build_step_diffs(base_steps, current_steps)
    has_regression = (
        current.status != RunStatus.passed.value
        or step_summary.regressed > 0
        or current.failed_steps + current.error_steps > baseline.failed_steps + baseline.error_steps
        or (
            baseline.duration_ms is not None
            and baseline.duration_ms > 0
            and current.duration_ms is not None
            and current.duration_ms > baseline.duration_ms * 1.2
        )
    )
    return ReportCompareOut(
        project_id=baseline.project_id,
        baseline=baseline,
        current=current,
        metrics=metrics,
        has_regression=has_regression,
        step_summary=step_summary,
        step_diffs=step_diffs,
    )
