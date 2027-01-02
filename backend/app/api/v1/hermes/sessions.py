"""Hermes 包 - 会话 CRUD、治理汇总、评测集与反馈端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.hermes`` 模块访问。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.hermes as _hermes
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.hermes import HermesSession
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.hermes import (
    HermesEvaluationSetOut,
    HermesFeedbackIn,
    HermesGovernanceSummaryOut,
    HermesSessionCreateIn,
    HermesSessionOut,
    HermesSessionUpdateIn,
)
from app.services.hermes import (
    HERMES_EVALUATION_SET,
    HERMES_EVALUATION_SET_ID,
    HERMES_EVALUATION_SET_VERSION,
    build_governance_summary,
)

from .common import _safe_increment

router = APIRouter(tags=["智能中枢"])


@router.get("/hermes/sessions", response_model=list[HermesSessionOut])
async def list_hermes_sessions(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, project_id, ProjectRole.viewer)
    query = (
        select(HermesSession)
        .where(HermesSession.project_id == project_id, HermesSession.user_id == user.id)
        .order_by(HermesSession.updated_at.desc(), HermesSession.id.desc())
        .limit(50)
    )
    return (await db.execute(query)).scalars().all()


@router.post("/hermes/sessions", response_model=HermesSessionOut, status_code=201)
async def create_hermes_session(
    body: HermesSessionCreateIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.viewer)
    session = HermesSession(
        project_id=body.project_id,
        user_id=user.id,
        title=body.title,
        context_filters={},
        messages=[],
        drafts=[],
        metrics={"queries": 0, "tool_calls": 0, "helpful": 0, "not_helpful": 0},
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


@router.patch("/hermes/sessions/{session_id}", response_model=HermesSessionOut)
async def update_hermes_session(
    session_id: int,
    body: HermesSessionUpdateIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.viewer)
    session = await _hermes._owned_session(db, user, session_id, body.project_id)
    session.title = body.title
    await _hermes._commit_hermes_state(db)
    await db.refresh(session)
    return session


@router.delete("/hermes/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hermes_session(
    session_id: int,
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, project_id, ProjectRole.viewer)
    session = await _hermes._owned_session(db, user, session_id, project_id)
    await db.delete(session)
    await _hermes._commit_hermes_state(db)


@router.get("/hermes/governance/summary", response_model=HermesGovernanceSummaryOut)
async def hermes_governance_summary(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, project_id, ProjectRole.viewer)
    rows = (
        (
            await db.execute(
                select(HermesSession)
                .where(HermesSession.project_id == project_id)
                .order_by(HermesSession.updated_at.desc(), HermesSession.id.desc())
                .limit(500)
            )
        )
        .scalars()
        .all()
    )
    return build_governance_summary(rows)


@router.get("/hermes/governance/evaluation-set", response_model=HermesEvaluationSetOut)
async def hermes_evaluation_set(user: User = Depends(get_current_user)):
    """Return the bounded, non-project-specific H5 evaluation prompts."""

    _ = user
    return {
        "id": HERMES_EVALUATION_SET_ID,
        "version": HERMES_EVALUATION_SET_VERSION,
        "questions": list(HERMES_EVALUATION_SET),
    }


@router.post("/hermes/sessions/{session_id}/feedback")
async def submit_hermes_feedback(
    session_id: int,
    body: HermesFeedbackIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.viewer)
    session = await _hermes._owned_session(db, user, session_id, body.project_id)
    messages = list(session.messages or [])
    message = messages[body.message_index] if body.message_index < len(messages) else None
    if not isinstance(message, dict):
        raise HTTPException(status_code=409, detail="Hermes 消息已更新，请刷新会话后重试")
    if message.get("message_id") != body.message_id:
        raise HTTPException(status_code=409, detail="Hermes 消息已更新，请刷新会话后重试")
    if message.get("role") != "assistant" or message.get("kind") in {
        "orchestration_clarification",
        "orchestration_cancellation",
    }:
        raise HTTPException(status_code=422, detail="只能评价 Hermes 助手消息")
    previous_rating = message.get("feedback")
    if previous_rating == body.rating and message.get("feedback_comment") == body.comment:
        return {
            "session_id": session.id,
            "message_index": body.message_index,
            "message_id": body.message_id,
            "rating": body.rating,
        }
    messages[body.message_index] = {
        **message,
        "feedback": body.rating,
        "feedback_comment": body.comment,
    }
    session.messages = messages
    metrics = dict(session.metrics or {})
    if previous_rating != body.rating:
        if previous_rating in {"helpful", "not_helpful"}:
            metrics[previous_rating] = max(0, _safe_increment(metrics.get(previous_rating), 0) - 1)
        metrics[body.rating] = _safe_increment(metrics.get(body.rating), 1)
    session.metrics = metrics
    await _hermes._commit_hermes_state(db)
    return {
        "session_id": session.id,
        "message_index": body.message_index,
        "message_id": body.message_id,
        "rating": body.rating,
    }
