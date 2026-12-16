"""Client protocol constants and transport-injectable HTTPS adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from atp_device_engine.models import DeviceInfo, RoundResult, RunSummary, StepEvent

CLIENT_PROTOCOL_VERSION = "1.0"
DEFAULT_LEASE_TTL_SECONDS = 90
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 15
CLIENT_OFFLINE_TIMEOUT_SECONDS = 45

RequestFn = Callable[..., Any]


def device_info_to_register_payload(device: DeviceInfo) -> dict[str, Any]:
    """Convert an engine ``DeviceInfo`` snapshot to the server heartbeat/register format."""
    mapped_status = "online" if device.status == "device" else device.status
    return {
        "serial": device.serial,
        "status": mapped_status,
        "model": device.model,
        "brand": device.brand,
        "os_version": device.os_version,
        "sdk_version": device.sdk_version,
        "resolution": device.resolution,
        "ip_address": device.ip_address,
        "port": device.port,
        "battery_level": device.battery_level,
        "temperature_c": device.temperature_c,
    }


class DesktopProtocolClient:
    """Thin client wrapper calling the central ATP ``/api/v1/client*`` endpoints."""

    def __init__(self, client_id: str, request_fn: RequestFn) -> None:
        self.client_id = client_id
        self._request = request_fn

    def register_devices(
        self,
        *,
        machine_name: str,
        platform: str,
        devices: list[DeviceInfo],
        capabilities: list[str] | None = None,
        app_version: str | None = None,
        engine_version: str = CLIENT_PROTOCOL_VERSION,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/client-devices/register",
            json_body={
                "client_id": self.client_id,
                "machine_name": machine_name,
                "platform": platform,
                "app_version": app_version,
                "engine_version": engine_version,
                "capabilities": capabilities or ["android"],
                "devices": [device_info_to_register_payload(item) for item in devices],
            },
        )

    def heartbeat(self, devices: list[DeviceInfo] | None = None) -> dict[str, Any]:
        return self._request(
            "POST",
            "/client-devices/heartbeat",
            json_body={
                "client_id": self.client_id,
                "devices": [device_info_to_register_payload(item) for item in (devices or [])],
            },
        )

    def logout(self) -> dict[str, Any]:
        return self._request(
            "POST",
            "/client-devices/logout",
            json_body={"client_id": self.client_id},
        )

    def claim_job(self, supported_job_types: list[str] | None = None) -> dict[str, Any] | None:
        body: dict[str, Any] = {"client_id": self.client_id}
        if supported_job_types is not None:
            body["supported_job_types"] = supported_job_types
        return self._request("POST", "/client-dispatch/claim", json_body=body)

    def report_progress(
        self,
        job_id: int,
        *,
        lease_token: str,
        progress: dict[str, Any],
        extend_lease_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/client-dispatch/{job_id}/progress",
            json_body={
                "client_id": self.client_id,
                "lease_token": lease_token,
                "progress": progress,
                "extend_lease_seconds": extend_lease_seconds,
            },
        )

    def fallback_job_to_server(
        self,
        job_id: int,
        *,
        lease_token: str,
        reason: str,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/client-dispatch/{job_id}/fallback-server",
            json_body={
                "client_id": self.client_id,
                "lease_token": lease_token,
                "reason": reason[:500],
            },
        )

    def recover_job(
        self,
        job_id: int,
        *,
        idempotency_key: str,
        final_status: str | None = None,
        steps: list[StepEvent] | None = None,
        rounds: list[RoundResult] | None = None,
        summary: RunSummary | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "client_id": self.client_id,
            "idempotency_key": idempotency_key,
            "steps": [step.to_dict() for step in (steps or [])],
            "rounds": [rnd.to_dict() for rnd in (rounds or [])],
            "summary": summary.summary if summary is not None else {},
        }
        if final_status is not None:
            payload["final_status"] = final_status
        elif summary is not None:
            payload["final_status"] = summary.status
        if summary is not None and summary.error_message:
            payload["error_message"] = summary.error_message
        return self._request("POST", f"/client-dispatch/{job_id}/recover", json_body=payload)

    def wait_dispatch_events(self, *, timeout: float = 15.0) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/client-dispatch/events?client_id={self.client_id}&timeout={timeout}",
        )

    def create_client_run(
        self,
        *,
        project_id: int,
        case_id: int,
        device_id: int | None = None,
        device_serial: str | None = None,
        dispatch_job_id: int | None = None,
        idempotency_key: str | None = None,
        environment: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "client_id": self.client_id,
            "project_id": project_id,
            "case_id": case_id,
        }
        if device_id is not None:
            body["device_id"] = device_id
        if device_serial is not None:
            body["device_serial"] = device_serial
        if dispatch_job_id is not None:
            body["dispatch_job_id"] = dispatch_job_id
        if idempotency_key is not None:
            body["idempotency_key"] = idempotency_key
        if environment is not None:
            body["environment"] = environment
        return self._request("POST", "/client-runs", json_body=body)

    def report_client_run_steps(
        self,
        run_id: int,
        *,
        steps: list[StepEvent],
        idempotency_key: str,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/client-runs/{run_id}/steps",
            json_body={
                "client_id": self.client_id,
                "idempotency_key": idempotency_key,
                "steps": [
                    {
                        **step.to_dict(),
                        "screenshot_url": step.screenshot_url or step.screenshot_path,
                    }
                    for step in steps
                ],
            },
        )

    def finish_client_run(
        self,
        run_id: int,
        *,
        status: str,
        duration_ms: int,
        idempotency_key: str,
        error_message: str | None = None,
        result_summary: dict[str, Any] | None = None,
        dispatch_job_id: int | None = None,
        lease_token: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "client_id": self.client_id,
            "status": status,
            "duration_ms": duration_ms,
            "idempotency_key": idempotency_key,
            "result_summary": result_summary or {},
        }
        if error_message is not None:
            body["error_message"] = error_message
        if dispatch_job_id is not None:
            body["dispatch_job_id"] = dispatch_job_id
        if lease_token is not None:
            body["lease_token"] = lease_token
        return self._request("POST", f"/client-runs/{run_id}/finish", json_body=body)

    def create_client_special_run(
        self,
        *,
        task_id: int,
        device_id: int | None = None,
        device_serial: str | None = None,
        dispatch_job_id: int | None = None,
        idempotency_key: str | None = None,
        claim_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "client_id": self.client_id,
            "task_id": task_id,
        }
        if device_id is not None:
            body["device_id"] = device_id
        if device_serial is not None:
            body["device_serial"] = device_serial
        if dispatch_job_id is not None:
            body["dispatch_job_id"] = dispatch_job_id
        if idempotency_key is not None:
            body["idempotency_key"] = idempotency_key
        if claim_id is not None:
            body["claim_id"] = claim_id
        return self._request("POST", "/client-special", json_body=body)

    def finish_client_special_run(
        self,
        run_id: int,
        *,
        status: str,
        duration_ms: int,
        idempotency_key: str,
        summary: dict[str, Any] | None = None,
        metrics: list[dict[str, Any]] | None = None,
        incidents: list[dict[str, Any]] | None = None,
        events: list[dict[str, Any]] | None = None,
        dispatch_job_id: int | None = None,
        lease_token: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "client_id": self.client_id,
            "status": status,
            "duration_ms": duration_ms,
            "idempotency_key": idempotency_key,
            "summary": summary or {},
            "metrics": metrics or [],
            "incidents": incidents or [],
            "events": events or [],
        }
        if dispatch_job_id is not None:
            body["dispatch_job_id"] = dispatch_job_id
        if lease_token is not None:
            body["lease_token"] = lease_token
        return self._request("POST", f"/client-special/{run_id}/finish", json_body=body)

    def upload_client_special_artifact(
        self,
        run_id: int,
        *,
        artifact_type: str,
        file_path: str | Path,
        file_name: str | None = None,
        content_type: str = "application/octet-stream",
        idempotency_key: str,
    ) -> dict[str, Any]:
        src = Path(file_path)
        name = file_name or src.name
        with src.open("rb") as fh:
            return self._request(
                "POST",
                f"/client-special/{run_id}/artifacts",
                data={
                    "client_id": self.client_id,
                    "artifact_type": artifact_type,
                    "idempotency_key": idempotency_key,
                },
                files={"file": (name, fh, content_type)},
            )

    def get_uploaded_artifact_chunks(self, run_id: int, upload_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/client-special/{run_id}/artifacts/chunk/{upload_id}",
            params={"client_id": self.client_id},
        )

    def upload_client_special_artifact_chunk(
        self,
        run_id: int,
        *,
        upload_id: str,
        chunk_index: int,
        total_chunks: int,
        chunk_bytes: bytes,
        file_name: str = "chunk.bin",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/client-special/{run_id}/artifacts/chunk",
            data={
                "client_id": self.client_id,
                "upload_id": upload_id,
                "chunk_index": str(chunk_index),
                "total_chunks": str(total_chunks),
            },
            files={"file": (file_name, chunk_bytes, "application/octet-stream")},
        )

    def complete_client_special_artifact_chunks(
        self,
        run_id: int,
        *,
        upload_id: str,
        artifact_type: str,
        file_name: str,
        total_chunks: int,
        idempotency_key: str,
        content_type: str = "application/octet-stream",
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "client_id": self.client_id,
            "upload_id": upload_id,
            "artifact_type": artifact_type,
            "file_name": file_name,
            "total_chunks": total_chunks,
            "idempotency_key": idempotency_key,
            "content_type": content_type,
        }
        if expected_sha256:
            body["expected_sha256"] = expected_sha256
        return self._request("POST", f"/client-special/{run_id}/artifacts/complete", json_body=body)

    def list_client_tasks(self) -> list[dict[str, Any]]:
        res = self._request("GET", "/client-tasks", params={"client_id": self.client_id})
        if isinstance(res, list):
            return [item for item in res if isinstance(item, dict)]
        if isinstance(res, dict) and isinstance(res.get("items"), list):
            return [item for item in res["items"] if isinstance(item, dict)]
        return []
