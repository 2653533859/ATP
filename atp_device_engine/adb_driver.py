"""Cross-platform (Windows / macOS / Linux) ADB binary discovery and device scanning."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping

from atp_device_engine.models import DeviceInfo

_ADB_SHELL_META_CHARS = frozenset("\\'\"$&;|<>()`~*?[]{}!^#")
_PROP_BATCH_SEPARATOR = "__ATP_PROP_SEP__"
_BASE_PROPS = (
    "ro.product.model",
    "ro.product.brand",
    "ro.build.version.release",
    "ro.build.version.sdk",
)


def sanitize_adb_input_text(text: str) -> str:
    """Escape shell metacharacters and spaces for ``adb shell input text``."""
    cleaned = "".join(ch for ch in text if ch.isprintable() or ch == "\t")
    escaped: list[str] = []
    for ch in cleaned:
        if ch in (" ", "\t"):
            escaped.append("%s")
        elif ch in _ADB_SHELL_META_CHARS:
            escaped.append(f"\\{ch}")
        else:
            escaped.append(ch)
    return "".join(escaped)


def resolve_adb_binary(
    explicit_path: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
    platform_name: str | None = None,
) -> str:
    """Resolve the best available adb executable across Windows, macOS, and Linux."""
    env_map = env if env is not None else os.environ
    plat = (platform_name or sys.platform).lower()
    is_windows = plat.startswith("win")
    exe_name = "adb.exe" if is_windows else "adb"

    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))

    for var in ("ATP_ADB_HOME",):
        raw = (env_map.get(var) or "").strip()
        if raw:
            base = Path(raw)
            candidates.append(base if base.name.lower() == exe_name else base / exe_name)
            candidates.append(base / "platform-tools" / exe_name)

    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        raw = (env_map.get(var) or "").strip()
        if raw:
            candidates.append(Path(raw) / "platform-tools" / exe_name)

    home = Path(env_map.get("HOME") or Path.home())
    if is_windows:
        local_app_data = (env_map.get("LOCALAPPDATA") or "").strip()
        if local_app_data:
            candidates.append(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
            candidates.append(Path(local_app_data) / "ATP" / "tools" / "platform-tools" / "adb.exe")
    else:
        candidates.extend(
            [
                home / "Library" / "Android" / "sdk" / "platform-tools" / "adb",
                Path("/opt/homebrew/bin/adb"),
                Path("/usr/local/bin/adb"),
                home / "Android" / "Sdk" / "platform-tools" / "adb",
            ]
        )

    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue

    which_hit = shutil.which(exe_name, path=env_map.get("PATH"))
    if which_hit:
        return which_hit
    return exe_name


def parse_adb_devices_output(output: str) -> list[tuple[str, str]]:
    """Parse ``adb devices`` stdout into ``(serial, status)`` tuples."""
    parsed: list[tuple[str, str]] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state in {"device", "offline", "unauthorized"}:
            parsed.append((serial, state))
    return parsed


def parse_wm_size_output(output: str) -> str | None:
    """Extract screen resolution ``WxH`` from ``adb shell wm size`` output."""
    override_match = re.search(r"Override size:\s*(\d+x\d+)", output or "")
    if override_match:
        return override_match.group(1)
    physical_match = re.search(r"(\d+x\d+)", output or "")
    return physical_match.group(1) if physical_match else None


def parse_dumpsys_battery(output: str) -> tuple[int | None, float | None]:
    """Extract ``(battery_level, temperature_c)`` from ``adb shell dumpsys battery``."""
    level_match = re.search(r"^\s*level:\s*(\d+)\s*$", output or "", flags=re.MULTILINE)
    temp_match = re.search(r"^\s*temperature:\s*(-?\d+)\s*$", output or "", flags=re.MULTILINE)
    level = int(level_match.group(1)) if level_match else None
    temp_c = round(int(temp_match.group(1)) / 10.0, 1) if temp_match else None
    return level, temp_c


_SAFE_TCP_HOST_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SAFE_IPV6_HOST_RE = re.compile(r"^\[[0-9A-Fa-f:]+\]$")


def normalize_tcpip_target(host: str, port: int = 5555) -> tuple[str, int]:
    """Normalize and validate a TCP/IP ADB ``(host, port)`` target (supports embedded ``host:port``)."""
    cleaned_host = str(host or "").strip()
    resolved_port = port
    if ":" in cleaned_host and not cleaned_host.startswith("["):
        host_part, port_part = cleaned_host.rsplit(":", 1)
        if port_part.isdigit():
            cleaned_host = host_part.strip()
            resolved_port = int(port_part)
    if (
        not cleaned_host
        or cleaned_host.startswith("-")
        or not (_SAFE_TCP_HOST_RE.match(cleaned_host) or _SAFE_IPV6_HOST_RE.match(cleaned_host))
    ):
        raise ValueError(f"非法设备地址: {host}")
    if not isinstance(resolved_port, int) or isinstance(resolved_port, bool) or not (1 <= resolved_port <= 65535):
        raise ValueError(f"非法调试端口: {resolved_port}")
    return cleaned_host, resolved_port


class AdbDriver:
    """Lightweight cross-platform ADB wrapper without backend framework dependencies."""

    def __init__(self, adb_binary: str | None = None, adb_server_socket: str | None = None) -> None:
        self.adb_binary = resolve_adb_binary(adb_binary)
        self.adb_server_socket = (adb_server_socket or "").strip() or None

    def _subprocess_env(self) -> dict[str, str]:
        env = os.environ.copy()
        if self.adb_server_socket:
            env["ADB_SERVER_SOCKET"] = self.adb_server_socket
        return env

    def _subprocess_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"env": self._subprocess_env()}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return kwargs

    def run(self, *args: str, timeout: int = 10) -> str | None:
        try:
            proc = subprocess.run(
                [self.adb_binary, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **self._subprocess_kwargs(),
            )
            if proc.returncode != 0:
                return None
            return proc.stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None

    def run_status(self, *args: str, timeout: int = 15) -> tuple[bool, str]:
        """Execute an ADB subcommand and return ``(ok, combined_output)``."""
        try:
            proc = subprocess.run(
                [self.adb_binary, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **self._subprocess_kwargs(),
            )
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            return proc.returncode == 0, combined
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
            return False, str(exc)

    def run_bytes(self, *args: str, timeout: int = 10) -> bytes | None:
        """Execute an ADB subcommand and return raw binary stdout."""
        try:
            proc = subprocess.run(
                [self.adb_binary, *args],
                capture_output=True,
                timeout=timeout,
                **self._subprocess_kwargs(),
            )
            if proc.returncode != 0 or not proc.stdout:
                return None
            return proc.stdout
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None

    def popen(self, *args: str, **kwargs: Any) -> subprocess.Popen[bytes]:
        """Start an ADB subprocess using resolved binary and platform-safe flags."""
        merged = self._subprocess_kwargs()
        merged.update(kwargs)
        return subprocess.Popen([self.adb_binary, *args], **merged)

    def _get_device_props_batch(self, serial: str) -> dict[str, Any] | None:
        script = f"; echo {_PROP_BATCH_SEPARATOR}; ".join(
            [f"getprop {prop}" for prop in _BASE_PROPS] + ["wm size", "dumpsys battery"]
        )
        output = self.run("-s", serial, "shell", script, timeout=8)
        if not output or _PROP_BATCH_SEPARATOR not in output:
            return None
        parts = output.split(_PROP_BATCH_SEPARATOR)
        if len(parts) != len(_BASE_PROPS) + 2:
            return None
        battery_level, temperature_c = parse_dumpsys_battery(parts[5])
        return {
            "model": parts[0].strip() or None,
            "brand": parts[1].strip() or None,
            "os_version": parts[2].strip() or None,
            "sdk_version": parts[3].strip() or None,
            "resolution": parse_wm_size_output(parts[4]),
            "battery_level": battery_level,
            "temperature_c": temperature_c,
        }

    def get_device_props(self, serial: str) -> dict[str, Any]:
        batch = self._get_device_props_batch(serial)
        if batch is not None:
            return batch
        model = self.run("-s", serial, "shell", "getprop", "ro.product.model")
        brand = self.run("-s", serial, "shell", "getprop", "ro.product.brand")
        os_version = self.run("-s", serial, "shell", "getprop", "ro.build.version.release")
        sdk_version = self.run("-s", serial, "shell", "getprop", "ro.build.version.sdk")
        wm_out = self.run("-s", serial, "shell", "wm", "size") or ""
        battery_out = self.run("-s", serial, "shell", "dumpsys", "battery") or ""
        battery_level, temperature_c = parse_dumpsys_battery(battery_out)
        return {
            "model": model,
            "brand": brand,
            "os_version": os_version,
            "sdk_version": sdk_version,
            "resolution": parse_wm_size_output(wm_out),
            "battery_level": battery_level,
            "temperature_c": temperature_c,
        }

    def scan_devices_checked(self) -> tuple[bool, list[DeviceInfo]]:
        """Run ``adb devices`` distinguishing command failure from zero attached devices."""
        output = self.run("devices")
        if output is None:
            return False, []
        devices: list[DeviceInfo] = []
        for serial, state in parse_adb_devices_output(output):
            ip_address: str | None = None
            port: int | None = None
            if ":" in serial:
                host_part, port_part = serial.rsplit(":", 1)
                if port_part.isdigit():
                    ip_address = host_part
                    port = int(port_part)
            props = self.get_device_props(serial) if state == "device" else {}
            devices.append(
                DeviceInfo(
                    serial=serial,
                    status=state,
                    model=props.get("model"),
                    brand=props.get("brand"),
                    os_version=props.get("os_version"),
                    sdk_version=props.get("sdk_version"),
                    resolution=props.get("resolution"),
                    ip_address=ip_address,
                    port=port,
                    battery_level=props.get("battery_level"),
                    temperature_c=props.get("temperature_c"),
                )
            )
        return True, devices

    def scan_devices(self) -> list[DeviceInfo]:
        return self.scan_devices_checked()[1]

    def connect_tcpip(self, host: str, port: int = 5555, *, timeout: int = 10) -> tuple[bool, str]:
        """Connect to a LAN/WiFi Android device over TCP/IP ADB."""
        try:
            cleaned_host, resolved_port = normalize_tcpip_target(host, port)
        except ValueError as exc:
            return False, str(exc)
        target = f"{cleaned_host}:{resolved_port}"
        ok, output = self.run_status("connect", target, timeout=timeout)
        lowered = output.lower()
        connected = (
            ok
            and ("connected to" in lowered or "already connected to" in lowered)
            and not any(err in lowered for err in ("failed", "unable", "cannot", "refused", "timed out"))
        )
        return connected, output or (f"已连接到 {target}" if connected else f"无法连接到 {target}")

    def disconnect_tcpip(self, serial: str, *, timeout: int = 10) -> tuple[bool, str]:
        """Disconnect a TCP/IP ADB device."""
        cleaned = str(serial or "").strip()
        if not cleaned or cleaned.startswith("-") or any(ch.isspace() for ch in cleaned):
            return False, f"非法设备序列号: {serial}"
        ok, output = self.run_status("disconnect", cleaned, timeout=timeout)
        return ok, output or (f"已断开 {cleaned}" if ok else f"断开 {cleaned} 失败")
