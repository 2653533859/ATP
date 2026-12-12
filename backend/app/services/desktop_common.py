"""桌面协议的身份检查、幂等响应、租约释放和进程内通知。"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.engine import CursorResult, Result
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import decrypt, encrypt
from app.models.case import TestCase, TestRun
from app.models.project import Module
from app.models.desktop_client import (
    ClientDispatchJob,
    ClientDispatchJobStatus,
    ClientIdempotencyRecord,
    ClientNode,
)
from app.models.user import User, UserRole
from app.services.device_leases import (
    release_device_lease,
)
from app.services.ios_device_leases import (
    release_ios_device_lease,
)

CLIENT_HEARTBEAT_TIMEOUT_SECONDS = 45
DEFAULT_CLIENT_LEASE_TTL_SECONDS = 90
_FINAL_JOB_STATUSES = {
    ClientDispatchJobStatus.completed.value,
    ClientDispatchJobStatus.failed.value,
    ClientDispatchJobStatus.cancelled.value,
    ClientDispatchJobStatus.expired.value,
}


class ClientPermissionError(PermissionError):
    """Raised when a user tries to operate a desktop client they do not own."""


class ClientNotFoundError(LookupError):
    """Raised when a target client, device, run, or job does not exist."""


class ClientConflictError(RuntimeError):
    """Raised when a device or dispatch job state transition conflicts."""


class ClientDispatchNotifier:
    """In-process signal hub that wakes long-polling desktop clients immediately."""

    def __init__(self) -> None:
        self._waiters: dict[str, set[asyncio.Event]] = {}

    def notify(self, client_id: str | None) -> None:
        if not client_id:
            return
        for event in list(self._waiters.get(client_id, ())):
            event.set()

    async def wait_for_signal(self, client_id: str, timeout: float = 15.0) -> bool:
        clamped = max(0.1, min(float(timeout), 25.0))
        event = asyncio.Event()
        waiters = self._waiters.setdefault(client_id, set())
        waiters.add(event)
        try:
            await asyncio.wait_for(event.wait(), timeout=clamped)
            return True
        except TimeoutError:
            return False
        finally:
            waiters.discard(event)
            if not waiters:
                self._waiters.pop(client_id, None)


dispatch_notifier = ClientDispatchNotifier()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _rowcount(result: Result[Any]) -> int:
    return int(cast(CursorResult[Any], result).rowcount or 0)


def _client_worker_id(client_id: str) -> str:
    return f"client:{client_id}"


def _assert_client_access(node: ClientNode, user: User) -> None:
    if user.role == UserRole.admin:
        return
    if node.owner_id != user.id:
        raise ClientPermissionError("无权操作其他用户的桌面客户端节点")


async def _get_client_node_or_raise(db: AsyncSession, client_id: str, user: User) -> ClientNode:
    node = (await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))).scalar_one_or_none()
    if node is None:
        raise ClientNotFoundError(f"桌面客户端 '{client_id}' 尚未注册")
    _assert_client_access(node, user)
    return node


async def verify_client_ownership(db: AsyncSession, client_id: str, user: User) -> ClientNode:
    """Public ownership assertion used by upload and event endpoints."""
    return await _get_client_node_or_raise(db, client_id, user)


async def get_idempotent_artifact_result(db: AsyncSession, run_id: int, idempotency_key: str) -> dict[str, Any] | None:
    """Return previously stored artifact metadata if already uploaded."""
    cached = await _get_idempotent_response(db, f"client_special_artifact:{run_id}", idempotency_key)
    if cached is not None:
        cached["deduplicated"] = True
    return cached


async def _get_idempotent_response(db: AsyncSession, scope: str, idempotency_key: str) -> dict[str, Any] | None:
    rec = (
        await db.execute(
            select(ClientIdempotencyRecord).where(
                ClientIdempotencyRecord.scope == scope,
                ClientIdempotencyRecord.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()
    return dict(rec.response_json) if rec is not None else None


async def _save_idempotent_response(
    db: AsyncSession, scope: str, idempotency_key: str, response_data: dict[str, Any]
) -> None:
    rec = ClientIdempotencyRecord(
        scope=scope,
        idempotency_key=idempotency_key,
        response_json=response_data,
    )
    db.add(rec)
    await db.flush()


def scrub_job_payload_secrets(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Return a shallow copy of job payload without plaintext variables or resolved storage state."""
    cleaned = dict(payload or {})
    cleaned.pop("extra_vars", None)
    cleaned.pop("_sealed_context", None)
    cfg = cleaned.get("config")
    if isinstance(cfg, dict) and "_resolved_storage_state" in cfg:
        copied_cfg = dict(cfg)
        copied_cfg.pop("_resolved_storage_state", None)
        cleaned["config"] = copied_cfg
    return cleaned


def seal_job_payload(payload: dict[str, Any], job_type: str) -> dict[str, Any]:
    public = scrub_job_payload_secrets(payload)
    private: dict[str, Any] = {}
    if "extra_vars" in payload:
        variables = dict(payload["extra_vars"]) if isinstance(payload["extra_vars"], dict) else {}
        if job_type in {"case_run", "ios_case_run"}:
            variables.pop("_env_auth_headers", None)
            variables.pop("_env_auth_cookies", None)
        private["extra_vars"] = variables
    config = payload.get("config")
    if isinstance(config, dict) and "_resolved_storage_state" in config:
        private["storage"] = config["_resolved_storage_state"]
    if private:
        public["_sealed_context"] = encrypt(json.dumps(private, ensure_ascii=False))
    return public


def open_job_payload(job: ClientDispatchJob) -> dict[str, Any]:
    """仅供已验证归属的领取和服务端回退使用，兼容升级前的队列。"""
    payload = dict(job.payload_json or {})
    sealed = payload.pop("_sealed_context", None)
    if sealed:
        private = json.loads(decrypt(sealed))
        if "extra_vars" in private:
            payload["extra_vars"] = private["extra_vars"]
        if "storage" in private:
            payload["config"] = {**(payload.get("config") or {}), "_resolved_storage_state": private["storage"]}
    return payload


CASE_JOB_TYPES = frozenset({"case_run", "ios_case_run", "web_case_run"})


async def lock_bound_case_run(db: AsyncSession, job: ClientDispatchJob) -> TestRun | None:
    """先锁定 job，再锁定同项目且仍归该任务管理的运行。"""
    if not job.target_run_id or job.job_type not in CASE_JOB_TYPES:
        return None
    run = await db.scalar(
        select(TestRun)
        .join(TestCase, TestCase.id == TestRun.case_id)
        .join(Module, Module.id == TestCase.module_id)
        .where(TestRun.id == job.target_run_id, Module.project_id == job.project_id)
        .with_for_update(of=TestRun)
        .execution_options(populate_existing=True)
    )
    summary = (run.result_summary or {}) if run is not None else {}
    if (
        summary.get("execution_target") != "client"
        or summary.get("dispatch_job_id") != job.id
        or summary.get("client_id") != job.target_client_id
    ):
        return None
    return run


async def _release_job_device_lease(db: AsyncSession, job: ClientDispatchJob) -> None:
    if job.device_id and job.lease_token:
        await release_device_lease(db, job.device_id, job.lease_token)
    elif job.job_type == "ios_case_run" and job.lease_token:
        ios_dev_id = (job.payload_json or {}).get("ios_device_id")
        if ios_dev_id:
            await release_ios_device_lease(db, int(ios_dev_id), job.lease_token)


async def _safe_publish_mobile_event(run_id: int, payload: dict[str, Any]) -> None:
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(run_id, payload, run_type="mobile")
    except Exception:
        pass
