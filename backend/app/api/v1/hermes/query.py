"""Hermes 包 - LLM 问答与自然语言查询端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.hermes`` 模块访问。
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.hermes as _hermes
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ai_llm_config import AILLMConfig
from app.models.case import TestCase
from app.models.knowledge import KnowledgeEntry
from app.models.project import Module, Project
from app.models.requirement import TestRequirement
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.hermes import HermesQueryIn, HermesQueryOut, HermesSourceOut
from app.services.ai_case.llm_client import LLMRequest
from app.services.ai_governance import llm_extra_params, redact_llm_text, resolve_system_prompt
from app.services.hermes import (
    HERMES_PROMPT_VERSION,
    HERMES_SYSTEM_PROMPT,
    HermesHistoryContext,
    HermesRankedSource,
    build_answer,
    build_grounded_prompt,
    build_history_context,
    has_valid_source_citation,
    rank_candidates,
    retrieval_query_for_followup,
    score_hermes_evaluation,
)
from app.services.knowledge import redact_knowledge_text

from .common import (
    _case_candidates,
    _knowledge_candidates,
    _record_evaluation_metrics,
    _requirement_candidates,
    _updated_bounds,
)

router = APIRouter(tags=["智能中枢"])


async def _llm_answer(
    db: AsyncSession,
    project: Project,
    query: str,
    sources: list[HermesRankedSource],
    history_context: HermesHistoryContext,
) -> str | None:
    """Generate a grounded answer when the project has an enabled AI config."""

    config_id = getattr(project, "ai_llm_config_id", None)
    if not sources or not config_id:
        return None
    config = await db.get(AILLMConfig, config_id)
    if config is None or not config.enabled:
        return None
    try:
        api_key = (
            ""
            if config.provider == "ollama" and not config.api_key_encrypted
            else _hermes.decrypt(config.api_key_encrypted)
        )
        if not await _hermes.check_and_incr_daily_limit(config=config, capability="hermes_query"):
            return None
        response = await _hermes.call_llm(
            LLMRequest(
                provider=config.provider,
                api_key=api_key,
                model_name=config.model_name,
                prompt=build_grounded_prompt(redact_knowledge_text(query, limit=2_000) or "", sources, history_context),
                endpoint=config.endpoint,
                system_prompt=resolve_system_prompt(config, "hermes_query", HERMES_SYSTEM_PROMPT),
                timeout_seconds=60.0,
                extra_params=llm_extra_params(config),
            )
        )
    except Exception as exc:  # noqa: BLE001
        _hermes.logger.warning("Hermes LLM query failed: config_id=%s error_type=%s", config.id, type(exc).__name__)
        return None
    answer = redact_llm_text(response.text, limit=4_000, preserve_newlines=True).strip()
    if not has_valid_source_citation(answer, len(sources)):
        _hermes.logger.warning("Hermes LLM query returned no valid source citation: config_id=%s", config.id)
        return None
    return answer


async def _chat_llm_answer(
    db: AsyncSession,
    project: Project,
    query: str,
    history_turns: list[tuple[str, str]],
) -> str | None:
    """Generate a free-form conversational response using project or system LLM."""
    config_id = getattr(project, "ai_llm_config_id", None)
    config = None
    if config_id:
        config = await db.get(AILLMConfig, config_id)
        if config and not config.enabled:
            config = None
    if not config:
        res = await db.execute(
            select(AILLMConfig).where(AILLMConfig.enabled == True).order_by(AILLMConfig.id.desc()).limit(1)
        )
        config = res.scalars().first()
    if not config or not config.enabled:
        return None

    api_key = (
        ""
        if config.provider == "ollama" and not config.api_key_encrypted
        else _hermes.decrypt(config.api_key_encrypted)
    )
    if not await _hermes.check_and_incr_daily_limit(config=config, capability="hermes_query"):
        return None

    history_lines = []
    for role, content in history_turns[-8:]:
        prefix = "用户" if role == "user" else "助手"
        history_lines.append(f"{prefix}: {content}")
    history_block = "\n".join(history_lines)

    system_prompt = (
        "你是一个专业、智能、随和的全栈测试与软件工程 AI 助手（Hermes）。"
        "你可以与用户自由畅聊，解答关于测试策略、用例设计、Python/TypeScript 编程、自动化架构、排障调试等各类技术疑问，"
        "也可以进行轻松的日常闲聊交流。请语言亲切自然、条理清晰、言简意赅。"
    )
    user_prompt = f"历史对话：\n{history_block}\n\n当前用户问题：{query}" if history_block else query

    try:
        response = await _hermes.call_llm(
            LLMRequest(
                provider=config.provider,
                api_key=api_key,
                model_name=config.model_name,
                prompt=user_prompt,
                endpoint=config.endpoint,
                system_prompt=system_prompt,
                timeout_seconds=60.0,
                extra_params=llm_extra_params(config),
            )
        )
        return redact_llm_text(response.text, limit=4_000, preserve_newlines=True).strip()
    except Exception as exc:  # noqa: BLE001
        _hermes.logger.warning("Hermes free chat LLM failed: config_id=%s error=%s", config.id, type(exc).__name__)
        return None


@router.post("/hermes/query", response_model=HermesQueryOut)
async def query_hermes(
    body: HermesQueryIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    started_at = perf_counter()
    if body.project_id is None:
        fallback_pid = await db.scalar(select(Project.id).order_by(Project.id.asc()).limit(1))
        body.project_id = fallback_pid or 1

    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.viewer)
    project = await db.get(Project, body.project_id)
    if project is None and not body.chat_mode:
        raise HTTPException(status_code=404, detail="项目不存在")
    session = await _hermes._get_or_create_session(db, user, body)

    if body.chat_mode:
        history_turns: list[tuple[str, str]] = [(item.role, item.content) for item in body.history]
        if not history_turns:
            history_turns = [
                (str(item.get("role")), str(item.get("content")))
                for item in (session.messages or [])[-12:]
                if item.get("role") in {"user", "assistant"} and str(item.get("content") or "").strip()
            ]
        chat_answer = await _hermes._chat_llm_answer(db, project, body.query, history_turns)
        answer = chat_answer or (
            "当前平台尚未配置可用的大语言模型。请管理员前往「系统设置 ➔ AI 模型配置」添加并启用模型（支持通义千问、DeepSeek、OpenAI 或本地 Ollama），即可开启自然闲聊。"
        )
        generated_at = datetime.now(timezone.utc)
        latency_ms = int((perf_counter() - started_at) * 1000)
        assistant_message = {
            "role": "assistant",
            "message_id": uuid.uuid4().hex,
            "content": answer,
            "mode": "free_chat",
            "sources": [],
            "tool": "free_chat",
            "prompt_version": HERMES_PROMPT_VERSION,
            "latency_ms": latency_ms,
            "at": generated_at.isoformat(),
        }
        messages = list(session.messages or [])
        messages.extend(
            [
                {
                    "role": "user",
                    "content": redact_knowledge_text(body.query, limit=2_000),
                    "at": generated_at.isoformat(),
                },
                assistant_message,
            ]
        )
        session.messages = messages[-40:]
        metrics = dict(session.metrics or {})
        metrics["queries"] = int(metrics.get("queries", 0)) + 1
        metrics["chat_queries"] = int(metrics.get("chat_queries", 0)) + 1
        metrics["last_latency_ms"] = latency_ms
        session.metrics = metrics
        await _hermes._commit_hermes_state(db)
        return HermesQueryOut(
            project_id=body.project_id,
            query=body.query,
            conversation_id=body.conversation_id,
            history_used=len(history_turns),
            history_omitted=0,
            context_chars=sum(len(c) for _, c in history_turns),
            context_budget=body.context_budget,
            source_types=list(body.source_types),
            updated_from=body.updated_from,
            updated_to=body.updated_to,
            mode="free_chat",
            answer=answer,
            sources=[],
            generated_at=generated_at,
            session_id=session.id,
            message_index=len(session.messages) - 1,
            message_id=assistant_message["message_id"],
            latency_ms=latency_ms,
            evaluation=None,
        )
    updated_from, updated_to = _updated_bounds(body)
    selected_types = set(body.source_types)
    knowledge_rows: Sequence[Any] = []
    requirement_rows: Sequence[Any] = []
    case_rows: Sequence[Any] = []
    if not selected_types or "knowledge" in selected_types:
        knowledge_query = (
            select(KnowledgeEntry, Project.name)
            .outerjoin(Project, Project.id == KnowledgeEntry.project_id)
            .where(
                or_(
                    KnowledgeEntry.project_id == body.project_id,
                    and_(KnowledgeEntry.project_id.is_(None), KnowledgeEntry.status == "published"),
                )
            )
        )
        if updated_from:
            knowledge_query = knowledge_query.where(KnowledgeEntry.updated_at >= updated_from)
        if updated_to:
            knowledge_query = knowledge_query.where(KnowledgeEntry.updated_at < updated_to)
        knowledge_query = knowledge_query.order_by(KnowledgeEntry.updated_at.desc(), KnowledgeEntry.id.desc()).limit(
            200
        )
        knowledge_rows = (await db.execute(knowledge_query)).all()
    if not selected_types or "requirement" in selected_types:
        requirement_query = (
            select(TestRequirement, Project.name)
            .join(Project, Project.id == TestRequirement.project_id)
            .where(TestRequirement.project_id == body.project_id)
        )
        if updated_from:
            requirement_query = requirement_query.where(TestRequirement.updated_at >= updated_from)
        if updated_to:
            requirement_query = requirement_query.where(TestRequirement.updated_at < updated_to)
        requirement_query = requirement_query.order_by(
            TestRequirement.updated_at.desc(), TestRequirement.id.desc()
        ).limit(200)
        requirement_rows = (await db.execute(requirement_query)).all()
    if not selected_types or "case" in selected_types:
        case_query = (
            select(TestCase, Module)
            .join(Module, Module.id == TestCase.module_id)
            .where(Module.project_id == body.project_id)
        )
        if updated_from:
            case_query = case_query.where(TestCase.updated_at >= updated_from)
        if updated_to:
            case_query = case_query.where(TestCase.updated_at < updated_to)
        case_query = case_query.order_by(TestCase.updated_at.desc(), TestCase.id.desc()).limit(300)
        case_rows = (await db.execute(case_query)).all()

    candidates = (
        _knowledge_candidates(knowledge_rows, body.project_id)
        + _requirement_candidates(requirement_rows, body.project_id)
        + _case_candidates(case_rows)
    )
    history_turns: list[tuple[str, str]] = [(item.role, item.content) for item in body.history]
    if not history_turns:
        history_turns = [
            (str(item.get("role")), str(item.get("content")))
            for item in (session.messages or [])[-12:]
            if item.get("role") in {"user", "assistant"} and str(item.get("content") or "").strip()
        ]
    retrieval_query = retrieval_query_for_followup(body.query, history_turns)
    sources = rank_candidates(
        retrieval_query,
        candidates,
        body.limit,
        source_types=body.source_types,
        updated_from=body.updated_from,
        updated_to=body.updated_to,
    )
    history_context = build_history_context(history_turns, body.context_budget)
    answer, raw_mode = build_answer(sources)
    mode: Literal["llm_grounded", "project_retrieval", "no_results"] = cast(
        Literal["llm_grounded", "project_retrieval", "no_results"], raw_mode
    )
    llm_answer = await _hermes._llm_answer(db, project, body.query, sources, history_context)
    if llm_answer:
        answer, mode = llm_answer, "llm_grounded"
    generated_at = datetime.now(timezone.utc)
    latency_ms = int((perf_counter() - started_at) * 1000)
    source_payloads = [
        {**asdict(source), "updated_at": source.updated_at.isoformat() if source.updated_at else None}
        for source in sources
    ]
    evaluation = score_hermes_evaluation(
        body.query,
        execution="query",
        mode=mode,
        answer=answer,
        sources=source_payloads,
    )
    assistant_message: dict[str, Any] = {
        "role": "assistant",
        "message_id": uuid.uuid4().hex,
        "content": answer,
        "mode": mode,
        "sources": source_payloads,
        "tool": "project_evidence_search",
        "prompt_version": HERMES_PROMPT_VERSION,
        "latency_ms": latency_ms,
        "at": generated_at.isoformat(),
    }
    if evaluation is not None:
        assistant_message["evaluation"] = evaluation
    messages = list(session.messages or [])
    messages.extend(
        [
            {"role": "user", "content": redact_knowledge_text(body.query, limit=2_000), "at": generated_at.isoformat()},
            assistant_message,
        ]
    )
    session.messages = messages[-40:]
    session.context_filters = {
        "conversation_id": body.conversation_id,
        "source_types": body.source_types,
        "updated_from": body.updated_from.isoformat() if body.updated_from else None,
        "updated_to": body.updated_to.isoformat() if body.updated_to else None,
        "context_budget": body.context_budget,
    }
    metrics = dict(session.metrics or {})
    metrics["queries"] = int(metrics.get("queries", 0)) + 1
    metrics["last_latency_ms"] = latency_ms
    session.metrics = metrics
    _record_evaluation_metrics(session, evaluation)
    await _hermes._commit_hermes_state(db)
    return HermesQueryOut(
        project_id=body.project_id,
        query=body.query,
        conversation_id=body.conversation_id,
        history_used=len(history_context.turns),
        history_omitted=history_context.omitted,
        context_chars=history_context.chars,
        context_budget=body.context_budget,
        source_types=list(body.source_types),
        updated_from=body.updated_from,
        updated_to=body.updated_to,
        mode=mode,
        answer=answer,
        sources=[HermesSourceOut(**asdict(source)) for source in sources],
        generated_at=generated_at,
        session_id=session.id,
        message_index=len(session.messages) - 1,
        message_id=assistant_message["message_id"],
        latency_ms=latency_ms,
        evaluation=evaluation,
    )
