"""Hermes 包 - 草稿校验、CRUD 与原子确认端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.hermes`` 模块访问。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.hermes as _hermes
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.case import TestCase, TestRun
from app.models.knowledge import KnowledgeEntry
from app.models.plan import PlanStatus, ScheduleType, TestPlan
from app.models.project import Module
from app.models.suite import SuiteStatus, TestSuite
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.case import RunTriggerRequest
from app.schemas.case_import import CaseImportRequest
from app.schemas.hermes import HermesDraftConfirmIn, HermesDraftIn, HermesDraftUpdateIn

router = APIRouter(tags=["智能中枢"])


def _parse_positive_int_id(raw_value: Any, field_name: str) -> int:
    if isinstance(raw_value, bool):
        raise HTTPException(status_code=422, detail=f"{field_name} 必须为正整数")
    if isinstance(raw_value, int):
        parsed = raw_value
    elif isinstance(raw_value, str) and raw_value.strip().isdigit():
        parsed = int(raw_value.strip())
    else:
        raise HTTPException(status_code=422, detail=f"{field_name} 必须为正整数")
    if parsed < 1:
        raise HTTPException(status_code=422, detail=f"{field_name} 必须为正整数")
    return parsed


def _validated_action_payload(kind: str, payload: dict) -> dict:
    if kind == "api":
        raw = payload.get("cases", [payload])
        if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
            raise HTTPException(422, "接口草稿需要用例列表")
        try:
            request = CaseImportRequest(cases=[{"case_type": "api", **item} for item in raw])
        except ValidationError as exc:
            raise HTTPException(422, "请检查接口用例的名称、模块和步骤") from exc
        for item in request.cases:
            steps = item.config.get("steps", [item.config])
            if item.case_type != "api" or not item.name.strip() or len(item.name) > 256:
                raise HTTPException(422, "请检查接口用例类型和名称")
            if (
                not isinstance(steps, list)
                or not steps
                or not all(
                    isinstance(step, dict) and isinstance(step.get("url"), str) and step["url"].strip()
                    for step in steps
                )
            ):
                raise HTTPException(422, "接口草稿缺少请求地址")
        return {"cases": request.model_dump(mode="json")["cases"]}
    if kind == "regression":
        name = payload.get("name") or payload.get("title")
        ids = payload.get("case_ids") or payload.get("caseIds")
        if not isinstance(name, str) or not name.strip() or len(name) > 256:
            raise HTTPException(422, "请填写回归套件名称")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 500 or any(type(i) is not int or i < 1 for i in ids):
            raise HTTPException(422, "请选择回归用例")
        if len(set(ids)) != len(ids):
            raise HTTPException(422, "套件中包含重复用例")
        return {
            "name": name.strip(),
            "case_ids": ids,
            "description": str(payload.get("description") or payload.get("content") or ""),
        }
    if kind == "android":
        case_id = payload.get("case_id", payload.get("caseId"))
        env_id = payload.get("env_id")
        if type(case_id) is not int or case_id < 1 or (env_id is not None and (type(env_id) is not int or env_id < 1)):
            raise HTTPException(422, "请检查 Android 用例和环境编号")
        return {"case_id": case_id, "env_id": env_id}
    if kind == "summary":
        content = payload.get("content") or payload.get("summary")
        if not isinstance(content, str) or not content.strip():
            raise HTTPException(422, "请填写测试总结")
        return {"title": str(payload.get("title") or "Hermes 测试总结")[:256], "content": content.strip()}
    if kind not in {"test_plan", "record", "repair", "defect", "knowledge"}:
        raise HTTPException(422, "未知的草稿类型")
    return payload


@router.post("/hermes/sessions/{session_id}/drafts")
async def create_hermes_draft(
    session_id: int,
    body: HermesDraftIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.editor)
    session = await _hermes._owned_session(db, user, session_id, body.project_id)
    normalized_payload = _validated_action_payload(body.draft_type, body.payload)
    draft = {
        "id": uuid.uuid4().hex,
        "draft_type": body.draft_type,
        "payload": normalized_payload,
        "sources": body.sources,
        "status": "pending_confirmation",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    session.drafts = [*(session.drafts or []), draft][-20:]
    await _hermes._commit_hermes_state(db)
    return draft


def _check_draft_revision(draft: dict, expected_revision: str | None) -> None:
    if expected_revision is not None and expected_revision != (draft.get("updated_at") or draft.get("created_at")):
        raise HTTPException(409, "草稿内容已更新，请重新打开草稿核对")


@router.patch("/hermes/sessions/{session_id}/drafts/{draft_id}")
async def update_hermes_draft(
    session_id: int,
    draft_id: str,
    body: HermesDraftUpdateIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.editor)
    session = await _hermes._owned_session(db, user, session_id, body.project_id)
    drafts = list(session.drafts or [])
    target_idx = next((idx for idx, item in enumerate(drafts) if item.get("id") == draft_id), None)
    if target_idx is None:
        raise HTTPException(status_code=404, detail="Hermes 草稿不存在")
    draft = dict(drafts[target_idx])
    _check_draft_revision(draft, body.expected_revision)
    if draft.get("status") != "pending_confirmation":
        raise HTTPException(status_code=409, detail="仅待确认状态的草稿可修改")
    normalized_payload = _validated_action_payload(draft.get("draft_type", "test_plan"), body.payload)
    draft["payload"] = normalized_payload
    draft["updated_at"] = datetime.now(timezone.utc).isoformat()
    drafts[target_idx] = draft
    session.drafts = drafts
    await _hermes._commit_hermes_state(db)
    return draft


@router.delete("/hermes/sessions/{session_id}/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hermes_draft(
    session_id: int,
    draft_id: str,
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, project_id, ProjectRole.editor)
    session = await _hermes._owned_session(db, user, session_id, project_id)
    drafts = list(session.drafts or [])
    remaining = [item for item in drafts if item.get("id") != draft_id]
    if len(remaining) == len(drafts):
        raise HTTPException(status_code=404, detail="Hermes 草稿不存在")
    session.drafts = remaining
    await _hermes._commit_hermes_state(db)


def _selected_suite_ids(payload: dict[str, Any]) -> list[int]:
    raw_suggestions = payload.get("suiteSuggestions")
    if raw_suggestions is None:
        return []
    if not isinstance(raw_suggestions, list) or len(raw_suggestions) > 16:
        raise HTTPException(status_code=422, detail="测试套件建议格式无效")
    suite_ids: list[int] = []
    for suggestion in raw_suggestions:
        if not isinstance(suggestion, dict) or suggestion.get("selected") is not True:
            continue
        suite_id = suggestion.get("id")
        if not isinstance(suite_id, int) or isinstance(suite_id, bool) or suite_id < 1:
            raise HTTPException(status_code=422, detail="测试套件建议格式无效")
        suite_ids.append(suite_id)
    if len(suite_ids) != len(set(suite_ids)):
        raise HTTPException(status_code=422, detail="测试套件建议包含重复项")
    return suite_ids


async def _validated_draft_suite_items(db: AsyncSession, project_id: int, payload: dict[str, Any]) -> list[dict]:
    suite_ids = _selected_suite_ids(payload)
    if not suite_ids:
        return []
    rows = (
        (
            await db.execute(
                select(TestSuite.id).where(
                    TestSuite.project_id == project_id,
                    TestSuite.status == SuiteStatus.active,
                    TestSuite.id.in_(suite_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    if set(rows) != set(suite_ids):
        raise HTTPException(status_code=422, detail="测试套件建议已失效或不属于当前项目，请重新生成草稿")
    return [{"suite_id": suite_id, "sort": index} for index, suite_id in enumerate(suite_ids)]


@router.post("/hermes/sessions/{session_id}/drafts/confirm")
async def confirm_hermes_draft(
    session_id: int,
    body: HermesDraftConfirmIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _hermes.assert_project_access(db, user, body.project_id, ProjectRole.editor)
    session = await _hermes._owned_session(db, user, session_id, body.project_id)
    # JSON 字段需复制字典，原地修改会导致 ORM 丢失已确认状态。
    drafts = [dict(item) for item in session.drafts or []]
    draft = next((item for item in drafts if item.get("id") == body.draft_id), None)
    if draft is None:
        raise HTTPException(status_code=409, detail="Hermes 草稿不存在")
    draft_type = draft.get("draft_type", "test_plan")
    if draft.get("status") == "confirmed":
        return {
            "draft_id": draft["id"],
            "status": "confirmed",
            "plan_id": draft.get("plan_id"),
            "resource_id": draft.get("resource_id") or draft.get("plan_id"),
            "resource_type": draft.get("resource_type", "test_plan"),
            **({"resource_ids": draft["resource_ids"]} if "resource_ids" in draft else {}),
        }
    if draft.get("status") != "pending_confirmation":
        raise HTTPException(status_code=409, detail="Hermes 草稿已处理或不可确认")

    _check_draft_revision(draft, body.expected_revision)
    payload = draft.get("payload") if isinstance(draft.get("payload"), dict) else {}
    payload = _validated_action_payload(draft_type, payload)
    if draft_type == "api":
        from app.api.v1.cases.importing import stage_case_import

        result = await stage_case_import(db, body.project_id, CaseImportRequest(**payload), user)
        draft.update(resource_type="case", resource_id=result.case_ids[0], resource_ids=result.case_ids)
    elif draft_type == "regression":
        from app.api.v1.suites import _validate_suite_case_ids

        items = [{"case_id": cid, "sort": i} for i, cid in enumerate(payload["case_ids"])]
        suite = TestSuite(
            project_id=body.project_id,
            name=payload["name"],
            description=payload["description"],
            case_ids=await _validate_suite_case_ids(db, body.project_id, items),
            config={"execution_mode": "sequential", "fail_strategy": "continue"},
            creator_id=user.id,
        )
        db.add(suite)
        await db.flush()
        draft.update(resource_type="suite", resource_id=suite.id)
    elif draft_type == "android":
        from app.api.v1.cases.runs import notify_case_dispatch, stage_case_run

        run, client_id = await stage_case_run(
            db,
            user,
            payload["case_id"],
            RunTriggerRequest(env_id=payload["env_id"]),
            android_project_id=body.project_id,
        )
        draft.update(resource_type="run", resource_id=run.id)
    elif draft_type == "summary":
        # 总结只供下载，在原会话内保存最终文本。
        draft.update(resource_type="summary", resource_id=session_id, payload=payload)
    elif draft_type == "defect":
        title = str(payload.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=422, detail="缺陷草稿缺少标题")
        from app.models.defect import Defect, DefectRunLink

        parsed_run_id = None
        raw_run_id = payload.get("run_id") if "run_id" in payload else payload.get("runId")
        if raw_run_id is not None and raw_run_id != "":
            parsed_run_id = _parse_positive_int_id(raw_run_id, "run_id")
            run_obj = await db.get(TestRun, parsed_run_id)
            run_case = await db.get(TestCase, run_obj.case_id) if run_obj is not None else None
            run_module = await db.get(Module, run_case.module_id) if run_case is not None else None
            if run_obj is None or run_case is None or run_module is None or run_module.project_id != body.project_id:
                raise HTTPException(status_code=404, detail="目标运行记录不存在或不属于当前项目")

        defect = Defect(
            project_id=body.project_id,
            title=title[:256],
            description=str(payload.get("content") or payload.get("description") or "")[:20000],
            status="open",
            priority=str(payload.get("priority") or "P1"),
            severity=str(payload.get("severity") or "major"),
            creator_id=user.id,
            occurrence_count=1,
            last_seen_at=datetime.now(timezone.utc),
        )
        db.add(defect)
        await db.flush()
        if parsed_run_id is not None:
            db.add(DefectRunLink(defect_id=defect.id, run_type="case", run_id=parsed_run_id, linked_by=user.id))
        draft.update(resource_type="defect", resource_id=defect.id)

    elif draft_type == "knowledge":
        title = str(payload.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=422, detail="知识草稿缺少标题")
        content = str(payload.get("content") or "").strip()
        if not content:
            raise HTTPException(status_code=422, detail="知识草稿缺少内容")
        entry = KnowledgeEntry(
            project_id=body.project_id,
            source_type=str(payload.get("source_type") or "experience"),
            title=title[:256],
            content=content[:50000],
            tags=payload.get("tags") or ["Hermes"],
            status="draft",
            author_id=user.id,
        )
        db.add(entry)
        await db.flush()
        draft.update(resource_type="knowledge", resource_id=entry.id)

    elif draft_type in {"record", "repair"}:
        raw_case_id = payload.get("case_id") if "case_id" in payload else payload.get("caseId")
        if raw_case_id is None or raw_case_id == "":
            raise HTTPException(status_code=422, detail="用例草稿缺少用例编号")
        parsed_case_id = _parse_positive_int_id(raw_case_id, "case_id")
        case = await db.get(TestCase, parsed_case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="目标用例不存在")
        module = await db.get(Module, case.module_id)
        if module is None or module.project_id != body.project_id:
            raise HTTPException(status_code=404, detail="目标用例不存在")
        expected_updated_at = payload.get("expected_updated_at")
        if expected_updated_at and case.updated_at:
            if case.updated_at.isoformat() != expected_updated_at:
                raise HTTPException(status_code=409, detail="用例已被其他操作修改，请重新核对草稿")
        new_config = payload.get("config")
        if isinstance(new_config, dict):
            case.config = new_config
        draft.update(resource_type="case", resource_id=case.id)

    elif draft_type == "test_plan":
        name = str(payload.get("name") or "").strip()
        if not name:
            raise HTTPException(status_code=422, detail="测试计划草稿缺少名称")
        suite_items = await _validated_draft_suite_items(db, body.project_id, payload)
        regression_scope = payload.get("regressionScope") if isinstance(payload.get("regressionScope"), list) else []
        regression_task_ids = [
            str(item.get("taskId"))[:128]
            for item in regression_scope[:16]
            if isinstance(item, dict) and item.get("selected") is True and str(item.get("taskId") or "").strip()
        ]
        plan = TestPlan(
            name=name[:256],
            description=str(payload.get("objective") or "")[:4000] or None,
            project_id=body.project_id,
            suite_ids=suite_items,
            schedule_type=ScheduleType.manual,
            status=PlanStatus.draft,
            is_enabled=False,
            auto_create_bugs=False,
            config={
                "hermes_sources": draft.get("sources") or [],
                "test_points": payload.get("testPoints") or [],
                "hermes_regression": {
                    "task_ids": regression_task_ids,
                    "suggested_suite_ids": [item["suite_id"] for item in suite_items],
                },
            },
            creator_id=user.id,
        )
        db.add(plan)
        await db.flush()
        draft.update(resource_type="test_plan", resource_id=plan.id, plan_id=plan.id)

    draft.update(status="confirmed", confirmed_at=datetime.now(timezone.utc).isoformat())
    session.drafts = drafts
    await _hermes._commit_hermes_state(db)
    if draft_type == "android":
        notify_case_dispatch(client_id)
    if draft_type == "api":
        from app.api.v1.statistics import invalidate_stats_cache

        await invalidate_stats_cache()
    return {
        "draft_id": draft["id"],
        **{
            key: draft[key]
            for key in ("status", "resource_type", "resource_id", "resource_ids", "plan_id")
            if key in draft
        },
    }
