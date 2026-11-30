"""Visual compatibility page-set CRUD, multi-device visual diff execution, and manual audit."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import re
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.minio_client import delete_file, list_objects, upload_bytes
from app.models.compat_page_set import CompatPageResult, CompatPageSet, CompatVisualRun
from app.models.device import Device, DeviceStatus
from app.models.project import Project
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.compat_page_diff import compare_page_screenshots, get_image_resolution
from app.services.device_leases import (
    DeviceLeaseConflict,
    acquire_device_lease,
    heartbeat_device_lease,
    release_device_lease,
)
from app.services.device_resolution import resolve_device_async
from app.worker.executors.android_lowcode_executor import _adb_screenshot, _execute_step_sync

logger = logging.getLogger(__name__)
router = APIRouter(tags=["视觉兼容性页面集"])

_PAGE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_PACKAGE_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")


def _safe_page_key(raw: Any) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(raw or "page").strip())
    return cleaned[:80] or "page"


class CompatPageStepDef(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("action")
    @classmethod
    def _normalize_action(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("前置导航步骤 action 不能为空")
        return cleaned


class CompatPageDef(BaseModel):
    key: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=1, max_length=256)
    setup_steps: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("setup_steps", mode="before")
    @classmethod
    def _validate_setup_steps(cls, value: Any) -> list[dict[str, Any]]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("setup_steps 必须为步骤数组")
        return [CompatPageStepDef.model_validate(item).model_dump() for item in value]


class CompatPageSetCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=256)
    description: str | None = None
    app_package: str | None = Field(default=None, max_length=256)
    pages: list[CompatPageDef] = Field(default_factory=list, min_length=1, max_length=30)
    device_ids: list[int] = Field(default_factory=list, min_length=1, max_length=16)
    baseline_device_id: int | None = None

    @field_validator("pages")
    @classmethod
    def _validate_unique_page_keys(cls, value: list[CompatPageDef]) -> list[CompatPageDef]:
        seen: set[str] = set()
        for page in value:
            if page.key in seen:
                raise ValueError(f"页面 key 重复: {page.key}")
            seen.add(page.key)
        return value

    @field_validator("app_package")
    @classmethod
    def _validate_app_package(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        if not _PACKAGE_RE.match(trimmed):
            raise ValueError("app_package 须为合法的 Android 包名（如 com.example.app）")
        return trimmed


class CompatRunReviewIn(BaseModel):
    reviewer_status: Literal["PASS", "WARNING", "FAIL"]
    reviewer_note: str | None = Field(default=None, max_length=1000)


def _media_url(object_name: str | None) -> str | None:
    if not object_name:
        return None
    return f"/api/v1/storage/media/{object_name.lstrip('/')}"


def _serialize_page_set(item: CompatPageSet) -> dict[str, Any]:
    return {
        "id": item.id,
        "project_id": item.project_id,
        "name": item.name,
        "description": item.description,
        "app_package": item.app_package,
        "pages": item.pages_json or [],
        "device_ids": item.device_ids_json or [],
        "baseline_device_id": item.baseline_device_id,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


def _serialize_result(row: CompatPageResult) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "device_id": row.device_id,
        "device_serial": row.device_serial,
        "device_label": row.device_label,
        "page_key": row.page_key,
        "page_title": row.page_title,
        "screenshot_url": _media_url(row.screenshot_object),
        "diff_url": _media_url(row.diff_object),
        "diff_ratio": row.diff_ratio,
        "resolution": row.resolution,
        "status": row.status,
        "reviewer_status": row.reviewer_status,
        "reviewer_note": row.reviewer_note,
        "error_message": row.error_message,
    }


def _serialize_run(run: CompatVisualRun, results: list[CompatPageResult] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": run.id,
        "page_set_id": run.page_set_id,
        "project_id": run.project_id,
        "status": run.status,
        "baseline_device_id": run.baseline_device_id,
        "device_ids": run.device_ids_json or [],
        "summary": run.summary_json or {},
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }
    if results is not None:
        payload["results"] = [_serialize_result(item) for item in results]
    return payload


async def _execute_compat_run_bg(run_id: int) -> None:
    try:
        async with AsyncSessionLocal() as db:
            await execute_compat_visual_run(db, run_id)
    except Exception:
        logger.exception("Unhandled error in compat visual background run %s", run_id)


async def _exec_compat_step(
    device: Device,
    action: str,
    params: dict[str, Any],
    *,
    lease_token: str | None = None,
) -> dict[str, Any]:
    from app.api.v1.device_mirror import _dispatch_for_device, _use_android_worker

    normalized_action = str(action or "").strip().lower()
    if not normalized_action:
        return {"success": False, "error": "缺少步骤动作 action"}
    if _use_android_worker():
        worker_res = await _dispatch_for_device(
            device,
            "execute_step",
            {"action": normalized_action, "step_params": params},
            lease_token=lease_token,
        )
        return dict(worker_res.get("step_result") or {"success": False, "error": "Worker 未返回步骤结果"})
    return await asyncio.to_thread(_execute_step_sync, str(device.serial), normalized_action, params)


async def _capture_compat_screenshot(device: Device) -> bytes | None:
    from app.api.v1.device_mirror import _screenshot, _use_android_worker

    if _use_android_worker():
        return await _screenshot(
            str(device.serial),
            worker_id=getattr(device, "worker_id", None) if settings.ANDROID_MULTI_NODE_ENABLED else None,
        )
    return await asyncio.to_thread(_adb_screenshot, str(device.serial))


async def execute_compat_visual_run(db: AsyncSession, run_id: int) -> None:
    """Capture page screenshots across devices and compute baseline visual diffs."""
    run = await db.get(CompatVisualRun, run_id)
    if run is None:
        return
    page_set = await db.get(CompatPageSet, run.page_set_id)
    if page_set is None:
        run.status = "failed"
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        return

    run.status = "running"
    run.started_at = datetime.now(timezone.utc)
    await db.commit()

    device_ids = [int(d) for d in (run.device_ids_json or page_set.device_ids_json or [])]
    baseline_id = run.baseline_device_id or (device_ids[0] if device_ids else None)
    if not device_ids or not baseline_id or baseline_id not in device_ids:
        run.status = "failed"
        run.finished_at = datetime.now(timezone.utc)
        run.summary_json = {
            "error": "页面集设备或基准设备配置无效",
            "counts": {"PASS": 0, "WARNING": 0, "FAIL": 0, "ERROR": 0},
        }
        await db.commit()
        return
    ordered_device_ids = [baseline_id, *[d for d in device_ids if d != baseline_id]]

    pages = [p for p in (page_set.pages_json or []) if isinstance(p, dict)]
    baseline_bytes_by_page: dict[str, bytes] = {}
    counts = {"PASS": 0, "WARNING": 0, "FAIL": 0, "ERROR": 0}

    def _record_cell_error(
        *,
        dev_id: int,
        serial: str,
        label: str,
        page_key: str,
        page_title: str,
        err_msg: str,
        shot_obj: str | None = None,
    ) -> None:
        counts["ERROR"] += 1
        db.add(
            CompatPageResult(
                run_id=run.id,
                device_id=dev_id,
                device_serial=serial,
                device_label=label,
                page_key=page_key,
                page_title=page_title,
                screenshot_object=shot_obj,
                status="ERROR",
                error_message=err_msg[:1000],
            )
        )

    lease_ttl_seconds = max(300, len(pages) * 45 + 60)

    try:
        for dev_id in ordered_device_ids:
            lease_token: str | None = None
            device: Device | None = None
            serial = f"id:{dev_id}"
            label = f"Device #{dev_id}"
            try:
                device = await resolve_device_async(
                    db,
                    device_id=dev_id,
                    require_claimed=bool(settings.ANDROID_MULTI_NODE_ENABLED and not settings.ATP_LOCAL_MODE),
                )
                dev_status = getattr(device, "status", None)
                if dev_status in (DeviceStatus.offline, DeviceStatus.offline.value):
                    raise RuntimeError("设备当前离线，无法执行兼容性巡检")
                serial = str(device.serial)
                label = f"{device.brand or ''} {device.model or serial}".strip() or serial
                if not settings.ATP_LOCAL_MODE and getattr(device, "id", None) is not None and hasattr(db, "execute"):
                    lease = await acquire_device_lease(
                        db,
                        int(device.id),
                        owner_id=run.created_by,
                        owner_label=f"compat-visual:{run.id}",
                        ttl_seconds=lease_ttl_seconds,
                    )
                    lease_token = lease.lease_token
                    if hasattr(db, "commit"):
                        await db.commit()
            except (Exception, DeviceLeaseConflict) as exc:
                if hasattr(db, "rollback"):
                    try:
                        await db.rollback()
                    except Exception:
                        pass
                for page in pages:
                    _record_cell_error(
                        dev_id=dev_id,
                        serial=f"id:{dev_id}",
                        label=f"Device #{dev_id}",
                        page_key=_safe_page_key(page.get("key")),
                        page_title=str(page.get("title") or "Page"),
                        err_msg=f"设备不可用: {exc}",
                    )
                if hasattr(db, "commit"):
                    try:
                        await db.commit()
                    except Exception:
                        logger.warning("Failed to commit compat device error rows for device %s", dev_id, exc_info=True)
                continue

            try:
                if page_set.app_package:
                    try:
                        launch_res = await _exec_compat_step(
                            device,
                            "start_app",
                            {"package": page_set.app_package},
                            lease_token=lease_token,
                        )
                    except Exception as exc:
                        launch_res = {"success": False, "error": f"启动应用异常: {exc}"}
                    if not launch_res.get("success"):
                        err_text = str(launch_res.get("error") or f"启动应用 {page_set.app_package} 失败")
                        for page in pages:
                            _record_cell_error(
                                dev_id=dev_id,
                                serial=serial,
                                label=label,
                                page_key=_safe_page_key(page.get("key")),
                                page_title=str(page.get("title") or "Page"),
                                err_msg=err_text,
                            )
                        continue
                    await asyncio.sleep(1.0)

                for page_idx, page in enumerate(pages):
                    page_key = _safe_page_key(page.get("key"))
                    page_title = str(page.get("title") or page_key)
                    if (
                        page_idx > 0
                        and lease_token
                        and getattr(device, "id", None) is not None
                        and hasattr(db, "execute")
                    ):
                        try:
                            await heartbeat_device_lease(
                                db,
                                int(device.id),
                                lease_token,
                                ttl_seconds=lease_ttl_seconds,
                            )
                            if hasattr(db, "commit"):
                                await db.commit()
                        except DeviceLeaseConflict as exc:
                            for rem_page in pages[page_idx:]:
                                _record_cell_error(
                                    dev_id=dev_id,
                                    serial=serial,
                                    label=label,
                                    page_key=_safe_page_key(rem_page.get("key")),
                                    page_title=str(rem_page.get("title") or "Page"),
                                    err_msg=f"设备租约失效: {exc}",
                                )
                            break
                        except Exception:
                            logger.warning("Failed to heartbeat compat lease on device %s", dev_id, exc_info=True)

                    setup_steps = page.get("setup_steps") if isinstance(page.get("setup_steps"), list) else []
                    step_err: str | None = None
                    shot_bytes: bytes | None = None
                    try:
                        for step in setup_steps:
                            if not isinstance(step, dict):
                                continue
                            res = await _exec_compat_step(
                                device,
                                str(step.get("action") or ""),
                                dict(step.get("params") or {}) if isinstance(step.get("params"), dict) else {},
                                lease_token=lease_token,
                            )
                            if not res.get("success"):
                                step_err = str(res.get("error") or "前置导航步骤失败")
                                break
                        if not step_err:
                            shot_bytes = await _capture_compat_screenshot(device)
                    except Exception as exc:
                        step_err = f"页面操作或截图异常: {exc}"

                    if step_err:
                        _record_cell_error(
                            dev_id=dev_id,
                            serial=serial,
                            label=label,
                            page_key=page_key,
                            page_title=page_title,
                            err_msg=step_err,
                        )
                        continue

                    if not shot_bytes:
                        _record_cell_error(
                            dev_id=dev_id,
                            serial=serial,
                            label=label,
                            page_key=page_key,
                            page_title=page_title,
                            err_msg="截图失败",
                        )
                        continue

                    shot_obj = f"compat-visual/runs/{run.id}/dev_{dev_id}_{page_key}.png"
                    try:
                        await asyncio.to_thread(upload_bytes, shot_obj, shot_bytes, "image/png")
                    except Exception as exc:
                        _record_cell_error(
                            dev_id=dev_id,
                            serial=serial,
                            label=label,
                            page_key=page_key,
                            page_title=page_title,
                            err_msg=f"截图上传失败: {exc}",
                        )
                        continue

                    if dev_id == baseline_id and page_key not in baseline_bytes_by_page:
                        baseline_bytes_by_page[page_key] = shot_bytes
                        counts["PASS"] += 1
                        db.add(
                            CompatPageResult(
                                run_id=run.id,
                                device_id=dev_id,
                                device_serial=serial,
                                device_label=label,
                                page_key=page_key,
                                page_title=page_title,
                                screenshot_object=shot_obj,
                                diff_ratio=0.0,
                                resolution=get_image_resolution(shot_bytes),
                                status="PASS",
                            )
                        )
                        continue

                    base_bytes = baseline_bytes_by_page.get(page_key)
                    if base_bytes is None:
                        _record_cell_error(
                            dev_id=dev_id,
                            serial=serial,
                            label=label,
                            page_key=page_key,
                            page_title=page_title,
                            err_msg="基准设备截图缺失，无法完成视觉对比",
                            shot_obj=shot_obj,
                        )
                        continue

                    try:
                        diff_res = await asyncio.to_thread(compare_page_screenshots, base_bytes, shot_bytes)
                        diff_obj = f"compat-visual/runs/{run.id}/diff_{dev_id}_{page_key}.png"
                        await asyncio.to_thread(upload_bytes, diff_obj, diff_res["diff_overlay_png"], "image/png")
                    except Exception as exc:
                        _record_cell_error(
                            dev_id=dev_id,
                            serial=serial,
                            label=label,
                            page_key=page_key,
                            page_title=page_title,
                            err_msg=f"视觉比对或上传失败: {exc}",
                            shot_obj=shot_obj,
                        )
                        continue

                    status_val = str(diff_res["status"])
                    counts[status_val] = counts.get(status_val, 0) + 1
                    db.add(
                        CompatPageResult(
                            run_id=run.id,
                            device_id=dev_id,
                            device_serial=serial,
                            device_label=label,
                            page_key=page_key,
                            page_title=page_title,
                            screenshot_object=shot_obj,
                            diff_object=diff_obj,
                            diff_ratio=float(diff_res["diff_ratio"]),
                            resolution=str(diff_res.get("candidate_resolution") or ""),
                            status=status_val,
                        )
                    )
            finally:
                if lease_token and device is not None and getattr(device, "id", None) is not None:
                    try:
                        await release_device_lease(db, int(device.id), lease_token)
                    except Exception:
                        logger.warning("Failed to release compat lease on device %s", dev_id, exc_info=True)
                if hasattr(db, "commit"):
                    try:
                        await db.commit()
                    except Exception:
                        logger.warning("Failed to commit compat results on device %s", dev_id, exc_info=True)
                        if hasattr(db, "rollback"):
                            try:
                                await db.rollback()
                            except Exception:
                                pass

        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        run.summary_json = {
            "total": sum(counts.values()),
            "counts": counts,
            "page_count": len(pages),
            "device_count": len(ordered_device_ids),
        }
        await db.commit()
    except Exception as exc:
        logger.exception("Compat visual run %s failed", run_id)
        try:
            await db.rollback()
        except Exception:
            pass
        run_obj = await db.get(CompatVisualRun, run_id)
        if run_obj is not None:
            run_obj.status = "failed"
            run_obj.finished_at = datetime.now(timezone.utc)
            run_obj.summary_json = {"error": str(exc)[:500], "counts": counts}
            await db.commit()


@router.get("/projects/{project_id}/compat-page-sets")
async def list_compat_page_sets(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await assert_project_access(db, user, project_id, ProjectRole.viewer)
    rows = (
        (
            await db.execute(
                select(CompatPageSet)
                .where(CompatPageSet.project_id == project_id)
                .order_by(CompatPageSet.updated_at.desc(), CompatPageSet.id.desc())
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_page_set(item) for item in rows]


@router.post("/projects/{project_id}/compat-page-sets", status_code=status.HTTP_201_CREATED)
async def create_compat_page_set(
    project_id: int,
    body: CompatPageSetCreateIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await assert_project_access(db, user, project_id, ProjectRole.editor)
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")

    unique_devices = list(dict.fromkeys(body.device_ids))
    baseline_id = body.baseline_device_id if body.baseline_device_id is not None else unique_devices[0]
    if baseline_id not in unique_devices:
        raise HTTPException(status_code=422, detail="baseline_device_id 必须包含在 device_ids 中")
    if hasattr(db, "execute"):
        found_ids = set((await db.execute(select(Device.id).where(Device.id.in_(unique_devices)))).scalars().all())
        missing_ids = [did for did in unique_devices if did not in found_ids]
        if missing_ids:
            raise HTTPException(status_code=404, detail=f"设备不存在: {missing_ids}")

    item = CompatPageSet(
        project_id=project_id,
        name=body.name.strip(),
        description=body.description,
        app_package=body.app_package,
        pages_json=[p.model_dump() for p in body.pages],
        device_ids_json=unique_devices,
        baseline_device_id=baseline_id,
        created_by=user.id,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return _serialize_page_set(item)


@router.delete("/compat-page-sets/{set_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_compat_page_set(
    set_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(CompatPageSet, set_id)
    if item is None:
        raise HTTPException(status_code=404, detail="页面集不存在")
    await assert_project_access(db, user, item.project_id, ProjectRole.editor)
    run_ids: list[int] = []
    if hasattr(db, "execute"):
        run_ids = list(
            (await db.execute(select(CompatVisualRun.id).where(CompatVisualRun.page_set_id == item.id))).scalars().all()
        )
    await db.delete(item)
    await db.commit()
    for rid in run_ids:
        prefix = f"compat-visual/runs/{rid}/"
        try:
            objs = await asyncio.to_thread(list_objects, prefix)
            for obj in objs:
                obj_name = getattr(obj, "object_name", None)
                if obj_name:
                    await asyncio.to_thread(delete_file, obj_name)
        except Exception:
            logger.warning("Failed to clean compat visual MinIO objects for run %s", rid, exc_info=True)


@router.post("/compat-page-sets/{set_id}/run", status_code=status.HTTP_202_ACCEPTED)
async def trigger_compat_page_set_run(
    set_id: int,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(CompatPageSet, set_id)
    if item is None:
        raise HTTPException(status_code=404, detail="页面集不存在")
    await assert_project_access(db, user, item.project_id, ProjectRole.editor)
    run = CompatVisualRun(
        page_set_id=item.id,
        project_id=item.project_id,
        status="pending",
        baseline_device_id=item.baseline_device_id,
        device_ids_json=list(item.device_ids_json or []),
        summary_json={},
        created_by=user.id,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    background.add_task(_execute_compat_run_bg, run.id)
    return _serialize_run(run)


@router.get("/compat-page-sets/{set_id}/runs")
async def list_compat_page_set_runs(
    set_id: int,
    limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    item = await db.get(CompatPageSet, set_id)
    if item is None:
        raise HTTPException(status_code=404, detail="页面集不存在")
    await assert_project_access(db, user, item.project_id, ProjectRole.viewer)
    rows = (
        (
            await db.execute(
                select(CompatVisualRun)
                .where(CompatVisualRun.page_set_id == set_id)
                .order_by(CompatVisualRun.created_at.desc(), CompatVisualRun.id.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_run(r) for r in rows]


@router.get("/compat-visual-runs/{run_id}")
async def get_compat_visual_run_detail(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    run = await db.get(CompatVisualRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="兼容性对比运行记录不存在")
    await assert_project_access(db, user, run.project_id, ProjectRole.viewer)
    results = (
        (
            await db.execute(
                select(CompatPageResult).where(CompatPageResult.run_id == run.id).order_by(CompatPageResult.id.asc())
            )
        )
        .scalars()
        .all()
    )
    return _serialize_run(run, list(results))


@router.patch("/compat-visual-results/{result_id}/review")
async def review_compat_visual_result(
    result_id: int,
    body: CompatRunReviewIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    res = await db.get(CompatPageResult, result_id)
    if res is None:
        raise HTTPException(status_code=404, detail="对比结果记录不存在")
    run = await db.get(CompatVisualRun, res.run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="关联运行记录不存在")
    await assert_project_access(db, user, run.project_id, ProjectRole.editor)
    res.reviewer_status = body.reviewer_status
    res.reviewer_note = body.reviewer_note
    await db.commit()
    await db.refresh(res)
    return _serialize_result(res)
