"""Client protocol constants and transport-injectable HTTPS adapter."""

from __future__ import annotations

from typing import Any, Callable

from atp_device_engine.models import DeviceInfo, RoundResult, RunSummary, StepEvent

CLIENT_PROTOCOL_VERSION = "1.0"
DEFAULT_LEASE_TTL_SECONDS = 90
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 15
CLIENT_OFFLINE_TIMEOUT_SECONDS = 45

RequestFn = Callable[..., dict[str, Any]]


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
