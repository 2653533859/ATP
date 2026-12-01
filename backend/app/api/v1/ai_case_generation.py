"""AI 用例生成端点。

- POST /ai/cases/parse-schema  解析 OpenAPI/Postman/cURL → 接口清单
- POST /ai/cases/generate      根据接口 + 需求生成用例草稿（前端二次编辑后保存）
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user, require_admin
from app.models.user_project import ProjectRole, UserProject
from app.core.database import get_db
from app.core.encryption import decrypt
from app.models.ai_llm_config import AILLMConfig
from app.models.audit import AuditLog
from app.models.dataset import TestDataset, TestDatasetVersion
from app.models.mock import MockRule
from app.models.project import Module, Project
from app.models.user import User, UserRole
from app.schemas.ai_case import (
    AIAndroidStepsGenerateIn,
    AIAndroidStepsGenerateOut,
    AIAssertionSuggestIn,
    AIAssertionSuggestOut,
    AICaseFunnelStatsOut,
    AICaseGenerateIn,
    AICaseGenerateOut,
    AIParseSchemaIn,
    AIParseSchemaOut,
    AIScenarioBatchSuggestIn,
    AIScenarioBatchSuggestOut,
    AIWebAssertionSuggestIn,
    AIWebAssertionSuggestOut,
)
from app.services.api_debug_session import ApiDebugSessionError, get_api_debug_session
from app.services.audit import write_audit_log
from app.services.ai_case.android_steps_generator import generate_android_lowcode_steps
from app.services.ai_case.funnel import AICaseFunnelEvent, build_funnel_stats
from app.services.ai_case.context import build_dataset_context, build_mock_rule_context
from app.services.ai_case.generator import generate_case_drafts
from app.services.ai_case.parsers import parse_schema
from app.services.ai_case.suggestion import suggest_assertions_and_extractions, suggest_scenario_batch_assertions
from app.services.ai_case.web_assertion_suggestion import suggest_web_assertions
from app.services.ai_governance import redact_llm_text

router = APIRouter(prefix="/ai/cases", tags=["AI 用例生成"])


@router.get("/funnel-stats", response_model=AICaseFunnelStatsOut)
async def get_ai_case_funnel_stats(
    project_id: int | None = Query(None),
    days: int = Query(30, ge=1, le=180),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(AuditLog).where(
        AuditLog.action.in_(["ai_case_generate", "ai_case_generate_failed", "ai_case_draft_saved"]),
        AuditLog.created_at >= since,
    )
    if project_id is not None:
        stmt = stmt.where(AuditLog.project_id == project_id)
    result = await db.execute(stmt)
    events = [
        AICaseFunnelEvent(action=row.action, detail=row.detail, created_at=row.created_at)
        for row in result.scalars().all()
    ]
    return AICaseFunnelStatsOut(**build_funnel_stats(events))


async def _assert_any_project_editor(db: AsyncSession, user: User) -> None:
    if getattr(user, "role", None) == UserRole.admin:
        return
    membership = (
        (
            await db.execute(
                select(UserProject).where(
                    UserProject.user_id == user.id,
                    UserProject.role.in_([ProjectRole.owner, ProjectRole.editor]),
                )
            )
        )
        .scalars()
        .first()
    )
    if membership is None:
        raise HTTPException(
            status_code=403,
            detail="需要项目编辑者（editor）及以上权限才能使用 AI 用例分析",
        )


@router.post("/parse-schema", response_model=AIParseSchemaOut)
async def parse_schema_endpoint(
    body: AIParseSchemaIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _assert_any_project_editor(db, user)
    try:
        result = parse_schema(
            body.source_type,
            body.content,
            external_ref_policy=body.external_ref_policy,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"解析失败: {exc}")
    return AIParseSchemaOut(
        endpoints=[asdict(e) for e in result.endpoints],  # type: ignore[arg-type]
        warnings=result.warnings,
    )


@router.post("/generate", response_model=AICaseGenerateOut)
async def generate_cases_endpoint(
    body: AICaseGenerateIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await assert_project_access(db, user, body.project_id, ProjectRole.editor)
    project = await db.get(Project, body.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    if body.module_id is not None:
        module = await db.get(Module, body.module_id)
        if not module:
            raise HTTPException(status_code=404, detail="模块不存在")
        if module.project_id != body.project_id:
            raise HTTPException(status_code=400, detail="模块不属于当前项目")
    if not project.ai_llm_config_id:
        raise HTTPException(status_code=400, detail="项目未配置 AI 模型")
    config = await db.get(AILLMConfig, project.ai_llm_config_id)
    if not config:
        raise HTTPException(status_code=400, detail="项目关联的 AI 配置不存在")
    if not config.enabled:
        raise HTTPException(status_code=400, detail="AI 配置已禁用")

    if body.dataset_version is not None and body.dataset_id is None:
        raise HTTPException(status_code=400, detail="数据集版本必须依赖数据集")

    dataset_context = None
    if body.dataset_id is not None:
        dataset = await db.get(TestDataset, body.dataset_id)
        if not dataset:
            raise HTTPException(status_code=404, detail="测试数据集不存在")
        if dataset.project_id != body.project_id:
            raise HTTPException(status_code=400, detail="测试数据集不属于当前项目")
        dataset_snapshot = None
        if body.dataset_version is not None:
            version_result = await db.execute(
                select(TestDatasetVersion)
                .where(
                    TestDatasetVersion.dataset_id == body.dataset_id,
                    TestDatasetVersion.version == body.dataset_version,
                )
                .limit(1)
            )
            dataset_snapshot = version_result.scalar_one_or_none()
            if dataset_snapshot is None:
                raise HTTPException(status_code=404, detail="测试数据集版本未找到")
        dataset_context = build_dataset_context(dataset, snapshot=dataset_snapshot)

    mock_context = []
    for mock_rule_id in dict.fromkeys(body.mock_rule_ids):
        mock_rule = await db.get(MockRule, mock_rule_id)
        if not mock_rule:
            raise HTTPException(status_code=404, detail=f"Mock 规则不存在: {mock_rule_id}")
        if mock_rule.project_id != body.project_id:
            raise HTTPException(status_code=400, detail=f"Mock 规则不属于当前项目: {mock_rule_id}")
        mock_context.append(build_mock_rule_context(mock_rule))

    endpoints_payload = [e.model_dump() if hasattr(e, "model_dump") else dict(e) for e in body.endpoints]

    try:
        result = await generate_case_drafts(
            config=config,
            endpoints=endpoints_payload,
            user_requirement=body.user_requirement,
            case_type=body.case_type.value if hasattr(body.case_type, "value") else str(body.case_type),
            priority=body.priority,
            case_level=body.case_level,
            max_cases=body.max_cases,
            dataset_context=dataset_context,
            mock_context=mock_context,
            dataset_id=body.dataset_id,
            dataset_version=body.dataset_version,
        )
    except httpx.TimeoutException:
        await _record_generation_event(
            db, user, body, action="ai_case_generate_failed", error_type="timeout", config=config
        )
        raise HTTPException(status_code=504, detail="LLM 请求超时")
    except httpx.HTTPStatusError as exc:
        await _record_generation_event(
            db, user, body, action="ai_case_generate_failed", error_type="http_status", config=config
        )
        raise HTTPException(
            status_code=502,
            detail=f"LLM 调用失败（HTTP {exc.response.status_code}）",
        )
    except httpx.RequestError:
        await _record_generation_event(
            db, user, body, action="ai_case_generate_failed", error_type="network", config=config
        )
        raise HTTPException(status_code=502, detail="LLM 网络请求失败")
    except ValueError as exc:
        await _record_generation_event(
            db, user, body, action="ai_case_generate_failed", error_type="validation", config=config
        )
        raise HTTPException(status_code=400, detail=str(exc))

    await _record_generation_event(
        db,
        user,
        body,
        action="ai_case_generate",
        draft_count=len(result.drafts),
        warning_count=len(result.warnings),
        config=config,
    )

    generated_at = datetime.now(timezone.utc)
    source = {
        "config_id": config.id,
        "provider": str(config.provider),
        "model_name": str(config.model_name),
        "endpoint_count": len(body.endpoints),
        "dataset_id": body.dataset_id,
        "dataset_version": body.dataset_version,
        "mock_rule_ids": list(dict.fromkeys(body.mock_rule_ids)),
        "generated_at": generated_at,
    }

    return AICaseGenerateOut(
        project_id=body.project_id,
        module_id=body.module_id,
        drafts=result.drafts,  # type: ignore[arg-type]
        source=source,
        raw_response=redact_llm_text(result.raw_text),
        warnings=result.warnings,
    )


async def _record_generation_event(
    db: AsyncSession,
    user: User,
    body: AICaseGenerateIn,
    *,
    action: str,
    draft_count: int = 0,
    warning_count: int = 0,
    error_type: str | None = None,
    config: AILLMConfig | None = None,
) -> None:
    detail = {
        "project_id": body.project_id,
        "module_id": body.module_id,
        "endpoint_count": len(body.endpoints),
        "max_cases": body.max_cases,
        "case_type": body.case_type.value if hasattr(body.case_type, "value") else str(body.case_type),
        "draft_count": draft_count,
        "warning_count": warning_count,
        "dataset_id": body.dataset_id,
        "dataset_version": body.dataset_version,
        "mock_rule_count": len(body.mock_rule_ids),
        "mock_rule_ids": list(dict.fromkeys(body.mock_rule_ids)),
        "ai_config_id": getattr(config, "id", None),
        "provider": getattr(config, "provider", None),
        "model_name": getattr(config, "model_name", None),
    }
    if error_type:
        detail["error_type"] = error_type
    await write_audit_log(
        db,
        action=action,
        resource_type="ai_case_generation",
        resource_id=body.module_id,
        user_id=getattr(user, "id", None),
        username=getattr(user, "username", ""),
        project_id=body.project_id,
        detail=json.dumps(detail, ensure_ascii=False),
    )
    if hasattr(db, "commit"):
        await db.commit()


async def _resolve_llm_config(db: AsyncSession, project_id: int | None) -> tuple[AILLMConfig | None, str]:
    config: AILLMConfig | None = None
    if project_id:
        project = await db.get(Project, project_id)
        if project and project.ai_llm_config_id:
            candidate = await db.get(AILLMConfig, project.ai_llm_config_id)
            if candidate and candidate.enabled:
                config = candidate

    if not config and callable(getattr(db, "execute", None)):
        res = await db.execute(
            select(AILLMConfig).where(AILLMConfig.enabled == True).order_by(AILLMConfig.id.desc()).limit(1)
        )
        config = res.scalars().first()

    api_key = ""
    if config:
        if config.provider == "ollama" and not config.api_key_encrypted:
            api_key = ""
        else:
            try:
                api_key = decrypt(config.api_key_encrypted)
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail="AI 模型 API Key 解密失败，请在 AI 配置页面重新保存密钥"
                ) from exc
    return config, api_key


@router.post("/suggest-assertions", response_model=AIAssertionSuggestOut)
async def suggest_assertions_endpoint(
    body: AIAssertionSuggestIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """AI / 规则混合智能推荐测试断言与变量提取。"""
    if body.project_id is not None:
        await assert_project_access(db, user, body.project_id, ProjectRole.editor)
    else:
        await _assert_any_project_editor(db, user)
    config, api_key = await _resolve_llm_config(db, body.project_id)
    return await suggest_assertions_and_extractions(body, config, api_key)


@router.post("/suggest-web-assertions", response_model=AIWebAssertionSuggestOut)
async def suggest_web_assertions_endpoint(
    body: AIWebAssertionSuggestIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """AI / 规则混合推荐 Web UI 自动化断言步骤。"""
    if body.project_id is not None:
        await assert_project_access(db, user, body.project_id, ProjectRole.editor)
    else:
        await _assert_any_project_editor(db, user)
    config, api_key = await _resolve_llm_config(db, body.project_id)
    return await suggest_web_assertions(body, config, api_key)


@router.post("/suggest-scenario-assertions", response_model=AIScenarioBatchSuggestOut)
async def suggest_scenario_assertions_endpoint(
    body: AIScenarioBatchSuggestIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """基于隔离调试会话（collect 模式收集的真实响应）为整个场景批量生成分步断言建议。"""
    await assert_project_access(db, user, body.project_id, ProjectRole.editor)
    try:
        debug_session = get_api_debug_session(
            body.debug_session_id,
            user_id=user.id,
            is_admin=user.role == UserRole.admin,
        )
    except ApiDebugSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if debug_session.project_id != body.project_id:
        raise HTTPException(status_code=403, detail="调试会话与目标项目不匹配")
    config, api_key = await _resolve_llm_config(db, body.project_id)
    return await suggest_scenario_batch_assertions(
        debug_session=debug_session,
        steps=body.steps,
        project_id=body.project_id,
        business_goal=body.business_goal,
        config=config,
        api_key=api_key,
    )


@router.post("/generate-android-steps", response_model=AIAndroidStepsGenerateOut)
async def generate_android_steps_endpoint(
    body: AIAndroidStepsGenerateIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """根据自然语言测试描述离线生成标准化 Android 低代码步骤草案。"""
    await assert_project_access(db, user, body.project_id, ProjectRole.editor)
    config, api_key = await _resolve_llm_config(db, body.project_id)
    try:
        return await generate_android_lowcode_steps(body, config, api_key)
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=429 if "上限" in msg else 400, detail=msg) from exc
