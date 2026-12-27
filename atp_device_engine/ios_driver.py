"""Pure-Python cross-platform iOS USB discovery (pymobiledevice3 / xcrun) & W3C WebDriverAgent client."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Any
from urllib import error as url_error, request as url_request


@dataclass(slots=True)
class IosDeviceInfo:
    """Normalized physical iOS device snapshot discovered on macOS / Windows hosts."""

    udid: str
    name: str | None = None
    model: str | None = None
    os_version: str | None = None
    connection_type: str = "usb"
    status: str = "online"
    wda_local_port: int = 8100

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _subprocess_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return kwargs


def _parse_pymobiledevice3_list(raw_json: str) -> list[IosDeviceInfo]:
    try:
        items = json.loads(raw_json or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(items, list):
        return []
    devices: list[IosDeviceInfo] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        udid = str(item.get("Identifier") or item.get("UniqueDeviceID") or item.get("udid") or "").strip()
        if not udid or udid in seen:
            continue
        seen.add(udid)
        conn = str(item.get("ConnectionType") or "USB").lower()
        devices.append(
            IosDeviceInfo(
                udid=udid,
                name=str(item.get("DeviceName") or "").strip() or None,
                model=str(item.get("ProductType") or item.get("DeviceClass") or "").strip() or None,
                os_version=str(item.get("ProductVersion") or "").strip() or None,
                connection_type="network" if "network" in conn or "wifi" in conn else "usb",
                status="online",
            )
        )
    return devices


def _parse_xctrace_list(raw: str) -> list[IosDeviceInfo]:
    devices: list[IosDeviceInfo] = []
    seen: set[str] = set()
    in_devices = False
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("== Devices"):
            in_devices = True
            continue
        if stripped.startswith("=="):
            in_devices = False
            continue
        if not in_devices or not stripped or "Simulator" in stripped:
            continue
        # Format: "iPhone 15 (17.4) (00008130-001234567890001E)"
        match = re.match(r"^(.+?)\s*\(([^()]+)\)\s*\(([A-Fa-f0-9-]{8,64})\)\s*$", stripped)
        if not match:
            continue
        name, os_ver, udid = match.group(1).strip(), match.group(2).strip(), match.group(3).strip()
        if udid in seen or len(udid) < 12:
            continue
        seen.add(udid)
        devices.append(IosDeviceInfo(udid=udid, name=name or None, os_version=os_ver or None, status="online"))
    return devices


def discover_ios_devices(
    *,
    pymobiledevice3_bin: str | None = None,
    timeout: int = 8,
) -> list[IosDeviceInfo]:
    """Discover physical USB iOS devices via ``pymobiledevice3``, ``idevice_id``, or ``xcrun xctrace``."""
    pm3 = (
        (pymobiledevice3_bin or "").strip()
        or os.environ.get("ATP_PYMOBILEDEVICE3_BIN")
        or shutil.which("pymobiledevice3")
    )
    if pm3:
        try:
            proc = subprocess.run(
                [pm3, "usbmux", "list", "--no-color"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **_subprocess_kwargs(),
            )
            if proc.returncode == 0:
                parsed = _parse_pymobiledevice3_list(proc.stdout)
                if parsed:
                    return parsed
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            pass

    if sys.platform == "darwin":
        xcrun = shutil.which("xcrun")
        if xcrun:
            try:
                proc = subprocess.run(
                    [xcrun, "xctrace", "list", "devices"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
                if proc.returncode == 0:
                    return _parse_xctrace_list(proc.stdout)
            except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
                pass

    idevice_id = shutil.which("idevice_id")
    if idevice_id:
        try:
            proc = subprocess.run(
                [idevice_id, "-l"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **_subprocess_kwargs(),
            )
            if proc.returncode == 0:
                return [
                    IosDeviceInfo(udid=line.strip(), status="online")
                    for line in proc.stdout.splitlines()
                    if line.strip()
                ]
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            pass

    return []


def build_wda_forward_command(
    udid: str,
    *,
    local_port: int = 8100,
    device_port: int = 8100,
    prefer: str = "auto",
) -> list[str]:
    """Return CLI args to forward a local loopback TCP port to WDA on an iOS device over USB."""
    pm3 = shutil.which("pymobiledevice3")
    iproxy = shutil.which("iproxy")
    if prefer == "pymobiledevice3" or (prefer == "auto" and pm3):
        exe = pm3 or "pymobiledevice3"
        return [exe, "usbmux", "forward", "--serial", udid, str(local_port), str(device_port)]
    exe = iproxy or "iproxy"
    return [exe, "-u", udid, str(local_port), str(device_port)]


class IosWdaError(RuntimeError):
    """Raised when WDA / Appium HTTP protocol returns an error."""


class IosWdaClient:
    """Zero-dependency W3C WebDriverAgent HTTP client communicating with local USB tunnel."""

    def __init__(self, base_url: str = "http://127.0.0.1:8100", *, timeout: float = 20.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = max(2.0, float(timeout))
        self.session_id: str | None = None

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        req = url_request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with url_request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except url_error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise IosWdaError(f"WDA HTTP {exc.code}: {err_body[:300]}") from exc
        except OSError as exc:
            raise IosWdaError(f"无法连接本地 WDA 服务 ({url}): {exc}") from exc

        try:
            parsed = json.loads(raw or "{}")
        except json.JSONDecodeError as exc:
            raise IosWdaError(f"WDA 返回了非 JSON 响应: {raw[:200]}") from exc
        value = parsed.get("value", parsed) if isinstance(parsed, dict) else parsed
        if isinstance(value, dict) and value.get("error"):
            raise IosWdaError(f"WDA 错误: {value.get('message') or value.get('error')}")
        return parsed

    def status(self) -> dict[str, Any]:
        res = self._request("GET", "/status")
        return res if isinstance(res, dict) else {}

    def create_session(self, bundle_id: str | None = None) -> str:
        caps: dict[str, Any] = {"alwaysMatch": {"platformName": "iOS"}, "firstMatch": [{}]}
        if bundle_id:
            caps["alwaysMatch"]["appium:bundleId"] = bundle_id
            caps["alwaysMatch"]["bundleId"] = bundle_id
        res = self._request("POST", "/session", {"capabilities": caps})
        val = res.get("value", {}) if isinstance(res, dict) else {}
        sid = (val.get("sessionId") if isinstance(val, dict) else None) or (
            res.get("sessionId") if isinstance(res, dict) else None
        )
        if not sid:
            raise IosWdaError("WDA 未返回有效的 sessionId")
        self.session_id = str(sid)
        return self.session_id

    def ensure_session(self, bundle_id: str | None = None) -> str:
        if self.session_id:
            return self.session_id
        return self.create_session(bundle_id)

    def delete_session(self) -> None:
        if not self.session_id:
            return
        try:
            self._request("DELETE", f"/session/{self.session_id}")
        except Exception:
            pass
        finally:
            self.session_id = None

    def screenshot(self) -> bytes:
        path = f"/session/{self.session_id}/screenshot" if self.session_id else "/screenshot"
        res = self._request("GET", path)
        b64 = res.get("value") if isinstance(res, dict) else ""
        if not isinstance(b64, str) or not b64:
            raise IosWdaError("WDA 未返回有效的截图 Base64")
        return base64.b64decode(b64)

    def source(self) -> str:
        path = f"/session/{self.session_id}/source" if self.session_id else "/source"
        res = self._request("GET", path)
        val = res.get("value") if isinstance(res, dict) else ""
        return str(val or "")

    @staticmethod
    def _locator(strategy: str, value: str) -> dict[str, str]:
        if not value:
            raise IosWdaError("缺少 iOS 定位值")
        using = {
            "accessibility_id": "accessibility id",
            "predicate": "predicate string",
            "class_chain": "class chain",
            "class_name": "class name",
        }
        return {"using": using.get(strategy, strategy), "value": value}

    def count_visible_elements(self, strategy: str, value: str) -> int:
        locator = self._locator(strategy, value)
        sid = self.ensure_session()
        response = self._request("POST", f"/session/{sid}/elements", locator)
        items = response.get("value") if isinstance(response, dict) else None
        if not isinstance(items, list):
            raise IosWdaError("WDA 未返回有效的元素列表")
        count = 0
        for item in items:
            key = (
                (item.get("element-6066-11e4-a52e-4f735466cecf") or item.get("ELEMENT"))
                if isinstance(item, dict)
                else None
            )
            if not key:
                raise IosWdaError("WDA 未返回有效的元素标识")
            result = self._request("GET", f"/session/{sid}/element/{key}/displayed")
            if not isinstance(result, dict) or not isinstance(result.get("value"), bool):
                raise IosWdaError("WDA 可见性响应无效")
            count += int(result["value"])
        return count

    def find_element(self, strategy: str, value: str) -> str:
        locator = self._locator(strategy, value)
        sid = self.ensure_session()
        response = self._request("POST", f"/session/{sid}/element", locator)
        element = response.get("value") if isinstance(response, dict) else None
        if isinstance(element, dict):
            key = element.get("element-6066-11e4-a52e-4f735466cecf") or element.get("ELEMENT")
            if key:
                return str(key)
        raise IosWdaError("WDA 未返回有效的元素标识")

    def click_element(self, element: str) -> None:
        self._request("POST", f"/session/{self.ensure_session()}/element/{element}/click", {})

    def fill_element(self, element: str, text: str, *, clear: bool) -> None:
        path = f"/session/{self.ensure_session()}/element/{element}"
        if clear:
            self._request("POST", f"{path}/clear", {})
        self._request("POST", f"{path}/value", {"text": text, "value": list(text)})

    def tap(self, x: int, y: int) -> None:
        sid = self.ensure_session()
        self._request(
            "POST",
            f"/session/{sid}/actions",
            {
                "actions": [
                    {
                        "type": "pointer",
                        "id": "finger1",
                        "parameters": {"pointerType": "touch"},
                        "actions": [
                            {"type": "pointerMove", "duration": 0, "x": int(x), "y": int(y)},
                            {"type": "pointerDown", "button": 0},
                            {"type": "pause", "duration": 60},
                            {"type": "pointerUp", "button": 0},
                        ],
                    }
                ]
            },
        )

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        sid = self.ensure_session()
        dur = max(100, min(int(duration_ms), 5000))
        self._request(
            "POST",
            f"/session/{sid}/actions",
            {
                "actions": [
                    {
                        "type": "pointer",
                        "id": "finger1",
                        "parameters": {"pointerType": "touch"},
                        "actions": [
                            {"type": "pointerMove", "duration": 0, "x": int(x1), "y": int(y1)},
                            {"type": "pointerDown", "button": 0},
                            {"type": "pointerMove", "duration": dur, "x": int(x2), "y": int(y2)},
                            {"type": "pointerUp", "button": 0},
                        ],
                    }
                ]
            },
        )

    def send_keys(self, text: str) -> None:
        sid = self.ensure_session()
        self._request("POST", f"/session/{sid}/wda/keys", {"value": list(text)})

    def press_home(self) -> None:
        self._request("POST", "/wda/homescreen", {})

    def launch_app(self, bundle_id: str) -> None:
        sid = self.ensure_session(bundle_id)
        self._request("POST", f"/session/{sid}/wda/apps/launch", {"bundleId": bundle_id})

    def terminate_app(self, bundle_id: str) -> None:
        sid = self.ensure_session(bundle_id)
        self._request("POST", f"/session/{sid}/wda/apps/terminate", {"bundleId": bundle_id})
