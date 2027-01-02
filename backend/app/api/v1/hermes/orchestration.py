"""Hermes 包 - 工具目录/执行、模型规划与编排端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.hermes`` 模块访问。
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from time import perf_counter
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.hermes as _hermes
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ai_llm_config import AILLMConfig
from app.models.hermes import HermesSession
from app.models.project import Project
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.hermes import HermesQueryIn
from app.schemas.hermes_orchestration import (
    HermesOrchestrationIn,
    HermesOrchestrationOut,
    HermesOrchestrationPlanOut,
    HermesOrchestrationStepOut,
    HermesPlannerDecisionOut,
)
from app.schemas.hermes_tools import HermesToolCallIn, HermesToolCatalogOut, HermesToolOut, HermesToolStatus
from app.services.ai_case.llm_client import LLMRequest
from app.services.ai_governance import llm_extra_params, redact_llm_text, resolve_system_prompt
from app.services.hermes import HERMES_PROMPT_VERSION, score_hermes_evaluation
from app.services.hermes_model_planner import (
    HERMES_TOOL_PLANNER_PROMPT_VERSION,
    HERMES_TOOL_PLANNER_SYSTEM_PROMPT,
    build_model_planner_prompt,
    estimate_model_cost,
    extract_model_usage,
    parse_model_planner_response,
)
from app.services.hermes_orchestration import (
    HermesOrchestrationPlan,
    HermesToolOutcome,
    is_pending_cancellation,
    pending_tool_from_mapping,
    pending_tool_to_mapping,
    resume_pending_read_tool,
    summarize_tool_outcomes,
)
from app.services.hermes_tools import HERMES_TOOL_TIMEOUT_MAX_MS, parse_tool_arguments, tool_catalog
from app.services.knowledge import redact_knowledge_text

from .common import _record_evaluation_metrics, _record_planner_metrics, _safe_increment

router = APIRouter(tags=["智能中枢"])


async def _try_model_tool_plan(
    db: AsyncSession,
    project_id: int,
    query: str,
) -> tuple[HermesOrchestrationPlan, HermesPlannerDecisionOut]:
    """Ask the project model for a candidate plan, then enforce server policy."""

    fallback = HermesOrchestrationPlan(status="no_match")
    project = await db.get(Project, project_id)
    config_id = getattr(project, "ai_llm_config_id", None) if project is not None else None
    if not config_id:
        return fallback, HermesPlannerDecisionOut(
            source="deterministic_fallback",
            validation="unavailable",
            fallback_reason="project_model_not_configured",
        )
    config = await db.get(AILLMConfig, config_id)
    if config is None or not config.enabled:
        return fallback, HermesPlannerDecisionOut(
            source="deterministic_fallback",
            validation="unavailable",
            fallback_reason="project_model_unavailable",
        )
    model_name = redact_llm_text(config.model_name, limit=64).strip() or None
    if not await _hermes.check_and_incr_daily_limit(config=config, capability="hermes_tool_planning"):
        return fallback, HermesPlannerDecisionOut(
            source="deterministic_fallback",
            validation="unavailable",
            model_name=model_name,
            prompt_version=HERMES_TOOL_PLANNER_PROMPT_VERSION,
            fallback_reason="daily_limit_reached",
        )
    started_at = perf_counter()
    try:
        api_key = (
            ""
            if config.provider == "ollama" and not config.api_key_encrypted
            else _hermes.decrypt(config.api_key_encrypted)
        )
        extra_params = dict(llm_extra_params(config) or {})
        for key in ("max_tokens", "temperature", "response_format"):
            extra_params.pop(key, None)
        response = await _hermes.call_llm(
            LLMRequest(
                provider=config.provider,
                api_key=api_key,
                model_name=config.model_name,
                prompt=build_model_planner_prompt(query),
                endpoint=config.endpoint,
                temperature=0,
                max_tokens=700,
                system_prompt=resolve_system_prompt(
                    config,
                    "hermes_tool_planning",
                    HERMES_TOOL_PLANNER_SYSTEM_PROMPT,
                ),
                timeout_seconds=15.0,
                extra_params=extra_params or None,
            )
        )
    except Exception as exc:  # noqa: BLE001
        latency_ms = max(0, round((perf_counter() - started_at) * 1_000))
        _hermes.logger.warning(
            "Hermes model planner failed: config_id=%s error_type=%s",
            config.id,
            type(exc).__name__,
        )
        return fallback, HermesPlannerDecisionOut(
            source="deterministic_fallback",
            validation="failed",
            model_name=model_name,
            prompt_version=HERMES_TOOL_PLANNER_PROMPT_VERSION,
            fallback_reason="model_call_failed",
            model_calls=1,
            latency_ms=latency_ms,
        )
    latency_ms = max(0, round((perf_counter() - started_at) * 1_000))
    usage = extract_model_usage(response.raw)
    estimated_cost = estimate_model_cost(config, usage)
    usage_fields: dict[str, Any] = {
        "model_calls": 1,
        "latency_ms": latency_ms,
        "usage_available": usage is not None,
    }
    if usage is not None:
        usage_fields.update(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            total_tokens=usage.total_tokens,
        )
    if estimated_cost is not None:
        usage_fields.update(estimated_cost=estimated_cost.amount, currency=estimated_cost.currency)
    try:
        validated = parse_model_planner_response(response.text)
    except ValueError as exc:
        _hermes.logger.warning("Hermes model planner response rejected: config_id=%s reason=%s", config.id, str(exc))
        return fallback, HermesPlannerDecisionOut(
            source="deterministic_fallback",
            validation="rejected",
            model_name=model_name,
            prompt_version=HERMES_TOOL_PLANNER_PROMPT_VERSION,
            fallback_reason="policy_validation_failed",
            **usage_fields,
        )
    return validated.routing, HermesPlannerDecisionOut(
        source="model",
        validation="accepted",
        model_name=model_name,
        prompt_version=HERMES_TOOL_PLANNER_PROMPT_VERSION,
        fallback_reason="model_no_plan" if validated.routing.status == "no_match" else None,
        **usage_fields,
    )


@router.get("/hermes/tools", response_model=HermesToolCatalogOut)
async def list_hermes_tools(user: User = Depends(get_current_user)):
    """Expose the allow-listed read-only tools to an authenticated client."""

    _ = user
    return HermesToolCatalogOut(tools=tool_catalog(), generated_at=datetime.now(timezone.utc))


@router.post("/hermes/tools/execute", response_model=HermesToolOut)
async def execute_hermes_tool(
    body: HermesToolCallIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Run one bounded, project-scoped, read-only Hermes tool."""

    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.viewer)
    user_id, username = user.id, user.username
    try:
        arguments = parse_tool_arguments(body.tool, body.arguments)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="工具参数无效") from exc

    started_at = perf_counter()
    execution = None
    status: HermesToolStatus = "error"
    message: str | None = "工具执行失败"
    try:
        timeout_seconds = min(body.timeout_ms, HERMES_TOOL_TIMEOUT_MAX_MS) / 1_000
        execution = await asyncio.wait_for(
            _hermes.execute_read_tool(db, user, body.project_id, body.tool, arguments),
            timeout=timeout_seconds,
        )
        status = execution.status
        message = execution.message
    except TimeoutError:
        status = "timeout"
        message = "工具执行超时，请缩小查询范围后重试"
    except Exception as exc:  # noqa: BLE001
        _hermes.logger.warning(
            "Hermes read tool failed: tool=%s project_id=%s error_type=%s",
            body.tool,
            body.project_id,
            type(exc).__name__,
        )
    duration_ms = max(0, round((perf_counter() - started_at) * 1_000))

    try:
        await db.rollback()
        await _hermes.write_audit_log(
            db,
            action="hermes_read_tool",
            resource_type="hermes_tool",
            user_id=user_id,
            username=username,
            project_id=body.project_id,
            ip_address=request.client.host if request.client else "",
            detail=f"tool={body.tool};status={status};duration_ms={duration_ms}",
        )
        await db.commit()
    except Exception:  # noqa: BLE001
        await db.rollback()
        _hermes.logger.warning("Failed to persist Hermes read-tool audit", exc_info=True)
    finally:
        # rollback expires ORM instances, including the authenticated user reused
        # by the next tool or the enclosing orchestration session write.
        # API-key callers construct a transient User principal, which cannot be refreshed.
        user_state = sa_inspect(user, raiseerr=False)
        try:
            if user_state is not None:
                if user_state.persistent:
                    await db.refresh(user)
            elif not isinstance(db, AsyncSession):
                await db.refresh(user)
        except Exception:  # noqa: BLE001
            _hermes.logger.warning("Failed to refresh Hermes user after rollback", exc_info=True)

    return HermesToolOut(
        project_id=body.project_id,
        conversation_id=body.conversation_id,
        tool=body.tool,
        status=status,
        duration_ms=duration_ms,
        message=message,
        data=execution.data if execution else {},
        evidence=execution.evidence if execution else [],
        generated_at=datetime.now(timezone.utc),
    )


@router.post("/hermes/orchestrate", response_model=HermesOrchestrationOut)
async def orchestrate_hermes(
    body: HermesOrchestrationIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Route a natural-language request to at most two bounded read tools."""

    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.viewer)
    pending = None
    pending_session = None
    if body.session_id is not None:
        existing_session = await db.get(HermesSession, body.session_id)
        if (
            existing_session is not None
            and existing_session.project_id == body.project_id
            and existing_session.user_id == user.id
        ):
            context_filters = (
                existing_session.context_filters if isinstance(existing_session.context_filters, dict) else {}
            )
            if context_filters.get("conversation_id") == body.conversation_id:
                pending = pending_tool_from_mapping(context_filters.get("pending_orchestration"))
                if pending is not None:
                    pending_session = existing_session
    if pending_session is not None and is_pending_cancellation(body.query):
        generated_at = datetime.now(timezone.utc)
        answer = "已取消当前待补充的只读查询。你可以继续提出新的项目问题。"
        messages = list(pending_session.messages) if isinstance(pending_session.messages, list) else []
        messages.extend(
            [
                {
                    "role": "user",
                    "content": redact_knowledge_text(body.query, limit=2_000),
                    "at": generated_at.isoformat(),
                },
                {
                    "role": "assistant",
                    "content": answer,
                    "tool": "hermes_orchestration_cancellation",
                    "kind": "orchestration_cancellation",
                    "at": generated_at.isoformat(),
                },
            ]
        )
        pending_session.messages = messages[-40:]
        context_filters = (
            dict(pending_session.context_filters) if isinstance(pending_session.context_filters, dict) else {}
        )
        context_filters.pop("pending_orchestration", None)
        pending_session.context_filters = context_filters
        metrics = dict(pending_session.metrics) if isinstance(pending_session.metrics, dict) else {}
        metrics["queries"] = _safe_increment(metrics.get("queries"), 1)
        metrics["orchestration_calls"] = _safe_increment(metrics.get("orchestration_calls"), 1)
        metrics["last_latency_ms"] = 0
        pending_session.metrics = metrics
        await _hermes._commit_hermes_state(db)
        return HermesOrchestrationOut(
            project_id=body.project_id,
            conversation_id=body.conversation_id,
            query=body.query,
            status="cancelled",
            plans=[],
            steps=[],
            answer=answer,
            generated_at=generated_at,
            session_id=pending_session.id,
            message_index=len(pending_session.messages) - 1,
        )
    planner = HermesPlannerDecisionOut()
    query_evaluation = _hermes.hermes_evaluation_case(body.query, "query")
    routing = (
        HermesOrchestrationPlan(status="no_match")
        if query_evaluation is not None
        else _hermes.plan_read_tools(body.query)
    )
    if routing.status == "no_match" and pending is not None and query_evaluation is None:
        routing = resume_pending_read_tool(body.query, pending)
    elif routing.status == "no_match" and not is_pending_cancellation(body.query) and query_evaluation is None:
        routing, planner = await _hermes._try_model_tool_plan(db, body.project_id, body.query)
    plans = [
        HermesOrchestrationPlanOut(tool=item.tool, arguments=item.arguments, reason=item.reason)
        for item in routing.plans
    ]
    if routing.status == "needs_input":
        session = await _hermes._get_or_create_session(
            db,
            user,
            HermesQueryIn(
                project_id=body.project_id,
                query=body.query,
                conversation_id=body.conversation_id,
                session_id=body.session_id,
            ),
        )
        generated_at = datetime.now(timezone.utc)
        answer = f"{routing.clarification or '请补充目标信息后，我再执行只读查询。'} 如不再查询，请输入“取消当前查询”。"
        messages = list(session.messages) if isinstance(session.messages, list) else []
        messages.extend(
            [
                {
                    "role": "user",
                    "content": redact_knowledge_text(body.query, limit=2_000),
                    "at": generated_at.isoformat(),
                },
                {
                    "role": "assistant",
                    "content": answer,
                    "tool": "hermes_orchestration_clarification",
                    "kind": "orchestration_clarification",
                    "at": generated_at.isoformat(),
                },
            ]
        )
        session.messages = messages[-40:]
        context_filters = dict(session.context_filters) if isinstance(session.context_filters, dict) else {}
        context_filters["conversation_id"] = body.conversation_id
        if routing.pending is not None:
            context_filters["pending_orchestration"] = pending_tool_to_mapping(routing.pending)
        else:
            context_filters.pop("pending_orchestration", None)
        session.context_filters = context_filters
        metrics = dict(session.metrics) if isinstance(session.metrics, dict) else {}
        metrics["queries"] = _safe_increment(metrics.get("queries"), 1)
        metrics["orchestration_calls"] = _safe_increment(metrics.get("orchestration_calls"), 1)
        metrics["last_latency_ms"] = 0
        session.metrics = metrics
        await _hermes._commit_hermes_state(db)
        return HermesOrchestrationOut(
            project_id=body.project_id,
            conversation_id=body.conversation_id,
            query=body.query,
            status="needs_input",
            clarification=answer,
            plans=plans,
            steps=[],
            planner=planner,
            answer=answer,
            generated_at=generated_at,
            session_id=session.id,
            message_index=len(session.messages) - 1,
        )
    if routing.status != "matched":
        answer = routing.clarification or "当前问题未命中可自动读取的只读工具，我会改用项目证据检索继续回答。"
        session_id = None
        if planner.validation != "not_attempted":
            session = await _hermes._get_or_create_session(
                db,
                user,
                HermesQueryIn(
                    project_id=body.project_id,
                    query=body.query,
                    conversation_id=body.conversation_id,
                    session_id=body.session_id,
                ),
            )
            _record_planner_metrics(session, planner)
            await _hermes._commit_hermes_state(db)
            session_id = session.id
        return HermesOrchestrationOut(
            project_id=body.project_id,
            conversation_id=body.conversation_id,
            query=body.query,
            status=routing.status,
            clarification=routing.clarification,
            plans=plans,
            steps=[],
            planner=planner,
            answer=answer,
            generated_at=datetime.now(timezone.utc),
            session_id=session_id,
        )

    started_at = perf_counter()
    steps: list[HermesOrchestrationStepOut] = []
    outcomes: list[HermesToolOutcome] = []
    for plan in routing.plans:
        result = await _hermes.execute_hermes_tool(
            HermesToolCallIn(
                project_id=body.project_id,
                conversation_id=body.conversation_id,
                tool=plan.tool,
                arguments=plan.arguments,
                timeout_ms=HERMES_TOOL_TIMEOUT_MAX_MS,
            ),
            request,
            db,
            user,
        )
        steps.append(
            HermesOrchestrationStepOut(
                tool=result.tool,
                arguments=plan.arguments,
                status=result.status,
                duration_ms=result.duration_ms,
                message=result.message,
                data=result.data,
                evidence=result.evidence,
            )
        )
        outcomes.append(HermesToolOutcome(tool=result.tool, status=result.status, data=result.data))

    answer = summarize_tool_outcomes(outcomes)
    session = await _hermes._get_or_create_session(
        db,
        user,
        HermesQueryIn(
            project_id=body.project_id,
            query=body.query,
            conversation_id=body.conversation_id,
            session_id=body.session_id,
        ),
    )
    generated_at = datetime.now(timezone.utc)
    latency_ms = max(0, round((perf_counter() - started_at) * 1_000))
    evidence = [item.model_dump() for step in steps for item in step.evidence]
    evaluation = score_hermes_evaluation(
        body.query,
        execution="orchestrate",
        mode="project_retrieval",
        answer=answer,
        sources=evidence,
        tool_results=[(step.tool, step.status, len(step.evidence)) for step in steps],
    )
    assistant_message: dict[str, Any] = {
        "role": "assistant",
        "message_id": uuid.uuid4().hex,
        "content": answer,
        "mode": "project_retrieval",
        "sources": evidence,
        "tool": "hermes_orchestrator",
        "tool_steps": [
            {"tool": step.tool, "status": step.status, "reason": plans[index].reason}
            for index, step in enumerate(steps)
        ],
        "planner": planner.model_dump(mode="json"),
        "prompt_version": HERMES_PROMPT_VERSION,
        "latency_ms": latency_ms,
        "at": generated_at.isoformat(),
    }
    if evaluation is not None:
        assistant_message["evaluation"] = evaluation
    messages = list(session.messages) if isinstance(session.messages, list) else []
    messages.extend(
        [
            {"role": "user", "content": redact_knowledge_text(body.query, limit=2_000), "at": generated_at.isoformat()},
            assistant_message,
        ]
    )
    session.messages = messages[-40:]
    context_filters = dict(session.context_filters) if isinstance(session.context_filters, dict) else {}
    context_filters["conversation_id"] = body.conversation_id
    context_filters.pop("pending_orchestration", None)
    session.context_filters = context_filters
    metrics = dict(session.metrics) if isinstance(session.metrics, dict) else {}
    metrics["queries"] = _safe_increment(metrics.get("queries"), 1)
    metrics["orchestration_calls"] = _safe_increment(metrics.get("orchestration_calls"), 1)
    metrics["tool_calls"] = _safe_increment(metrics.get("tool_calls"), len(steps))
    metrics["last_latency_ms"] = latency_ms
    session.metrics = metrics
    _record_planner_metrics(session, planner)
    _record_evaluation_metrics(session, evaluation)
    await _hermes._commit_hermes_state(db)
    return HermesOrchestrationOut(
        project_id=body.project_id,
        conversation_id=body.conversation_id,
        query=body.query,
        status="matched",
        plans=plans,
        steps=steps,
        planner=planner,
        answer=answer,
        generated_at=generated_at,
        session_id=session.id,
        message_index=len(session.messages) - 1,
        message_id=assistant_message["message_id"],
        evaluation=evaluation,
    )
