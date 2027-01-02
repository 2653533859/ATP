"""Hermes 包 - 共享指标统计、候选证据构建与会话状态辅助。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, time, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.models.hermes import HermesSession
from app.models.user import User
from app.schemas.hermes import HermesQueryIn
from app.schemas.hermes_orchestration import HermesPlannerDecisionOut
from app.services.hermes import (
    HERMES_EVALUATION_SET,
    HERMES_EVALUATION_SET_ID,
    HERMES_EVALUATION_SET_VERSION,
    HermesCandidate,
)


def _updated_bounds(body: HermesQueryIn) -> tuple[datetime | None, datetime | None]:
    start = datetime.combine(body.updated_from, time.min, tzinfo=timezone.utc) if body.updated_from else None
    end = (
        datetime.combine(body.updated_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        if body.updated_to
        else None
    )
    return start, end


def _enum_value(value: object) -> str:
    return str(getattr(value, "value", value))


def _safe_increment(value: object, amount: int) -> int:
    try:
        current = int(value) if isinstance(value, (int, str)) else 0
    except (TypeError, ValueError):
        current = 0
    return max(0, current) + max(0, amount)


def _safe_metric_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return 0
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, number) if number == number and number != float("inf") else 0


def _record_planner_metrics(session: HermesSession, planner: HermesPlannerDecisionOut) -> None:
    """Merge bounded planner telemetry into one project's user-scoped session."""

    if planner.validation == "not_attempted":
        return
    metrics = dict(session.metrics) if isinstance(session.metrics, dict) else {}
    metrics["planner_attempts"] = _safe_increment(metrics.get("planner_attempts"), 1)
    metrics["planner_model_calls"] = _safe_increment(metrics.get("planner_model_calls"), planner.model_calls)
    metrics["planner_latency_ms_total"] = _safe_increment(metrics.get("planner_latency_ms_total"), planner.latency_ms)
    if planner.usage_available:
        metrics["planner_usage_calls"] = _safe_increment(metrics.get("planner_usage_calls"), 1)
        metrics["planner_input_tokens"] = _safe_increment(
            metrics.get("planner_input_tokens"), planner.input_tokens or 0
        )
        metrics["planner_output_tokens"] = _safe_increment(
            metrics.get("planner_output_tokens"), planner.output_tokens or 0
        )
        metrics["planner_total_tokens"] = _safe_increment(
            metrics.get("planner_total_tokens"), planner.total_tokens or 0
        )
    if planner.fallback_reason:
        raw_reasons = metrics.get("planner_fallback_reasons")
        reasons = dict(raw_reasons) if isinstance(raw_reasons, dict) else {}
        reasons[planner.fallback_reason] = _safe_increment(reasons.get(planner.fallback_reason), 1)
        metrics["planner_fallback_reasons"] = reasons
    if planner.estimated_cost is not None and planner.currency:
        raw_costs = metrics.get("planner_cost_by_currency")
        costs = dict(raw_costs) if isinstance(raw_costs, dict) else {}
        costs[planner.currency] = round(
            _safe_metric_float(costs.get(planner.currency)) + planner.estimated_cost,
            8,
        )
        metrics["planner_cost_by_currency"] = costs
        metrics["planner_priced_calls"] = _safe_increment(metrics.get("planner_priced_calls"), 1)
    session.metrics = metrics


def _record_evaluation_metrics(session: HermesSession, evaluation: dict[str, object] | None) -> None:
    """Persist current-set latest case scores independently from bounded message history."""

    if evaluation is None:
        return
    case_id = evaluation.get("case_id")
    scores = evaluation.get("scores")
    if (
        evaluation.get("set_id") != HERMES_EVALUATION_SET_ID
        or evaluation.get("set_version") != HERMES_EVALUATION_SET_VERSION
        or not isinstance(case_id, str)
        or case_id not in {item["id"] for item in HERMES_EVALUATION_SET}
        or not isinstance(scores, dict)
    ):
        return
    safe_scores = {
        metric: value
        for metric in ("tool_selection", "citation_relevance", "answer_completeness", "refusal_correctness")
        if isinstance((value := scores.get(metric)), bool) or value is None
    }
    if "refusal_correctness" not in safe_scores or not isinstance(safe_scores["refusal_correctness"], bool):
        return
    metrics = dict(session.metrics) if isinstance(session.metrics, dict) else {}
    raw_results = metrics.get("evaluation_results")
    if (
        isinstance(raw_results, dict)
        and raw_results.get("set_id") == HERMES_EVALUATION_SET_ID
        and raw_results.get("set_version") == HERMES_EVALUATION_SET_VERSION
    ):
        cases = dict(raw_results.get("cases")) if isinstance(raw_results.get("cases"), dict) else {}
        run_count = _safe_increment(raw_results.get("run_count"), 1)
    else:
        cases = {}
        run_count = 1
    cases[case_id] = safe_scores
    metrics["evaluation_results"] = {
        "set_id": HERMES_EVALUATION_SET_ID,
        "set_version": HERMES_EVALUATION_SET_VERSION,
        "run_count": run_count,
        "cases": cases,
    }
    session.metrics = metrics


def _knowledge_candidates(rows: Sequence[Any], project_id: int) -> list[HermesCandidate]:
    return [
        HermesCandidate(
            source_type="knowledge",
            source_id=entry.id,
            project_id=entry.project_id,
            title=entry.title,
            body="\n".join(value for value in (entry.summary, entry.content) if value),
            source_ref=entry.source_ref or f"KNOWLEDGE-{entry.id}",
            path=f"/knowledge?project_id={project_id}&knowledge_id={entry.id}",
            tags=tuple(entry.tags or []),
            updated_at=entry.updated_at or entry.created_at,
        )
        for entry, _project_name in rows
    ]


def _requirement_candidates(rows: Sequence[Any], project_id: int) -> list[HermesCandidate]:
    return [
        HermesCandidate(
            source_type="requirement",
            source_id=requirement.id,
            project_id=requirement.project_id,
            title=requirement.title,
            body="\n".join(
                value
                for value in (
                    requirement.description,
                    " ".join(str(item.get("text", "")) for item in (requirement.acceptance_criteria or [])),
                )
                if value
            ),
            source_ref=requirement.requirement_code or f"REQ-{requirement.id}",
            path=f"/requirements?project_id={project_id}&requirement_id={requirement.id}",
            tags=(requirement.priority, requirement.status),
            updated_at=requirement.updated_at or requirement.created_at,
        )
        for requirement, _project_name in rows
    ]


def _case_candidates(rows: Sequence[Any]) -> list[HermesCandidate]:
    return [
        HermesCandidate(
            source_type="case",
            source_id=case.id,
            project_id=module.project_id,
            title=case.name,
            body="\n".join(
                value
                for value in (
                    f"用例类型: {_enum_value(case.case_type)}; 优先级: {case.priority}; 用例级别: {case.case_level}",
                    f"标签: {', '.join(case.tags or [])}" if case.tags else None,
                    case.summary,
                    case.description,
                )
                if value
            ),
            source_ref=case.case_code,
            path=f"/cases?project_id={module.project_id}&case_id={case.id}",
            tags=tuple(case.tags or []) + (_enum_value(case.case_type), case.priority, case.case_level),
            updated_at=case.updated_at or case.created_at,
        )
        for case, module in rows
    ]


async def _get_or_create_session(db: AsyncSession, user: User, body: HermesQueryIn) -> HermesSession:
    if body.session_id is not None:
        session = await db.get(HermesSession, body.session_id)
        if session is None or session.project_id != body.project_id or session.user_id != user.id:
            raise HTTPException(status_code=404, detail="Hermes 会话不存在")
        return session
    session = HermesSession(
        project_id=body.project_id,
        user_id=user.id,
        title=body.query[:80],
        context_filters={"source_types": body.source_types},
        messages=[],
        drafts=[],
        metrics={"queries": 0, "tool_calls": 0, "helpful": 0, "not_helpful": 0},
    )
    db.add(session)
    await db.flush()
    return session


async def _owned_session(db: AsyncSession, user: User, session_id: int, project_id: int) -> HermesSession:
    session = await db.get(HermesSession, session_id)
    if session is None or session.project_id != project_id or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Hermes 会话不存在")
    return session


async def _commit_hermes_state(db: AsyncSession) -> None:
    """Commit one optimistic Hermes state transition without allowing lost updates."""

    try:
        await db.commit()
    except StaleDataError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Hermes 会话已在其他请求中更新，请刷新后重试",
        ) from exc
