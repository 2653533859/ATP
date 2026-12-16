"""Pure HTTPS endpoints for ATP-Desktop clients (devices, dispatch, runs, artifacts)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user, require_engineer
from app.core import minio_client
from app.core.database import get_db
from app.models.case import TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob
from app.models.mobile_special import ArtifactType, MobileSpecialRun, MobileSpecialTask
from app.models.project import Module
from app.models.user import User
from app.models.user_project import ProjectRole
from app.schemas.desktop_client import (
    ClientAgentStepIn,
    ClientArtifactChunkCompleteIn,
    ClientArtifactChunkStatusOut,
    ClientArtifactChunkUploadOut,
    ClientArtifactUploadOut,
    ClientDeviceHeartbeatIn,
    ClientDeviceHeartbeatOut,
    ClientDeviceLogoutIn,
    ClientDeviceLogoutOut,
    ClientDeviceOut,
    ClientDeviceRegisterIn,
    ClientDeviceRegisterOut,
    ClientDispatchClaimIn,
    ClientDispatchEventsOut,
    ClientDispatchFallbackIn,
    ClientDispatchFallbackOut,
    ClientDispatchJobCreateIn,
    ClientDispatchJobOut,
    ClientDispatchProgressIn,
    ClientDispatchProgressOut,
    ClientDispatchRecoverIn,
    ClientDispatchRecoverOut,
    ClientNodeOut,
    ClientRegisterIn,
    ClientRunCreateIn,
    ClientRunFinishIn,
    ClientRunOut,
    ClientRunStepsIn,
    ClientRunStepsOut,
    ClientSpecialCreateIn,
    ClientSpecialFinishIn,
    ClientSpecialRunOut,
    ClientTaskOut,
    ClientTemplateUploadOut,
)
from app.services import desktop_client_service as svc

router = APIRouter(tags=["桌面客户端协议"])

_ALLOWED_TEMPLATE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_MAX_TEMPLATE_BYTES = 10 * 1024 * 1024
_MAX_ARTIFACT_BYTES = 500 * 1024 * 1024
_MAX_CHUNK_BYTES = 32 * 1024 * 1024
_UPLOAD_CHUNK_BYTES = 1024 * 1024
_SAFE_UPLOAD_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_STAGING_LOCK = threading.Lock()
_CHUNK_STAGING_TTL_SECONDS = 3600


def _cleanup_expired_chunk_dirs(max_age_seconds: int = _CHUNK_STAGING_TTL_SECONDS) -> None:
    """Opportunistically purge abandoned artifact chunk directories older than max_age_seconds."""
    root = Path(tempfile.gettempdir()) / "atp_client_artifact_chunks"
    if not root.is_dir():
        return
    cutoff = time.time() - max(60, int(max_age_seconds))
    try:
        for run_dir in root.iterdir():
            if not run_dir.is_dir():
                continue
            for upload_dir in run_dir.iterdir():
                if not upload_dir.is_dir():
                    continue
                try:
                    if upload_dir.stat().st_mtime < cutoff:
                        shutil.rmtree(upload_dir, ignore_errors=True)
                except OSError:
                    pass
            try:
                if not any(run_dir.iterdir()):
                    run_dir.rmdir()
            except OSError:
                pass
    except OSError:
        pass


def _artifact_chunk_dir(run_id: int, upload_id: str) -> Path:
    if upload_id in {".", ".."} or ".." in upload_id or not _SAFE_UPLOAD_ID_RE.match(upload_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="upload_id 格式非法")
    run_root = (Path(tempfile.gettempdir()) / "atp_client_artifact_chunks" / f"run_{run_id}").resolve()
    chunk_dir = (run_root / upload_id).resolve()
    if chunk_dir.parent != run_root:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="upload_id 格式非法")
    return chunk_dir


def _list_uploaded_chunk_indices(chunk_dir: Path) -> list[int]:
    if not chunk_dir.exists():
        return []
    indices: list[int] = []
    for p in chunk_dir.iterdir():
        if p.is_file() and p.name.startswith("part_") and p.suffix == ".bin":
            stem_idx = p.stem[5:]
            if stem_idx.isdigit():
                indices.append(int(stem_idx))
    indices.sort()
    return indices


def _existing_staged_bytes(chunk_dir: Path, exclude_path: Path) -> int:
    if not chunk_dir.exists():
        return 0
    return sum(
        p.stat().st_size
        for p in chunk_dir.iterdir()
        if p.is_file() and p.name.startswith("part_") and p.suffix == ".bin" and p != exclude_path
    )


def _commit_chunk_part(chunk_dir: Path, tmp_part: Path, part_path: Path, size_bytes: int) -> None:
    try:
        with _STAGING_LOCK:
            existing = _existing_staged_bytes(chunk_dir, part_path)
            if existing + size_bytes > _MAX_ARTIFACT_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="累计分片总大小不能超过 500MB",
                )
            tmp_part.replace(part_path)
    finally:
        tmp_part.unlink(missing_ok=True)


def _assemble_and_hash_chunks(chunk_dir: Path, total_chunks: int, max_bytes: int) -> tuple[Path, int, str]:
    tmp_path: Path | None = None
    total = 0
    digest = hashlib.sha256()
    try:
        with tempfile.NamedTemporaryFile(delete=False) as assembled:
            tmp_path = Path(assembled.name)
            for idx in range(total_chunks):
                part = chunk_dir / f"part_{idx:06d}.bin"
                with part.open("rb") as part_f:
                    while block := part_f.read(_UPLOAD_CHUNK_BYTES):
                        total += len(block)
                        if total > max_bytes:
                            raise HTTPException(
                                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                                detail="合并后产物不能超过 500MB",
                            )
                        digest.update(block)
                        assembled.write(block)
        return tmp_path, total, digest.hexdigest().lower()
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def _translate_service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, svc.ClientPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, svc.ClientNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, svc.ClientConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _serialize_job(job: ClientDispatchJob, *, include_secrets: bool = False) -> ClientDispatchJobOut:
    payload = svc.open_job_payload(job) if include_secrets else svc.scrub_job_payload_secrets(job.payload_json)
    return ClientDispatchJobOut(
        id=job.id,
        job_type=job.job_type,
        project_id=job.project_id,
        target_run_id=job.target_run_id,
        target_client_id=job.target_client_id,
        device_id=job.device_id,
        device_serial=job.device_serial,
        status=job.status,
        cancel_requested=job.cancel_requested,
        lease_token=job.lease_token,
        lease_expires_at=job.lease_expires_at,
        payload=payload,
        progress=dict(job.progress_json or {}),
        result=dict(job.result_json or {}),
        error_message=job.error_message,
        attempt_count=job.attempt_count,
        claimed_at=job.claimed_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


@router.get("/client/info")
async def get_server_client_info():
    """Return non-client server identity so static frontend builds auto-detect mode."""
    return {
        "is_client": False,
        "protocol_version": "1.0",
        "mode": "server",
    }


@router.post("/client/register", response_model=ClientNodeOut)
async def register_client(
    body: ClientRegisterIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        node = await svc.register_client_node(db, current_user, body)
        return ClientNodeOut.model_validate(node)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.get("/client/nodes", response_model=list[ClientNodeOut])
async def get_client_nodes(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    nodes = await svc.list_client_nodes(db, current_user)
    return [ClientNodeOut.model_validate(node) for node in nodes]


@router.post("/client-devices/register", response_model=ClientDeviceRegisterOut)
async def register_client_devices(
    body: ClientDeviceRegisterIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        node, devices = await svc.register_client_devices(db, current_user, body)
        return ClientDeviceRegisterOut(
            node=ClientNodeOut.model_validate(node),
            devices=[
                ClientDeviceOut(
                    id=dev.id,
                    serial=dev.serial,
                    client_id=dev.client_id,
                    owner_id=dev.owner_id,
                    connection_mode=dev.connection_mode,
                    name=dev.name,
                    model=dev.model,
                    brand=dev.brand,
                    os_version=dev.os_version,
                    sdk_version=dev.sdk_version,
                    resolution=dev.resolution,
                    status=dev.status.value,
                    last_seen_at=dev.last_seen_at,
                )
                for dev in devices
            ],
        )
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-devices/heartbeat", response_model=ClientDeviceHeartbeatOut)
async def heartbeat_client_devices(
    body: ClientDeviceHeartbeatIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        res = await svc.heartbeat_client_devices(db, current_user, body)
        return ClientDeviceHeartbeatOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-devices/logout", response_model=ClientDeviceLogoutOut)
async def logout_client_devices(
    body: ClientDeviceLogoutIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        res = await svc.logout_client_devices(db, current_user, body.client_id)
        return ClientDeviceLogoutOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-dispatch/agent-step")
async def desktop_agent_step(
    body: ClientAgentStepIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    from app.services.android_agent.node_dispatch import desktop_step

    try:
        node = await svc.verify_client_ownership(db, body.client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc
    if node.status != "online" or "android_agent" not in node.capabilities:
        raise HTTPException(409, "Android Agent 节点不可用")
    owner_id = node.owner_id
    await db.commit()  # 长轮询期间释放数据库连接
    return await desktop_step(db, body, owner_id)


@router.get("/client-dispatch/events", response_model=ClientDispatchEventsOut)
async def wait_dispatch_events(
    client_id: str = Query(..., min_length=1, max_length=128),
    timeout: float = Query(default=15.0, ge=0.1, le=25.0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        await svc.verify_client_ownership(db, client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc

    queued_count, cancel_ids = await svc.get_client_dispatch_pending_summary(db, client_id)
    if queued_count > 0 or cancel_ids:
        return ClientDispatchEventsOut(woken=True, queued_job_count=queued_count, cancel_job_ids=cancel_ids)

    woken = await svc.dispatch_notifier.wait_for_signal(client_id, timeout=timeout)
    queued_count, cancel_ids = await svc.get_client_dispatch_pending_summary(db, client_id)
    return ClientDispatchEventsOut(woken=woken, queued_job_count=queued_count, cancel_job_ids=cancel_ids)


@router.post("/client-dispatch/jobs", response_model=ClientDispatchJobOut)
async def create_dispatch_job(
    body: ClientDispatchJobCreateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    try:
        job = await svc.enqueue_client_dispatch_job(db, user=current_user, payload=body)
        return _serialize_job(job)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-dispatch/claim", response_model=ClientDispatchJobOut | None)
async def claim_dispatch_job(
    body: ClientDispatchClaimIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        job = await svc.claim_next_dispatch_job(
            db, current_user, body.client_id, supported_job_types=body.supported_job_types
        )
        return _serialize_job(job, include_secrets=True) if job is not None else None
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-dispatch/{job_id}/progress", response_model=ClientDispatchProgressOut)
async def report_dispatch_progress(
    job_id: int,
    body: ClientDispatchProgressIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        job = await svc.report_dispatch_progress(db, current_user, job_id, body)
        return ClientDispatchProgressOut(
            job_id=job.id,
            status=job.status,
            cancel_requested=job.cancel_requested,
            lease_expires_at=job.lease_expires_at,
        )
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-dispatch/{job_id}/cancel", response_model=ClientDispatchJobOut)
async def cancel_dispatch_job(
    job_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    job = await db.get(ClientDispatchJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="调度任务不存在")
    await assert_project_access(db, current_user, job.project_id, ProjectRole.editor)
    try:
        updated = await svc.request_cancel_dispatch_job(db, job_id)
        return _serialize_job(updated)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-dispatch/{job_id}/recover", response_model=ClientDispatchRecoverOut)
async def recover_dispatch_job(
    job_id: int,
    body: ClientDispatchRecoverIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        res = await svc.recover_dispatch_job(db, current_user, job_id, body)
        return ClientDispatchRecoverOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-dispatch/{job_id}/fallback-server", response_model=ClientDispatchFallbackOut)
async def fallback_dispatch_job_to_server(
    job_id: int,
    body: ClientDispatchFallbackIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        res = await svc.fallback_dispatch_job_to_server(db, current_user, job_id, body)
        return ClientDispatchFallbackOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-runs", response_model=ClientRunOut)
async def create_client_run(
    body: ClientRunCreateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    try:
        res = await svc.create_client_run(db, current_user, body)
        return ClientRunOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


async def _assert_run_project_editor(db: AsyncSession, current_user: User, run_id: int) -> None:
    run = await db.get(TestRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="测试执行记录不存在")
    case = await db.get(TestCase, run.case_id)
    module = await db.get(Module, case.module_id) if case is not None else None
    if case is None or module is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联测试用例不存在")
    await assert_project_access(db, current_user, module.project_id, ProjectRole.editor)


@router.post("/client-runs/{run_id}/steps", response_model=ClientRunStepsOut)
async def report_client_run_steps(
    run_id: int,
    body: ClientRunStepsIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await _assert_run_project_editor(db, current_user, run_id)
    try:
        res = await svc.upsert_client_run_steps(db, current_user, run_id, body)
        return ClientRunStepsOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-runs/{run_id}/finish", response_model=ClientRunOut)
async def finish_client_run(
    run_id: int,
    body: ClientRunFinishIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await _assert_run_project_editor(db, current_user, run_id)
    try:
        res = await svc.finish_client_run(db, current_user, run_id, body)
        return ClientRunOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-runs/{run_id}/steps/{step_index}/screenshot", response_model=ClientTemplateUploadOut)
async def upload_client_run_step_screenshot(
    run_id: int,
    step_index: int,
    client_id: str = Form(..., min_length=1, max_length=128),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await _assert_run_project_editor(db, current_user, run_id)
    try:
        await svc.verify_client_ownership(db, client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc

    raw_name = Path(file.filename or f"step_{step_index}.png").name
    ext = Path(raw_name).suffix.lower() or ".png"
    if ext not in _ALLOWED_TEMPLATE_EXTENSIONS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="仅支持 png/jpg/jpeg/webp 格式截图")

    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
        total += len(chunk)
        if total > 20 * 1024 * 1024:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="单张步骤截图不能超过 20MB"
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="截图内容不能为空")

    object_name = f"screenshots/runs/{run_id}/step_{step_index}{ext}"
    content_type = file.content_type or "image/png"
    await asyncio.to_thread(minio_client.ensure_bucket)
    await asyncio.to_thread(minio_client.upload_bytes, object_name, data, content_type)
    url = await asyncio.to_thread(minio_client.presigned_url, object_name)
    return ClientTemplateUploadOut(object_name=object_name, url=url, file_name=raw_name, file_size=len(data))


@router.post("/client-templates", response_model=ClientTemplateUploadOut)
async def upload_client_template(
    project_id: int = Form(..., ge=1),
    client_id: str = Form(..., min_length=1, max_length=128),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await assert_project_access(db, current_user, project_id, ProjectRole.editor)
    try:
        await svc.verify_client_ownership(db, client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc

    raw_name = Path(file.filename or "template.png").name
    ext = Path(raw_name).suffix.lower()
    if ext not in _ALLOWED_TEMPLATE_EXTENSIONS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="仅支持 png/jpg/jpeg/webp 格式模板图片")

    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
        total += len(chunk)
        if total > _MAX_TEMPLATE_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="模板图片不能超过 10MB")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="模板文件内容不能为空")

    object_name = f"client-templates/projects/{project_id}/{uuid4().hex}{ext}"
    content_type = file.content_type or "image/png"
    await asyncio.to_thread(minio_client.ensure_bucket)
    await asyncio.to_thread(minio_client.upload_bytes, object_name, data, content_type)
    url = await asyncio.to_thread(minio_client.presigned_url, object_name)
    return ClientTemplateUploadOut(object_name=object_name, url=url, file_name=raw_name, file_size=len(data))


@router.post("/client-special", response_model=ClientSpecialRunOut)
async def create_client_special_run(
    body: ClientSpecialCreateIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    task = await db.get(MobileSpecialTask, body.task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="移动专项任务不存在")
    await assert_project_access(db, current_user, task.project_id, ProjectRole.editor)
    try:
        res = await svc.create_client_special_run(db, current_user, body)
        return ClientSpecialRunOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


async def _assert_special_run_project_editor(db: AsyncSession, current_user: User, run_id: int) -> MobileSpecialTask:
    run = await db.get(MobileSpecialRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="专项执行记录不存在")
    task = await db.get(MobileSpecialTask, run.task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联专项任务不存在")
    await assert_project_access(db, current_user, task.project_id, ProjectRole.editor)
    return task


@router.post("/client-special/{run_id}/finish", response_model=ClientSpecialRunOut)
async def finish_client_special_run(
    run_id: int,
    body: ClientSpecialFinishIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await _assert_special_run_project_editor(db, current_user, run_id)
    try:
        res = await svc.finish_client_special_run(db, current_user, run_id, body)
        return ClientSpecialRunOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.post("/client-special/{run_id}/artifacts", response_model=ClientArtifactUploadOut)
async def upload_client_special_artifact(
    run_id: int,
    client_id: str = Form(..., min_length=1, max_length=128),
    artifact_type: ArtifactType = Form(...),
    idempotency_key: str = Form(..., min_length=1, max_length=128),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    task = await _assert_special_run_project_editor(db, current_user, run_id)
    try:
        await svc.verify_client_ownership(db, client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc

    cached = await svc.get_idempotent_artifact_result(db, run_id, idempotency_key)
    if cached is not None:
        return ClientArtifactUploadOut(**cached)

    safe_name = Path(file.filename or "artifact.bin").name
    ext = Path(safe_name).suffix
    object_name = f"mobile-special/projects/{task.project_id}/runs/{run_id}/{uuid4().hex}{ext}"
    tmp_path: Path | None = None
    total = 0
    try:
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp_path = Path(tmp.name)
            while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
                total += len(chunk)
                if total > _MAX_ARTIFACT_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="上传产物不能超过 500MB",
                    )
                tmp.write(chunk)
        if total == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="产物文件不能为空")

        content_type = file.content_type or "application/octet-stream"
        await asyncio.to_thread(minio_client.ensure_bucket)
        await asyncio.to_thread(minio_client.upload_file, object_name, tmp_path, content_type)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    url = await asyncio.to_thread(minio_client.presigned_url, object_name)
    try:
        res = await svc.record_client_special_artifact(
            db,
            user=current_user,
            run_id=run_id,
            client_id=client_id,
            idempotency_key=idempotency_key,
            artifact_type=artifact_type,
            object_name=object_name,
            file_name=safe_name,
            file_size=total,
            url=url,
        )
        return ClientArtifactUploadOut(**res)
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc


@router.get("/client-special/{run_id}/artifacts/chunk/{upload_id}", response_model=ClientArtifactChunkStatusOut)
async def get_client_special_artifact_chunks(
    run_id: int,
    upload_id: str,
    client_id: str = Query(..., min_length=1, max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    await _assert_special_run_project_editor(db, current_user, run_id)
    try:
        await svc.verify_client_ownership(db, client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc
    chunk_dir = _artifact_chunk_dir(run_id, upload_id)
    return ClientArtifactChunkStatusOut(
        upload_id=upload_id,
        run_id=run_id,
        uploaded_chunks=_list_uploaded_chunk_indices(chunk_dir),
    )


@router.post("/client-special/{run_id}/artifacts/chunk", response_model=ClientArtifactChunkUploadOut)
async def upload_client_special_artifact_chunk(
    run_id: int,
    client_id: str = Form(..., min_length=1, max_length=128),
    upload_id: str = Form(..., min_length=1, max_length=128),
    chunk_index: int = Form(..., ge=0),
    total_chunks: int = Form(..., ge=1, le=5000),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    if chunk_index >= total_chunks:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="chunk_index 不能大于等于 total_chunks")
    await _assert_special_run_project_editor(db, current_user, run_id)
    try:
        await svc.verify_client_ownership(db, client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc

    await asyncio.to_thread(_cleanup_expired_chunk_dirs)
    chunk_dir = _artifact_chunk_dir(run_id, upload_id)
    part_path = chunk_dir / f"part_{chunk_index:06d}.bin"
    tmp_part = chunk_dir / f".part_{chunk_index:06d}_{uuid4().hex}.tmp"
    existing_staged_bytes = await asyncio.to_thread(_existing_staged_bytes, chunk_dir, part_path)

    size_bytes = 0
    handle = None
    try:
        await asyncio.to_thread(tmp_part.parent.mkdir, parents=True, exist_ok=True)
        handle = await asyncio.to_thread(tmp_part.open, "wb")
        while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
            size_bytes += len(chunk)
            if size_bytes > _MAX_CHUNK_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="单个分片不能超过 32MB",
                )
            if existing_staged_bytes + size_bytes > _MAX_ARTIFACT_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="累计分片总大小不能超过 500MB",
                )
            await asyncio.to_thread(handle.write, chunk)
        await asyncio.to_thread(handle.close)
        handle = None
        if size_bytes == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="分片内容不能为空")

        await asyncio.to_thread(_commit_chunk_part, chunk_dir, tmp_part, part_path, size_bytes)
    finally:
        if handle is not None:
            await asyncio.to_thread(handle.close)
        await asyncio.to_thread(tmp_part.unlink, True)

    uploaded = await asyncio.to_thread(_list_uploaded_chunk_indices, chunk_dir)
    return ClientArtifactChunkUploadOut(
        upload_id=upload_id,
        chunk_index=chunk_index,
        total_chunks=total_chunks,
        size_bytes=size_bytes,
        uploaded_chunks=uploaded,
    )


@router.post("/client-special/{run_id}/artifacts/complete", response_model=ClientArtifactUploadOut)
async def complete_client_special_artifact_chunks(
    run_id: int,
    body: ClientArtifactChunkCompleteIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    task = await _assert_special_run_project_editor(db, current_user, run_id)
    try:
        await svc.verify_client_ownership(db, body.client_id, current_user)
    except (svc.ClientPermissionError, svc.ClientNotFoundError) as exc:
        raise _translate_service_error(exc) from exc

    cached = await svc.get_idempotent_artifact_result(db, run_id, body.idempotency_key)
    if cached is not None:
        return ClientArtifactUploadOut(**cached)

    chunk_dir = _artifact_chunk_dir(run_id, body.upload_id)
    missing = await asyncio.to_thread(
        lambda: [idx for idx in range(body.total_chunks) if not (chunk_dir / f"part_{idx:06d}.bin").exists()]
    )
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"分片不完整，缺少分片索引: {missing[:10]}",
        )

    safe_name = Path(body.file_name or "artifact.bin").name
    ext = Path(safe_name).suffix
    object_name = f"mobile-special/projects/{task.project_id}/runs/{run_id}/{uuid4().hex}{ext}"
    tmp_path: Path | None = None
    total = 0
    try:
        tmp_path, total, actual_digest = await asyncio.to_thread(
            _assemble_and_hash_chunks, chunk_dir, body.total_chunks, _MAX_ARTIFACT_BYTES
        )
        if body.expected_sha256 and actual_digest != body.expected_sha256.strip().lower():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="产物 SHA-256 校验失败")

        content_type = body.content_type or "application/octet-stream"
        await asyncio.to_thread(minio_client.ensure_bucket)
        await asyncio.to_thread(minio_client.upload_file, object_name, tmp_path, content_type)
    finally:
        if tmp_path is not None:
            await asyncio.to_thread(tmp_path.unlink, missing_ok=True)

    # shortcut: local staging assumes a single API host or shared /tmp volume; multi-pod setups should use MinIO multipart uploads.
    url = await asyncio.to_thread(minio_client.presigned_url, object_name)
    try:
        res = await svc.record_client_special_artifact(
            db,
            user=current_user,
            run_id=run_id,
            client_id=body.client_id,
            idempotency_key=body.idempotency_key,
            artifact_type=ArtifactType(body.artifact_type),
            object_name=object_name,
            file_name=safe_name,
            file_size=total,
            url=url,
        )
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc
    await asyncio.to_thread(shutil.rmtree, chunk_dir, True)
    return ClientArtifactUploadOut(**res)


@router.get("/client-tasks", response_model=list[ClientTaskOut])
async def list_client_scheduled_tasks(
    client_id: str = Query(..., min_length=1, max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_engineer),
):
    try:
        items = await svc.list_client_scheduled_tasks(db, current_user, client_id)
        return [ClientTaskOut(**item) for item in items]
    except (svc.ClientPermissionError, svc.ClientNotFoundError, svc.ClientConflictError) as exc:
        raise _translate_service_error(exc) from exc
