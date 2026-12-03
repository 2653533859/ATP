"""
脚本管理 API

POST /cases/{case_id}/script   上传脚本文件（multipart/form-data）
GET  /cases/{case_id}/script   获取脚本内容（文本，供 Monaco 预览）
DELETE /cases/{case_id}/script 删除脚本
"""

import asyncio
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.minio_client import ensure_bucket, upload_bytes, read_bytes
from app.models.case import TestCase, CaseType
from app.models.project import Module
from app.api.deps import assert_project_access, get_current_user
from app.api.v1.cases.common import _build_snapshot, _enforce_snapshot_retention, _next_snapshot_version
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.script_dependencies import validate_script_requirements

router = APIRouter(tags=["脚本管理"])

_MAX_SCRIPT_SIZE = 1 * 1024 * 1024  # 1 MB
_MAX_REQUIREMENTS_SIZE = 64 * 1024


class ScriptRequirementsIn(BaseModel):
    content: str = Field(max_length=_MAX_REQUIREMENTS_SIZE)


async def _assert_case_script_access(db: AsyncSession, user: User, case: TestCase, role: ProjectRole) -> None:
    module = await db.get(Module, case.module_id)
    if not module:
        raise HTTPException(status_code=404, detail="用例所属模块不存在")
    await assert_project_access(db, user, module.project_id, role)


def _script_version_object_name(case_id: int, filename: str, content: bytes) -> str:
    return f"scripts/cases/{case_id}/versions/{sha256(content).hexdigest()}/{filename}"


async def _get_case_for_script_change(db: AsyncSession, case_id: int) -> TestCase:
    # SELECT FOR UPDATE 在 SQLite 上无效，使用同配置保存入口的写锁。
    await db.execute(
        update(TestCase)
        .where(TestCase.id == case_id)
        .values(updated_at=TestCase.updated_at)
        .execution_options(synchronize_session=False)
    )
    case = await db.get(TestCase, case_id, options=(selectinload(TestCase.steps),), populate_existing=True)
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    return case


async def _save_script_config(db: AsyncSession, case: TestCase, user: User, config: dict) -> None:
    if config == (case.config or {}):
        return
    version = await _next_snapshot_version(db, case.id)
    db.add(_build_snapshot(case, version, user.id))
    await _enforce_snapshot_retention(db, case.id)
    case.config = config
    await db.commit()


@router.put("/cases/{case_id}/script/requirements")
async def save_script_requirements(
    case_id: int,
    body: ScriptRequirementsIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await _get_case_for_script_change(db, case_id)
    await _assert_case_script_access(db, current_user, case, ProjectRole.editor)
    if case.case_type not in (CaseType.web, CaseType.android):
        raise HTTPException(status_code=400, detail="仅脚本类用例支持依赖配置")
    try:
        content = validate_script_requirements(body.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    content_bytes = content.encode("utf-8")
    object_name = _script_version_object_name(case_id, "requirements.txt", content_bytes)
    await asyncio.to_thread(ensure_bucket)
    await asyncio.to_thread(upload_bytes, object_name, content_bytes, content_type="text/plain")
    await _save_script_config(db, case, current_user, {**(case.config or {}), "requirements_path": object_name})
    return {"requirements_path": object_name, "content": content}


@router.get("/cases/{case_id}/script/requirements")
async def get_script_requirements(
    case_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await db.get(TestCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    await _assert_case_script_access(db, current_user, case, ProjectRole.viewer)
    requirements_path = (case.config or {}).get("requirements_path")
    if not requirements_path:
        return {"content": "", "exists": False}
    try:
        return {
            "content": (await asyncio.to_thread(read_bytes, requirements_path)).decode("utf-8", errors="replace"),
            "exists": True,
            "requirements_path": requirements_path,
        }
    except Exception:
        return {"content": "", "exists": False}


@router.post("/cases/{case_id}/script")
async def upload_script(
    case_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await _get_case_for_script_change(db, case_id)
    await _assert_case_script_access(db, current_user, case, ProjectRole.editor)
    if case.case_type not in (CaseType.web, CaseType.android):
        raise HTTPException(status_code=400, detail="仅脚本类用例支持上传脚本")

    content = await file.read(_MAX_SCRIPT_SIZE + 1)
    if len(content) > _MAX_SCRIPT_SIZE:
        raise HTTPException(status_code=413, detail="脚本文件超过 1MB 限制")

    object_name = _script_version_object_name(case_id, "script.py", content)
    await asyncio.to_thread(ensure_bucket)
    await asyncio.to_thread(upload_bytes, object_name, content, content_type="text/x-python")

    await _save_script_config(db, case, current_user, {**(case.config or {}), "script_path": object_name})

    return {"script_path": object_name, "size": len(content)}


@router.get("/cases/{case_id}/script")
async def get_script(
    case_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await db.get(TestCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="用例不存在")
    await _assert_case_script_access(db, current_user, case, ProjectRole.viewer)

    script_path = (case.config or {}).get("script_path")
    if not script_path:
        return {"content": "", "exists": False}

    try:
        content = (await asyncio.to_thread(read_bytes, script_path)).decode("utf-8", errors="replace")
        return {"content": content, "exists": True, "script_path": script_path}
    except Exception:
        return {"content": "", "exists": False}


@router.delete("/cases/{case_id}/script", status_code=204)
async def delete_script(
    case_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    case = await _get_case_for_script_change(db, case_id)
    await _assert_case_script_access(db, current_user, case, ProjectRole.editor)

    # 历史快照和克隆用例可继续引用这些对象，移除当前配置中的引用即可。
    config = dict(case.config or {})
    config.pop("script_path", None)
    config.pop("requirements_path", None)
    await _save_script_config(db, case, current_user, config)
