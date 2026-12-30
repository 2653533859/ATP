"""Background ADB USB device discovery, heartbeat, and remote logout sync service."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import http.cookiejar
import logging
import os
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from typing import Any, AsyncIterator, Callable

import httpx

from atp_device_engine import (
    AdbDriver,
    DeviceInfo,
    IosDeviceInfo,
    LocalWalOutboxSink,
    check_playwright_runtime,
    device_info_to_register_payload,
    discover_ios_devices,
)
from atp_device_engine.scrcpy import resolve_scrcpy_server_jar
from desktop.gateway.config import GatewayConfig

logger = logging.getLogger(__name__)
type RegistrationContext = tuple[str, str, dict[str, str]]


class _NoOpCookieJar(http.cookiejar.CookieJar):
    """Disable client-level CookieJar mutation so concurrent requests use explicit Cookie headers."""

    def set_cookie(self, *args: Any, **kwargs: Any) -> None:
        return None

    def set_cookie_if_ok(self, *args: Any, **kwargs: Any) -> None:
        return None

    def extract_cookies(self, *args: Any, **kwargs: Any) -> None:
        return None

    def add_cookie_header(self, *args: Any, **kwargs: Any) -> None:
        return None


class DesktopDeviceSyncService:
    """Scans local USB Android devices and synchronizes ownership/heartbeat over HTTPS."""

    def __init__(
        self,
        config: GatewayConfig,
        *,
        driver: AdbDriver | None = None,
        remote_transport: httpx.AsyncBaseTransport | None = None,
        active_stream_serials_fn: Callable[[], set[str]] | None = None,
        offline_debounce_scans: int = 2,
        quick_recheck_delay_sec: float = 0.5,
    ) -> None:
        self.config = config
        self.driver = driver or AdbDriver(adb_binary=config.adb_path)
        self.remote_transport = remote_transport
        self._active_stream_serials_fn = active_stream_serials_fn
        self._offline_debounce_scans = max(1, int(offline_debounce_scans))
        self._quick_recheck_delay_sec = max(0.0, float(quick_recheck_delay_sec))
        self.outbox = LocalWalOutboxSink(config.outbox_db_path)

        self.local_devices: list[DeviceInfo] = []
        self.local_serials: set[str] = set()
        self.device_id_to_serial: dict[int, str] = {}
        self.serial_to_device_id: dict[str, int] = {}
        self.last_registered_devices: dict[str, dict[str, Any]] = {}
        self.local_ios_devices: list[IosDeviceInfo] = []
        self.local_ios_udids: set[str] = set()
        self.ios_wda_ports: dict[str, int] = {}

        self.connected: bool = False
        self.authenticated: bool = False
        self.last_sync_at: str | None = None
        self.last_error: str | None = None

        self._session_cookies: dict[str, str] = {}
        self._auth_header: str | None = None
        self._registration: tuple[RegistrationContext, int | None] | None = None
        self._registered_serial_snapshot: tuple[Any, ...] | None = None
        self._offline_miss_counts: dict[str, int] = {}
        self._sync_lock = asyncio.Lock()
        self._client_lock = asyncio.Lock()
        self._shared_client: httpx.AsyncClient | None = None
        self._shared_client_base_url: str = ""
        self._shared_client_loop: asyncio.AbstractEventLoop | None = None
        self._client_refs: dict[int, int] = {}
        self._retired_clients: dict[int, httpx.AsyncClient] = {}
        self._last_adb_scan_at: float = 0.0
        self._adb_scan_ttl_sec: float = 2.0
        self._adb_scan_lock = asyncio.Lock()

    @staticmethod
    def _trust_env() -> bool:
        return os.environ.get("ATP_DESKTOP_TRUST_ENV", "").strip().lower() in {"1", "true", "yes", "on"}

    def build_remote_client(self, *, timeout: float = 15.0) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {
            "base_url": self.config.server_url,
            "timeout": timeout,
            "follow_redirects": False,
            "trust_env": self._trust_env(),
            "cookies": _NoOpCookieJar(),
            "limits": httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=60.0),
        }
        if self.remote_transport is not None:
            kwargs["transport"] = self.remote_transport
        return httpx.AsyncClient(**kwargs)

    @asynccontextmanager
    async def acquire_remote_client(self) -> AsyncIterator[httpx.AsyncClient]:
        """Yield a pooled Keep-Alive ``httpx.AsyncClient`` bound to current loop and ``server_url``."""
        loop = asyncio.get_running_loop()
        target_url = (self.config.server_url or "").strip().rstrip("/")
        old_to_close: httpx.AsyncClient | None = None
        old_loop_to_schedule: asyncio.AbstractEventLoop | None = None
        async with self._client_lock:
            if (
                self._shared_client is None
                or self._shared_client.is_closed
                or self._shared_client_base_url != target_url
                or self._shared_client_loop is not loop
            ):
                old_client = self._shared_client
                old_loop = self._shared_client_loop
                if old_client is not None and not old_client.is_closed:
                    if self._client_refs.get(id(old_client), 0) > 0:
                        self._retired_clients[id(old_client)] = old_client
                    elif old_loop is loop:
                        old_to_close = old_client
                    elif old_loop is not None and not old_loop.is_closed():
                        old_to_close = old_client
                        old_loop_to_schedule = old_loop
                self._shared_client = self.build_remote_client(timeout=60.0)
                self._shared_client_base_url = target_url
                self._shared_client_loop = loop
            client = self._shared_client
            client_id = id(client)
            self._client_refs[client_id] = self._client_refs.get(client_id, 0) + 1
        if old_to_close is not None:
            if old_loop_to_schedule is not None:
                try:
                    asyncio.run_coroutine_threadsafe(old_to_close.aclose(), old_loop_to_schedule)
                except Exception:
                    pass
            else:
                try:
                    await old_to_close.aclose()
                except Exception:
                    pass
        try:
            yield client
        finally:
            retired_to_close: httpx.AsyncClient | None = None
            async with self._client_lock:
                remaining = self._client_refs.get(client_id, 1) - 1
                if remaining <= 0:
                    self._client_refs.pop(client_id, None)
                    retired = self._retired_clients.pop(client_id, None)
                    if retired is not None and not retired.is_closed:
                        retired_to_close = retired
                else:
                    self._client_refs[client_id] = remaining
            if retired_to_close is not None:
                try:
                    await retired_to_close.aclose()
                except Exception:
                    pass

    async def close_remote_client(self, *, if_current: httpx.AsyncClient | None = None) -> None:
        """只淘汰发生断连的那一代连接池，正在使用的租约归还后再关闭。"""
        client_to_close: httpx.AsyncClient | None = None
        async with self._client_lock:
            client = self._shared_client
            if if_current is not None and client is not if_current:
                return
            self._shared_client = None
            self._shared_client_base_url = ""
            self._shared_client_loop = None
            if client is not None and not client.is_closed:
                if self._client_refs.get(id(client), 0) > 0:
                    self._retired_clients[id(client)] = client
                else:
                    client_to_close = client
        if client_to_close is not None:
            try:
                await client_to_close.aclose()
            except Exception:
                pass

    def capture_request_auth(self, *, cookie_header: str | None, authorization: str | None) -> None:
        """Capture user session cookie / bearer token seen by the same-origin proxy."""
        if authorization:
            self._auth_header = authorization.strip() or self._auth_header
        if cookie_header:
            parsed = SimpleCookie()
            try:
                parsed.load(cookie_header)
                for key, morsel in parsed.items():
                    if morsel.value:
                        self._session_cookies[key] = morsel.value
            except Exception:
                pass

    def capture_set_cookie_headers(self, set_cookie_values: list[str]) -> None:
        """Update stored session cookies whenever remote ``/auth/login`` sets cookies."""
        for raw in set_cookie_values:
            parsed = SimpleCookie()
            try:
                parsed.load(raw)
                for key, morsel in parsed.items():
                    max_age = str(morsel.get("max-age") or "").strip()
                    if max_age == "0" or not morsel.value:
                        self._session_cookies.pop(key, None)
                    else:
                        self._session_cookies[key] = morsel.value
            except Exception:
                continue

    def clear_auth(self) -> None:
        self._session_cookies.clear()
        self._auth_header = None
        self.authenticated = False
        self._registered_serial_snapshot = None
        self._registration = None

    def _remote_auth_headers(self) -> dict[str, str]:
        headers = {"X-Requested-With": "XMLHttpRequest"}
        if self._auth_header:
            headers["Authorization"] = self._auth_header
        cookie_items = list(self._session_cookies.items())
        if cookie_items:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookie_items)
        return headers

    def _has_auth_credentials(self) -> bool:
        return bool(self._auth_header or self._session_cookies)

    def registration_context(self) -> RegistrationContext:
        return str(httpx.URL(self.config.server_url)).rstrip("/"), self.config.client_id, self._remote_auth_headers()

    @property
    def outbox_prefix(self) -> str:
        return f"{str(httpx.URL(self.config.server_url)).rstrip('/')}|{self.config.client_id}|"

    @property
    def outbox_scope(self) -> str | None:
        """Only a successful device registration identifies the user of this server and client."""
        return self.scope_for(self.registration_context())

    def scope_for(self, context: RegistrationContext) -> str | None:
        registration = self._registration
        if not registration or registration[0] != context or registration[1] is None:
            return None
        server, client_id, _ = context
        return f"{server}|{client_id}|{registration[1]}"

    def invalidate_registration(self, context: RegistrationContext) -> None:
        if self._registration and self._registration[0] == context:
            self._registration = None
            self.authenticated = False

    def update_device_mappings(self, devices_payload: list[dict[str, Any]]) -> None:
        id_to_serial: dict[int, str] = {}
        serial_to_id: dict[str, int] = {}
        for item in devices_payload:
            serial = str(item.get("serial") or "").strip()
            dev_id = item.get("id")
            if serial and isinstance(dev_id, int):
                id_to_serial[dev_id] = serial
                serial_to_id[serial] = dev_id
        if id_to_serial:
            self.device_id_to_serial.update(id_to_serial)
            self.serial_to_device_id.update(serial_to_id)
        for item in devices_payload:
            serial = str(item.get("serial") or "").strip()
            if serial:
                self.last_registered_devices[serial] = dict(item)

    def drop_local_serial(self, serial: str) -> None:
        """Immediately evict a manually disconnected serial without waiting for offline debounce."""
        cleaned = str(serial or "").strip()
        if not cleaned:
            return
        self._offline_miss_counts.pop(cleaned, None)
        self.local_serials.discard(cleaned)
        self.local_devices = [dev for dev in self.local_devices if dev.serial != cleaned]
        self._registered_serial_snapshot = None

    def _active_stream_serials(self) -> set[str]:
        if self._active_stream_serials_fn is None:
            return set()
        try:
            return {str(s).strip() for s in (self._active_stream_serials_fn() or ()) if str(s).strip()}
        except Exception:
            return set()

    def _scan_adb_once(self) -> tuple[bool, list[DeviceInfo]]:
        driver_cls = type(self.driver)
        checked_fn = getattr(self.driver, "scan_devices_checked", None)
        if callable(checked_fn) and (
            getattr(driver_cls, "scan_devices_checked", None) is not AdbDriver.scan_devices_checked
            or getattr(driver_cls, "scan_devices", None) is AdbDriver.scan_devices
        ):
            return checked_fn()
        return True, self.driver.scan_devices()

    def resolve_local_serial(self, *, device_id: int | None = None, serial: str | None = None) -> str | None:
        active_streams = self._active_stream_serials()
        if serial:
            cleaned = serial.strip()
            if cleaned in self.local_serials or cleaned in active_streams:
                return cleaned
            # Fallback to live check when stream opens immediately after plugging USB cable
            scan_ok, scanned_list = self._scan_adb_once()
            self._last_adb_scan_at = time.monotonic()
            if scan_ok:
                scanned = {dev.serial for dev in scanned_list if dev.status == "device"}
                self.local_serials.update(scanned)
                if cleaned in scanned:
                    return cleaned
            return None
        if device_id is not None:
            mapped = self.device_id_to_serial.get(int(device_id))
            if mapped:
                if mapped in self.local_serials or mapped in active_streams:
                    return mapped
                scan_ok, scanned_list = self._scan_adb_once()
                self._last_adb_scan_at = time.monotonic()
                if scan_ok:
                    scanned = {dev.serial for dev in scanned_list if dev.status == "device"}
                    self.local_serials.update(scanned)
                    if mapped in scanned:
                        return mapped
        return None

    async def aresolve_local_serial(self, *, device_id: int | None = None, serial: str | None = None) -> str | None:
        """Async variant of resolve_local_serial that runs ADB scans off the event loop with short TTL throttling."""
        active_streams = self._active_stream_serials()
        candidate: str | None = None
        if serial:
            cleaned = serial.strip()
            if cleaned in self.local_serials or cleaned in active_streams:
                return cleaned
            candidate = cleaned
        elif device_id is not None:
            mapped = self.device_id_to_serial.get(int(device_id))
            if not mapped:
                return None
            if mapped in self.local_serials or mapped in active_streams:
                return mapped
            candidate = mapped
        if not candidate:
            return None

        async with self._adb_scan_lock:
            active_now = self._active_stream_serials()
            if candidate in self.local_serials or candidate in active_now:
                return candidate
            now = time.monotonic()
            if (now - self._last_adb_scan_at) < self._adb_scan_ttl_sec:
                return None
            scan_ok, scanned_list = await asyncio.to_thread(self._scan_adb_once)
            self._last_adb_scan_at = time.monotonic()
            if scan_ok:
                scanned = {dev.serial for dev in scanned_list if dev.status == "device"}
                self.local_serials.update(scanned)
                if candidate in scanned:
                    return candidate
        return None

    async def refresh_local_adb(self) -> list[DeviceInfo]:
        prev_online_by_serial = {dev.serial: dev for dev in self.local_devices if dev.status != "offline"}
        scan_ok, devices = await asyncio.to_thread(self._scan_adb_once)
        if not scan_ok:
            logger.warning(
                "Local ADB scan failed or timed out; retaining previous %d device(s)", len(self.local_devices)
            )
            return self.local_devices

        online_now = {dev.serial for dev in devices if dev.status == "device"}
        missing_or_dropped = set(prev_online_by_serial) - online_now
        if missing_or_dropped and self._quick_recheck_delay_sec > 0:
            await asyncio.sleep(self._quick_recheck_delay_sec)
            recheck_ok, recheck_devices = await asyncio.to_thread(self._scan_adb_once)
            if recheck_ok:
                devices = recheck_devices
                online_now = {dev.serial for dev in devices if dev.status == "device"}
                missing_or_dropped = set(prev_online_by_serial) - online_now
            else:
                logger.warning("ADB re-check scan failed; retaining previous device state")
                return self.local_devices

        active_streams = self._active_stream_serials()
        devices_by_serial: dict[str, DeviceInfo] = {dev.serial: dev for dev in devices}
        for serial in list(online_now):
            self._offline_miss_counts.pop(serial, None)

        effective_devices: list[DeviceInfo] = []
        for dev in devices:
            if dev.serial in missing_or_dropped and dev.status == "offline":
                if dev.serial in active_streams:
                    self._offline_miss_counts.pop(dev.serial, None)
                    effective_devices.append(prev_online_by_serial[dev.serial])
                    continue
                miss = self._offline_miss_counts.get(dev.serial, 0) + 1
                self._offline_miss_counts[dev.serial] = miss
                if miss < self._offline_debounce_scans:
                    effective_devices.append(prev_online_by_serial[dev.serial])
                    continue
            effective_devices.append(dev)

        for serial in sorted(missing_or_dropped):
            if serial in devices_by_serial:
                continue
            if serial in active_streams:
                self._offline_miss_counts.pop(serial, None)
                effective_devices.append(prev_online_by_serial[serial])
                continue
            miss = self._offline_miss_counts.get(serial, 0) + 1
            self._offline_miss_counts[serial] = miss
            if miss < self._offline_debounce_scans:
                effective_devices.append(prev_online_by_serial[serial])
            else:
                self._offline_miss_counts.pop(serial, None)

        self.local_devices = effective_devices
        self.local_serials = {dev.serial for dev in effective_devices if dev.status != "offline"}
        try:
            ios_devices = await asyncio.to_thread(discover_ios_devices)
        except Exception:
            ios_devices = []
        self.local_ios_devices = ios_devices
        self.local_ios_udids = {dev.udid for dev in ios_devices if dev.status != "offline"}
        for ios_dev in ios_devices:
            self.ios_wda_ports.setdefault(ios_dev.udid, ios_dev.wda_local_port)
        return effective_devices

    async def check_server_health(self) -> bool:
        if not self.config.server_url:
            self.connected = False
            return False
        try:
            async with self.acquire_remote_client() as client:
                resp = await client.get("/health", timeout=5.0)
                self.connected = resp.status_code < 500
                if not self.connected:
                    self.last_error = f"服务端健康检查异常: HTTP {resp.status_code}"
                return self.connected
        except Exception as exc:
            self.connected = False
            self.last_error = f"无法连接服务端: {exc}"
            return False

    def _normalized_platform(self) -> str:
        raw = (self.config.platform or "").lower()
        if raw.startswith("win"):
            return "windows"
        if raw == "darwin":
            return "darwin"
        return "linux"

    def _capabilities_list(self) -> list[str]:
        caps = ["android", "local_mirror"]
        if getattr(self.driver, "adb_binary", None):
            caps.append("adb")
            from desktop.gateway.agent import agent_available

            if agent_available():
                caps.append("android_agent")
        if resolve_scrcpy_server_jar(self.config.scrcpy_server_path) is not None:
            caps.append("scrcpy")
        if self.local_ios_devices or self._normalized_platform() == "darwin":
            caps.append("ios")
        web_ok, _, _ = check_playwright_runtime(self.config.playwright_browsers_path)
        if web_ok:
            caps.append("web_playwright")
        return caps

    def _ios_payload_list(self) -> list[dict[str, Any]]:
        return [
            {
                "udid": dev.udid,
                "status": "online" if dev.status != "offline" else "offline",
                "name": dev.name,
                "model": dev.model,
                "os_version": dev.os_version,
                "wda_local_port": self.ios_wda_ports.get(dev.udid, dev.wda_local_port),
            }
            for dev in self.local_ios_devices
        ]

    async def sync_once(self) -> dict[str, Any]:
        async with self._sync_lock:
            devices = await self.refresh_local_adb()
            snapshot = (
                tuple(sorted((dev.serial, dev.status) for dev in devices)),
                tuple(sorted((dev.udid, dev.status) for dev in self.local_ios_devices)),
            )

            if not self.config.server_url:
                self.connected = False
                self.last_error = "尚未配置服务端地址"
                return self.info_snapshot()

            if not self._has_auth_credentials():
                await self.check_server_health()
                self.authenticated = False
                return self.info_snapshot()

            try:
                async with self.acquire_remote_client() as client:
                    context = self.registration_context()
                    registration = self._registration
                    registering = (
                        self._registered_serial_snapshot != snapshot or not registration or registration[0] != context
                    )
                    if registering:
                        payload = {
                            "client_id": self.config.client_id,
                            "machine_name": self.config.machine_name,
                            "platform": self._normalized_platform(),
                            "capabilities": self._capabilities_list(),
                            "devices": [device_info_to_register_payload(dev) for dev in devices],
                            "ios_devices": self._ios_payload_list(),
                        }
                        resp = await client.post(
                            "/api/v1/client-devices/register",
                            json=payload,
                            headers=context[2],
                            timeout=15.0,
                        )
                    else:
                        payload = {
                            "client_id": self.config.client_id,
                            "devices": [device_info_to_register_payload(dev) for dev in devices],
                            "ios_devices": self._ios_payload_list(),
                            "capabilities": self._capabilities_list(),
                        }
                        resp = await client.post(
                            "/api/v1/client-devices/heartbeat",
                            json=payload,
                            headers=context[2],
                            timeout=15.0,
                        )

                    if context != self.registration_context():
                        return self.info_snapshot()
                    if resp.status_code in {401, 403}:
                        self.invalidate_registration(context)
                        self.connected = True
                        self.authenticated = False
                        self.last_error = "登录状态已失效，请重新登录"
                        return self.info_snapshot()
                    resp.raise_for_status()
                    data = resp.json()
                    if registering:
                        node = data.get("node") if isinstance(data, dict) else None
                        self._registration = context, node.get("owner_id") if isinstance(node, dict) else None
                    if isinstance(data, dict) and isinstance(data.get("devices"), list):
                        self.update_device_mappings(data["devices"])
                    if isinstance(data, dict) and isinstance(data.get("cancel_job_ids"), list):
                        self._pending_cancel_job_ids = [int(jid) for jid in data["cancel_job_ids"]]
                    else:
                        self._pending_cancel_job_ids = []
                    self._registered_serial_snapshot = snapshot
                    self.connected = True
                    self.authenticated = True
                    self.last_sync_at = datetime.now(timezone.utc).isoformat()
                    self.last_error = None
            except Exception as exc:
                logger.warning("Desktop device sync failed: %s", exc)
                self.connected = False
                self.last_error = str(exc)

            return self.info_snapshot()

    async def logout_cleanly(self) -> bool:
        """Notify remote server that this client is shutting down / logging out."""
        serials = sorted(self.local_serials)
        if not self.config.server_url or not self._has_auth_credentials():
            self.clear_auth()
            return False
        ok = False
        try:
            async with self.acquire_remote_client() as client:
                resp = await client.post(
                    "/api/v1/client-devices/logout",
                    json={"client_id": self.config.client_id, "serials": serials},
                    headers=self._remote_auth_headers(),
                    timeout=8.0,
                )
                ok = resp.status_code < 400
        except Exception as exc:
            logger.debug("Desktop logout request skipped: %s", exc)
        finally:
            self.clear_auth()
        return ok

    def info_snapshot(self) -> dict[str, Any]:
        web_ok, web_exe, web_reason = check_playwright_runtime(self.config.playwright_browsers_path)
        return {
            "is_client": True,
            "mode": "client",
            "protocol_version": "1.0",
            "client_id": self.config.client_id,
            "machine_name": self.config.machine_name,
            "platform": self.config.platform,
            "server_url": self.config.server_url,
            "connected": self.connected,
            "authenticated": self.authenticated,
            "local_serials": sorted(self.local_serials),
            "local_ios_udids": sorted(self.local_ios_udids),
            "local_device_ids": {str(dev_id): serial for dev_id, serial in self.device_id_to_serial.items()},
            "pending_outbox_count": self.outbox.pending_count(),
            "adb_available": bool(self.driver.adb_binary),
            "scrcpy_available": resolve_scrcpy_server_jar(self.config.scrcpy_server_path) is not None,
            "web_playwright_available": web_ok,
            "playwright_browser_path": web_exe,
            "web_playwright_reason": web_reason,
            "last_sync_at": self.last_sync_at,
            "last_error": self.last_error,
            "pending_cancel_job_ids": list(getattr(self, "_pending_cancel_job_ids", [])),
        }
