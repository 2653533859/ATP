"""cases 包 - CRUD 端点（list / create / get / update / copy / delete）。

可被 monkeypatch 的符号（write_audit_log / invalidate_stats_cache /
_get_case_detail_or_404 等）通过 ``app.api.v1.cases`` 模块访问，确保
``monkeypatch.setattr(cases, "X", fake)`` 仍能生效。
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import asyncio
from typing import Annotated, Literal
import app.api.v1.cases as _cases
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.cases.common import _dataset_binding_fields
from app.api.deps import assert_project_access, get_current_user
from app.core.database import get_db
from app.models.case import CaseStatus, RunStatus, TestCase
from app.models.dataset import TestDataset, TestDatasetVersion
from app.models.project import Module
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.case import AutofillIosIn, TestCaseCreate, TestCaseDetailOut, TestCaseOut, TestCaseUpdate
from app.services.case_review import build_review_audit_detail
from app.services.project_scope import scope_to_visible_projects

router = APIRouter(tags=["用例管理"])

FLAKY_WINDOW_SIZE = 10
FLAKY_MIN_RUNS = 4
FLAKY_TERMINAL_STATUSES = (RunStatus.passed, RunStatus.failed, RunStatus.error)


async def _resolve_dataset_binding(
    db: AsyncSession,
    dataset_id: int | None,
    dataset_version: int | None,
    project_id: int,
) -> tuple[int | None, int | None]:
    """Validate a case dataset and preserve an explicitly requested immutable version."""
    if dataset_id is None:
        if dataset_version is not None:
            raise HTTPException(status_code=400, detail="数据集版本必须依赖数据集")
        return None, None

    dataset = await db.get(TestDataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="测试数据集不存在")
    if dataset.project_id != project_id:
        raise HTTPException(status_code=400, detail="测试数据集不属于当前项目")
    if dataset_version is None:
        return dataset_id, None

    result = await db.execute(
        select(TestDatasetVersion)
        .where(
            TestDatasetVersion.dataset_id == dataset_id,
            TestDatasetVersion.version == dataset_version,
        )
        .limit(1)
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=404, detail="测试数据集版本不存在")
    return dataset_id, int(version.version)


def _empty_flaky_stats() -> dict:
    return {
        "is_flaky": False,
        "total_runs": 0,
        "passed_runs": 0,
        "failed_runs": 0,
        "error_runs": 0,
        "failure_rate": 0.0,
        "window_size": FLAKY_WINDOW_SIZE,
    }


async def _attach_flaky_stats(db: AsyncSession, cases: list[TestCase]) -> None:
    from app.services.flaky_detector import attach_flaky_stats

    await attach_flaky_stats(db, cases)


@router.get("/cases", response_model=list[TestCaseOut])
async def list_cases(
    response: Response = None,  # type: ignore[assignment]
    project_id: int | None = None,
    module_id: int | None = None,
    case_type: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    review_status: str | None = None,
    owner_id: int | None = None,
    automation_status: str | None = None,
    tag: str | None = None,
    tags: Annotated[list[str] | None, Query(max_length=50)] = None,
    tag_match: Literal["any", "all"] = "any",
    keyword: str | None = None,
    case_mode: str | None = None,
    limit: Annotated[int | None, Query(ge=1, le=5000)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    if project_id:
        await assert_project_access(db, user, project_id, ProjectRole.viewer)
    elif module_id:
        module = await db.get(Module, module_id)
        if module:
            await assert_project_access(db, user, module.project_id, ProjectRole.viewer)
    query = scope_to_visible_projects(
        select(TestCase).join(Module, TestCase.module_id == Module.id),
        Module.project_id,
        user,
        project_id,
    )
    if module_id:
        query = query.where(TestCase.module_id == module_id)
    if case_type:
        query = query.where(TestCase.case_type == case_type)
    if priority:
        query = query.where(TestCase.priority == priority)
    if status:
        query = query.where(TestCase.status == status)
    if review_status:
        query = query.where(TestCase.review_status == review_status)
    if owner_id:
        query = query.where(TestCase.owner_id == owner_id)
    if automation_status:
        query = query.where(TestCase.automation_status == automation_status)
    if keyword:
        like_keyword = f"%{keyword.strip()}%"
        query = query.where(
            or_(
                TestCase.name.ilike(like_keyword),
                TestCase.summary.ilike(like_keyword),
                TestCase.case_code.ilike(like_keyword),
            )
        )
    selected_tags = {value.strip() for value in tags or [] if value.strip()}
    if tag:
        selected_tags.add(tag)
    if selected_tags or case_mode in ("single", "scenario"):
        # tag/case_mode 依赖 JSON/Python 过滤，无法在 SQL 端可靠分页；保持全量路径。
        result = await db.execute(query.order_by(TestCase.updated_at.desc(), TestCase.created_at.desc()))
        items = result.scalars().all()
        if selected_tags:
            if tag_match == "all":
                items = [case for case in items if selected_tags.issubset(case.tags or [])]
            else:
                items = [case for case in items if not selected_tags.isdisjoint(case.tags or [])]
        if case_mode in ("single", "scenario"):
            items = [case for case in items if case.case_mode == case_mode]
        if response is not None:
            response.headers["X-Total-Count"] = str(len(items))
        if offset:
            items = items[offset:]
        if limit is not None:
            items = items[:limit]
    else:
        total = int((await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one() or 0)
        if response is not None:
            response.headers["X-Total-Count"] = str(total)
        if offset:
            query = query.offset(offset)
        if limit is not None:
            query = query.limit(limit)
        result = await db.execute(query.order_by(TestCase.updated_at.desc(), TestCase.created_at.desc()))
        items = result.scalars().all()
    await _attach_flaky_stats(db, items)
    return items


@router.post("/cases", response_model=TestCaseDetailOut, status_code=status.HTTP_201_CREATED)
async def create_case(
    body: TestCaseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    module = await _cases._get_module_for_case_code(db, body.module_id)
    await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)
    _cases._assert_module_domain_compatible(body.case_type, module)
    dataset_id, dataset_version = await _resolve_dataset_binding(
        db, body.dataset_id, body.dataset_version, module.project_id
    )
    config = copy.deepcopy(body.config)
    _cases._validate_protocol_config(body.case_type, config)
    steps_payload = _cases._normalize_steps(body.steps, body.case_type, body.config, body.name)
    can_auto_approve = body.auto_approve is True
    case = TestCase(
        name=body.name,
        description=body.description,
        case_code=await _cases._generate_case_code(db, module, body.case_type),
        summary=body.summary or body.description or body.name,
        case_type=body.case_type,
        status=CaseStatus.active if can_auto_approve else CaseStatus.draft,
        priority=body.priority,
        case_level=body.case_level,
        review_status="approved" if can_auto_approve else "pending",
        automation_status=body.automation_status,
        tags=list(body.tags),
        module_id=body.module_id,
        creator_id=current_user.id,
        owner_id=body.owner_id or current_user.id,
        preconditions=list(body.preconditions),
        postconditions=list(body.postconditions),
        config=config,
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        reviewed_at=datetime.now(timezone.utc) if can_auto_approve else None,
        reviewed_by=current_user.id if can_auto_approve else None,
    )
    await _cases._replace_case_steps(db, case, steps_payload)
    db.add(case)
    await db.commit()
    await _cases.invalidate_stats_cache()
    case = await _cases._get_case_detail_or_404(db, case.id)
    await _cases.write_audit_log(
        db,
        action="create",
        resource_type="test_case",
        resource_id=case.id,
        user_id=current_user.id,
        username=getattr(current_user, "username", ""),
        detail=f"创建用例: {case.name}",
    )
    if isinstance(case.config, dict) and case.config.get("_ai_generated") is True:
        await _cases.write_audit_log(
            db,
            action="ai_case_draft_saved",
            resource_type="test_case",
            resource_id=case.id,
            user_id=current_user.id,
            username=getattr(current_user, "username", ""),
            project_id=module.project_id,
            detail=json.dumps(
                {
                    "project_id": module.project_id,
                    "module_id": body.module_id,
                    "case_id": case.id,
                    "saved_count": 1,
                },
                ensure_ascii=False,
            ),
        )
    await db.commit()
    return case


@router.get("/cases/{case_id}", response_model=TestCaseDetailOut)
async def get_case(case_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    case = await _cases._get_case_detail_or_404(db, case_id)
    module = await db.get(Module, case.module_id)
    if module:
        await assert_project_access(db, user, module.project_id, ProjectRole.viewer)
        case.project_id = module.project_id
    await _attach_flaky_stats(db, [case])
    return case


@router.patch("/cases/{case_id}", response_model=TestCaseDetailOut)
async def update_case(
    case_id: int,
    body: TestCaseUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await _cases._get_case_detail_or_404(db, case_id)
    module = await db.get(Module, case.module_id)
    if module:
        await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)
    payload = body.model_dump(exclude_unset=True)
    expected_updated_at = payload.pop("expected_updated_at", None)
    auto_approve = payload.pop("auto_approve", None)
    expected_config = payload.pop("expected_config", None)
    preserve_script_files = (
        payload.pop("preserve_script_files", False)
        and case.case_type in {_cases.CaseType.web, _cases.CaseType.android}
        and isinstance(payload.get("config"), dict)
    )
    if expected_config is not None and expected_updated_at is None:
        raise HTTPException(status_code=422, detail="配置预览校验必须同时提供 expected_updated_at")
    if expected_updated_at is not None or preserve_script_files:
        # 先锁定用例再读最新字段，避免配置编辑覆盖刚发布的脚本文件引用。
        await db.execute(
            sql_update(TestCase)
            .where(TestCase.id == case_id)
            .values(updated_at=TestCase.updated_at)
            .execution_options(synchronize_session=False)
        )
        await db.refresh(case, attribute_names=list(TestCase.__table__.columns.keys()))
    if expected_updated_at is not None:
        dt_curr = (
            case.updated_at.replace(tzinfo=timezone.utc)
            if case.updated_at and case.updated_at.tzinfo is None
            else case.updated_at
        )
        dt_exp = (
            expected_updated_at.replace(tzinfo=timezone.utc)
            if expected_updated_at.tzinfo is None
            else expected_updated_at
        )
        if dt_curr != dt_exp:
            raise HTTPException(status_code=409, detail="用例已被修改，请重新生成预览后再提交")
        if expected_config is not None and case.config != expected_config:
            raise HTTPException(status_code=409, detail="用例配置已被修改，请重新生成预览后再提交")
    if preserve_script_files:
        current_config = case.config or {}
        for key in ("script_path", "requirements_path"):
            if key in current_config:
                payload["config"][key] = current_config[key]
            else:
                payload["config"].pop(key, None)
    if "config" in payload:
        _cases._validate_protocol_config(case.case_type, payload["config"])
    db.add(_cases._build_snapshot(case, await _cases._next_snapshot_version(db, case_id), current_user.id))
    await _cases._enforce_snapshot_retention(db, case_id)

    if "module_id" in payload and payload["module_id"] is not None:
        target_module_id = payload["module_id"]
        if target_module_id != case.module_id:
            target_module = await db.get(Module, target_module_id)
            if not target_module or (module and target_module.project_id != module.project_id):
                raise HTTPException(status_code=400, detail="目标模块不存在或不属于当前项目")
            _cases._assert_module_domain_compatible(case.case_type, target_module)
            case.module_id = target_module.id
            module = target_module

    if "name" in payload:
        case.name = payload["name"]
    if "description" in payload:
        case.description = payload["description"]
    if "summary" in payload:
        case.summary = payload["summary"] or case.name
    if "tags" in payload:
        case.tags = list(payload["tags"])
    if "preconditions" in payload:
        case.preconditions = list(payload["preconditions"])
    if "postconditions" in payload:
        case.postconditions = list(payload["postconditions"])
    if "priority" in payload:
        case.priority = payload["priority"]
    if "case_level" in payload:
        case.case_level = payload["case_level"]
    if "owner_id" in payload:
        case.owner_id = payload["owner_id"]
    if "automation_status" in payload:
        case.automation_status = payload["automation_status"]
    if "config" in payload:
        case.config = copy.deepcopy(payload["config"])
    if "dataset_id" in payload or "dataset_version" in payload:
        dataset_id, dataset_version = await _resolve_dataset_binding(
            db,
            *_dataset_binding_fields(case, payload),
            module.project_id if module else 0,
        )
        case.dataset_id = dataset_id
        case.dataset_version = dataset_version

    if "steps" in payload:
        await _cases._replace_case_steps(
            db,
            case,
            _cases._normalize_steps(
                payload["steps"] or [], case.case_type, case.config or {}, payload.get("name") or case.name
            ),
        )
    elif "config" in payload:
        await _cases._replace_case_steps(
            db, case, _cases._normalize_steps([], case.case_type, case.config or {}, case.name)
        )

    if auto_approve is True and case.review_status != "rejected":
        case.review_status = "approved"
        case.status = CaseStatus.active
        case.reviewed_at = datetime.now(timezone.utc)
        case.reviewed_by = current_user.id
        case.review_comment = "修改并直接生效免审"
        await _cases.write_audit_log(
            db,
            action="case_review_approve",
            resource_type="test_case",
            resource_id=case.id,
            user_id=current_user.id,
            username=getattr(current_user, "username", ""),
            project_id=module.project_id if module else None,
            detail=build_review_audit_detail(action="approve", status="approved", comment=case.review_comment),
        )
    elif case.review_status == "rejected":
        # 已驳回用例编辑后仍保持驳回态（草稿），需显式重新提审并批准后才可生效。
        case.status = CaseStatus.draft
    elif case.review_status == "approved":
        _cases._reset_review_after_edit(case)
    await db.commit()
    await _cases.invalidate_stats_cache()
    return await _cases._get_case_detail_or_404(db, case_id)


@router.post("/cases/{case_id}/copy", response_model=TestCaseDetailOut, status_code=status.HTTP_201_CREATED)
async def copy_case(
    case_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    source = await _cases._get_case_detail_or_404(db, case_id)
    module = await _cases._get_module_for_case_code(db, source.module_id)
    await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)
    cloned = await stage_case_copy(db, source, module, current_user)
    await db.commit()
    await _cases.invalidate_stats_cache()
    return await _cases._get_case_detail_or_404(db, cloned.id)


async def stage_case_copy(db: AsyncSession, source: TestCase, module: Module, current_user: User) -> TestCase:
    cloned = TestCase(
        name=f"{source.name[:251]} Copy",
        description=source.description,
        case_code=await _cases._generate_case_code(db, module, source.case_type),
        summary=source.summary,
        case_type=source.case_type,
        status=CaseStatus.draft,
        priority=source.priority,
        case_level=source.case_level,
        review_status="pending",
        automation_status=source.automation_status,
        tags=_cases._normalize_string_list(source.tags),
        module_id=source.module_id,
        creator_id=current_user.id,
        owner_id=current_user.id,
        preconditions=_cases._normalize_string_list(source.preconditions),
        postconditions=_cases._normalize_string_list(source.postconditions),
        config=copy.deepcopy(source.config or {}),
        dataset_id=source.dataset_id,
        dataset_version=source.dataset_version,
    )
    await _cases._replace_case_steps(db, cloned, _cases._serialize_steps(source.steps or []))
    db.add(cloned)
    return cloned


@router.post("/cases/{case_id}/autofill-ios")
async def autofill_case_ios(
    case_id: int,
    body: AutofillIosIn | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """保守将 Android 低代码用例步骤回填/转换为 iOS 步骤（支持预览或创建新 iOS 用例）。"""
    from app.models.case import CaseType
    from app.models.ios import IosDevice
    from app.services.ios_step_autofill import autofill_android_steps_to_ios

    source = await _cases._get_case_detail_or_404(db, case_id)
    module = await _cases._get_module_for_case_code(db, source.module_id)
    await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)
    src_type = source.case_type.value if hasattr(source.case_type, "value") else str(source.case_type)
    if src_type != CaseType.android.value:
        raise HTTPException(status_code=400, detail="仅支持将 Android 低代码用例转换为 iOS 步骤")

    payload = body or AutofillIosIn()
    ios_bundle_id = str(payload.ios_bundle_id or "").strip() or None
    app_mapping = payload.app_mapping if isinstance(payload.app_mapping, dict) else None
    create_ios_case = bool(payload.create_ios_case)
    ios_device_id = payload.ios_device_id
    if ios_device_id is not None:
        ios_dev = await db.get(IosDevice, ios_device_id)
        if ios_dev is None:
            raise HTTPException(status_code=404, detail="目标 iOS 设备不存在")

    src_cfg = copy.deepcopy(source.config or {})
    src_steps = src_cfg.get("steps") if isinstance(src_cfg.get("steps"), list) else []
    autofill_res = autofill_android_steps_to_ios(
        src_steps,
        ios_bundle_id=ios_bundle_id,
        app_mapping=app_mapping,
    )

    created_case_out = None
    if create_ios_case:
        raw_timeout = src_cfg.get("timeout", 120)
        if isinstance(raw_timeout, bool) or raw_timeout is None:
            timeout_seconds = 120
        else:
            try:
                parsed_timeout = int(raw_timeout)
                timeout_seconds = parsed_timeout if parsed_timeout > 0 else 120
            except (TypeError, ValueError):
                timeout_seconds = 120
        ios_cfg = {
            "steps": autofill_res["ios_steps"],
            "timeout_seconds": timeout_seconds,
            "record_video": bool(src_cfg.get("record_video", False)),
            "source_android_case_id": source.id,
        }
        if ios_bundle_id:
            ios_cfg["bundle_id"] = ios_bundle_id
        if ios_device_id is not None:
            ios_cfg["ios_device_id"] = ios_device_id
        new_case = TestCase(
            name=f"{source.name} (iOS)",
            description=source.description,
            case_code=await _cases._generate_case_code(db, module, CaseType.ios),
            summary=source.summary,
            case_type=CaseType.ios,
            status=CaseStatus.draft,
            priority=source.priority,
            case_level=source.case_level,
            review_status="pending",
            automation_status=source.automation_status,
            tags=[*(_cases._normalize_string_list(source.tags)), "ios-autofill"],
            module_id=source.module_id,
            creator_id=current_user.id,
            owner_id=current_user.id,
            preconditions=_cases._normalize_string_list(source.preconditions),
            postconditions=_cases._normalize_string_list(source.postconditions),
            config=ios_cfg,
            dataset_id=source.dataset_id,
            dataset_version=source.dataset_version,
        )
        await _cases._replace_case_steps(
            db, new_case, _cases._normalize_steps([], CaseType.ios, ios_cfg, new_case.name)
        )
        db.add(new_case)
        await db.commit()
        await _cases.invalidate_stats_cache()
        created_case = await _cases._get_case_detail_or_404(db, new_case.id)
        created_case_out = TestCaseDetailOut.model_validate(created_case).model_dump(mode="json")

    return {
        "source_case_id": source.id,
        "summary": autofill_res["summary"],
        "blockers": autofill_res["blockers"],
        "warnings": autofill_res["warnings"],
        "ios_steps": autofill_res["ios_steps"],
        "cross_platform_steps": autofill_res["cross_platform_steps"],
        **({"created_case": created_case_out} if created_case_out is not None else {}),
    }


@router.get("/cases/{case_id}/export-autojs")
async def export_case_autojs_bundle(
    case_id: int,
    strict: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """将 Android 低代码用例编译导出为可脱机运行的 Auto.js / AutoX.js 脚本包 (.zip)。"""
    from fastapi.responses import Response
    from app.core.minio_client import read_bytes
    from app.models.case import CaseType
    from app.services.autojs_exporter import build_autojs_zip_bytes
    from app.services.strict_image_matcher import validate_visual_template_object_name

    case = await _cases._get_case_detail_or_404(db, case_id)
    module = await _cases._get_module_for_case_code(db, case.module_id)
    await assert_project_access(db, current_user, module.project_id, ProjectRole.viewer)
    c_type = case.case_type.value if hasattr(case.case_type, "value") else str(case.case_type)
    if c_type != CaseType.android.value:
        raise HTTPException(status_code=400, detail="仅支持将 Android 低代码用例导出为 Auto.js 脚本包")

    cfg = case.config or {}
    steps = cfg.get("steps") if isinstance(cfg.get("steps"), list) else []
    assets: dict[str, bytes] = {}
    missing_assets: set[str] = set()
    for step in steps:
        if not isinstance(step, dict):
            continue
        raw_params = step.get("params")
        params = raw_params if isinstance(raw_params, dict) else {}
        obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
        if (
            obj_name
            and obj_name not in assets
            and obj_name not in missing_assets
            and not obj_name.startswith("data:image/")
        ):
            try:
                safe_obj = validate_visual_template_object_name(obj_name, module.project_id)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            try:
                assets[obj_name] = await asyncio.to_thread(read_bytes, safe_obj)
            except Exception:
                missing_assets.add(obj_name)

    zip_bytes, manifest = build_autojs_zip_bytes(
        case_id=case.id,
        case_code=case.case_code,
        case_name=case.name,
        steps=steps,
        assets=assets,
        missing_assets=missing_assets,
    )
    if strict and not manifest["precheck"]["ok"]:
        raise HTTPException(
            status_code=400,
            detail={"message": "Auto.js 导出预检未通过", "issues": manifest["precheck"]["issues"]},
        )
    safe_code = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in case.case_code)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_code}_autojs.zip"'},
    )


@router.delete("/cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_case(
    case_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await db.get(TestCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    module = await db.get(Module, case.module_id)
    if module:
        await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)
    case_name = case.name
    await db.delete(case)
    await _cases.write_audit_log(
        db,
        action="delete",
        resource_type="test_case",
        resource_id=case_id,
        user_id=current_user.id,
        username=getattr(current_user, "username", ""),
        detail=f"删除用例: {case_name}",
    )
    await db.commit()
    await _cases.invalidate_stats_cache()
