"""Project-level Web locator and page-object asset APIs."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from app.core.minio_client import delete_file, list_objects, read_bytes, upload_bytes
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user
from app.core.database import get_db
from app.models.project import Project
from app.models.user import User
from app.models.user_project import ProjectRole
from app.models.web_assets import WebElementAsset, WebPageObject
from app.schemas.web_assets import (
    WebElementAssetCreate,
    WebElementAssetOut,
    WebElementAssetUpdate,
    WebElementFailureIn,
    WebLocatorRepairIn,
    WebLocatorRepairCandidate,
    WebLocatorRepairOut,
    WebPageObjectCreate,
    WebPageObjectOut,
    WebPageObjectUpdate,
)
from app.services.web_locator_repair import build_locator_repair_suggestions

router = APIRouter(tags=["Web 资产"])
logger = logging.getLogger(__name__)
_STORAGE_STATE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _validate_storage_state_name(raw_name: str) -> str:
    name = raw_name.strip()
    if not _STORAGE_STATE_NAME_RE.match(name) or ".." in name:
        raise HTTPException(status_code=400, detail="登录态凭证名称格式非法")
    return name


async def _commit_asset(db: AsyncSession, *, duplicate_detail: str, failure_detail: str) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=duplicate_detail) from exc
    except SQLAlchemyError as exc:
        await db.rollback()
        logger.exception("Web asset persistence failed")
        raise HTTPException(status_code=500, detail=failure_detail) from exc


async def _ensure_project(db: AsyncSession, user: User, project_id: int, role: ProjectRole) -> None:
    await assert_project_access(db, user, project_id, role)
    if await db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="项目不存在")


@router.get("/projects/{project_id}/web-elements", response_model=list[WebElementAssetOut])
async def list_web_elements(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.viewer)
    result = await db.execute(
        select(WebElementAsset)
        .where(WebElementAsset.project_id == project_id)
        .order_by(WebElementAsset.name.asc(), WebElementAsset.id.asc())
    )
    return result.scalars().all()


@router.post(
    "/projects/{project_id}/web-elements",
    response_model=WebElementAssetOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_web_element(
    project_id: int,
    body: WebElementAssetCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.editor)
    item = WebElementAsset(project_id=project_id, owner_id=user.id, **body.model_dump())
    db.add(item)
    await _commit_asset(db, duplicate_detail="元素名称已存在", failure_detail="元素资产保存失败")
    await db.refresh(item)
    return item


@router.patch("/web-elements/{element_id}", response_model=WebElementAssetOut)
async def update_web_element(
    element_id: int,
    body: WebElementAssetUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(WebElementAsset, element_id)
    if item is None:
        raise HTTPException(status_code=404, detail="元素资产不存在")
    await _ensure_project(db, user, item.project_id, ProjectRole.editor)
    payload = body.model_dump(exclude_unset=True)
    if payload:
        for key, value in payload.items():
            setattr(item, key, value)
        if "locator" in payload or "fallback_locators" in payload:
            item.last_failed_at = None
            item.last_failure_reason = None
        item.version += 1
    await _commit_asset(db, duplicate_detail="元素名称已存在", failure_detail="元素资产更新失败")
    await db.refresh(item)
    return item


@router.post("/web-elements/{element_id}/failure", response_model=WebElementAssetOut)
async def record_web_element_failure(
    element_id: int,
    body: WebElementFailureIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(WebElementAsset, element_id)
    if item is None:
        raise HTTPException(status_code=404, detail="元素资产不存在")
    await _ensure_project(db, user, item.project_id, ProjectRole.editor)
    item.last_failed_at = datetime.now(timezone.utc)
    item.last_failure_reason = body.reason
    await db.commit()
    await db.refresh(item)
    return item


@router.post("/web-elements/{element_id}/repair-preview", response_model=WebLocatorRepairOut)
async def preview_web_element_repair(
    element_id: int,
    body: WebLocatorRepairIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(WebElementAsset, element_id)
    if item is None:
        raise HTTPException(status_code=404, detail="元素资产不存在")
    await _ensure_project(db, user, item.project_id, ProjectRole.editor)
    return WebLocatorRepairOut(
        element_id=item.id,
        candidates=[
            WebLocatorRepairCandidate.model_validate(candidate)
            for candidate in build_locator_repair_suggestions(item, body.observed_locators)
        ],
    )


@router.delete("/web-elements/{element_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_web_element(
    element_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(WebElementAsset, element_id)
    if item is None:
        raise HTTPException(status_code=404, detail="元素资产不存在")
    await _ensure_project(db, user, item.project_id, ProjectRole.editor)
    await db.delete(item)
    await db.commit()


@router.get("/projects/{project_id}/web-page-objects", response_model=list[WebPageObjectOut])
async def list_web_page_objects(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.viewer)
    result = await db.execute(
        select(WebPageObject)
        .where(WebPageObject.project_id == project_id)
        .order_by(WebPageObject.name.asc(), WebPageObject.id.asc())
    )
    return result.scalars().all()


@router.post(
    "/projects/{project_id}/web-page-objects",
    response_model=WebPageObjectOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_web_page_object(
    project_id: int,
    body: WebPageObjectCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.editor)
    item = WebPageObject(project_id=project_id, owner_id=user.id, **body.model_dump())
    db.add(item)
    await _commit_asset(db, duplicate_detail="页面对象名称已存在", failure_detail="页面对象保存失败")
    await db.refresh(item)
    return item


@router.patch("/web-page-objects/{object_id}", response_model=WebPageObjectOut)
async def update_web_page_object(
    object_id: int,
    body: WebPageObjectUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(WebPageObject, object_id)
    if item is None:
        raise HTTPException(status_code=404, detail="页面对象不存在")
    await _ensure_project(db, user, item.project_id, ProjectRole.editor)
    payload = body.model_dump(exclude_unset=True)
    if payload:
        for key, value in payload.items():
            setattr(item, key, value)
        item.version += 1
    await _commit_asset(db, duplicate_detail="页面对象名称已存在", failure_detail="页面对象更新失败")
    await db.refresh(item)
    return item


@router.delete("/web-page-objects/{object_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_web_page_object(
    object_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(WebPageObject, object_id)
    if item is None:
        raise HTTPException(status_code=404, detail="页面对象不存在")
    await _ensure_project(db, user, item.project_id, ProjectRole.editor)
    await db.delete(item)
    await db.commit()


class WebStorageStateOut(BaseModel):
    name: str
    size: int
    updated_at: str | None = None
    object_name: str


@router.get("/projects/{project_id}/web-storage-states", response_model=list[WebStorageStateOut])
async def list_web_storage_states(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.viewer)
    prefix = f"storage-states/projects/{project_id}/"
    raw_objs = await asyncio.to_thread(list_objects, prefix)
    items = []
    for obj in raw_objs:
        obj_name = getattr(obj, "object_name", None) or getattr(obj, "name", "")
        if not obj_name.endswith(".json"):
            continue
        base_name = obj_name[len(prefix) : -5]
        last_mod = getattr(obj, "last_modified", None)
        items.append(
            WebStorageStateOut(
                name=base_name,
                size=int(getattr(obj, "size", 0) or 0),
                updated_at=last_mod.isoformat() if hasattr(last_mod, "isoformat") else None,
                object_name=obj_name,
            )
        )
    return items


class WebStorageStateSaveIn(BaseModel):
    storage_state: dict = Field(default_factory=dict)


@router.get("/projects/{project_id}/web-storage-states/{name}/content")
async def get_web_storage_state_content(
    project_id: int,
    name: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.editor)
    safe_name = _validate_storage_state_name(name)
    obj_name = f"storage-states/projects/{project_id}/{safe_name}.json"
    try:
        raw = await asyncio.to_thread(read_bytes, obj_name)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"未找到登录态 '{safe_name}'") from exc
    if not raw:
        raise HTTPException(status_code=404, detail=f"登录态 '{safe_name}' 内容为空")
    try:
        state = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=422, detail="登录态文件格式无效") from exc
    if not isinstance(state, dict):
        raise HTTPException(status_code=422, detail="登录态文件格式无效")
    return {"name": safe_name, "storage_state": state}


@router.put("/projects/{project_id}/web-storage-states/{name}", response_model=WebStorageStateOut)
async def save_web_storage_state_content(
    project_id: int,
    name: str,
    body: WebStorageStateSaveIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.editor)
    safe_name = _validate_storage_state_name(name)
    state = body.storage_state
    fields = ("cookies", "origins")
    if (
        not isinstance(state, dict)
        or not any(field in state for field in fields)
        or not all(isinstance(state.get(field, []), list) for field in fields)
    ):
        raise HTTPException(status_code=400, detail="登录态内容必须包含 cookies 或 origins 数组")
    encoded = json.dumps(state, ensure_ascii=False).encode("utf-8")
    if len(encoded) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="登录态文件大小超出 2MB 限制")
    obj_name = f"storage-states/projects/{project_id}/{safe_name}.json"
    await asyncio.to_thread(upload_bytes, obj_name, encoded, "application/json")
    return WebStorageStateOut(
        name=safe_name,
        size=len(encoded),
        updated_at=datetime.now(timezone.utc).isoformat(),
        object_name=obj_name,
    )


@router.delete("/projects/{project_id}/web-storage-states/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_web_storage_state(
    project_id: int,
    name: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await _ensure_project(db, user, project_id, ProjectRole.editor)
    safe_name = _validate_storage_state_name(name)
    obj_name = f"storage-states/projects/{project_id}/{safe_name}.json"
    await asyncio.to_thread(delete_file, obj_name)
