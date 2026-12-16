"""Cross-platform configuration management for ATP-Desktop local gateway."""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


def default_data_dir() -> Path:
    """Return per-user OS-appropriate directory for ATP-Desktop state."""
    override = (os.environ.get("ATP_DESKTOP_DATA_DIR") or "").strip()
    if override:
        return Path(override)
    plat = sys.platform.lower()
    if plat.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "ATP-Desktop"
    if plat == "darwin":
        return Path.home() / "Library" / "Application Support" / "ATP-Desktop"
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "atp-desktop"


def _frozen_resources_dir() -> Path | None:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent.parent
    return None


def default_frontend_dist_dir() -> Path:
    """Resolve ``frontend/dist`` path across dev checkout and packaged bundles."""
    override = (os.environ.get("ATP_DESKTOP_FRONTEND_DIST") or "").strip()
    if override:
        return Path(override)
    repo_root = Path(__file__).resolve().parent.parent.parent
    frozen_res = _frozen_resources_dir()
    candidates = [
        *([] if frozen_res is None else [frozen_res / "frontend-dist"]),
        repo_root / "desktop" / "resources" / "frontend-dist",
        repo_root / "frontend" / "dist",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[-1]


def validate_server_url(raw_url: str) -> str:
    """Validate and normalize remote ATP Linux server URL."""
    cleaned = (raw_url or "").strip().rstrip("/")
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("服务端地址必须是合法的 http:// 或 https:// URL")
    if parsed.username or parsed.password:
        raise ValueError("服务端地址中不允许包含内嵌账号密码")
    return cleaned


@dataclass
class GatewayConfig:
    """Runtime settings for the local ``127.0.0.1`` ATP-Desktop gateway."""

    client_id: str
    machine_name: str
    platform: str
    server_url: str = ""
    local_token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    listen_host: str = "127.0.0.1"
    listen_port: int = 0
    adb_path: str | None = None
    scrcpy_server_path: str | None = None
    playwright_browsers_path: str | None = None
    heartbeat_interval_sec: float = 15.0
    config_path: Path = field(default_factory=lambda: default_data_dir() / "config.json")
    outbox_db_path: Path = field(default_factory=lambda: default_data_dir() / "outbox.db")
    frontend_dist_dir: Path = field(default_factory=default_frontend_dist_dir)


def load_or_create_config(
    *,
    persist: bool = True,
    data_dir: Path | None = None,
    server_url: str | None = None,
    local_token: str | None = None,
    adb_path: str | None = None,
    scrcpy_server_path: str | None = None,
    frontend_dist_dir: Path | None = None,
) -> GatewayConfig:
    """Load persisted client config (keeping stable ``client_id``) and apply overrides."""
    resolved_dir = data_dir or default_data_dir()
    resolved_dir.mkdir(parents=True, exist_ok=True)
    config_path = resolved_dir / "config.json"

    raw: dict[str, object] = {}
    if config_path.is_file():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, json.JSONDecodeError):
            raw = {}

    client_id = str(raw.get("client_id") or "").strip()
    if not client_id:
        client_id = f"desktop-{uuid.uuid4().hex[:12]}"

    persisted_url = str(raw.get("server_url") or "").strip()
    env_url = (os.environ.get("ATP_DESKTOP_SERVER_URL") or "").strip()
    chosen_url = server_url if server_url is not None else (env_url or persisted_url)
    normalized_url = validate_server_url(chosen_url) if chosen_url else ""

    token = (local_token or os.environ.get("ATP_DESKTOP_LOCAL_TOKEN") or "").strip() or secrets.token_urlsafe(24)

    frozen_res = _frozen_resources_dir()
    env_adb = (os.environ.get("ATP_DESKTOP_ADB_PATH") or "").strip()
    if not env_adb and frozen_res is not None:
        exe_name = "adb.exe" if sys.platform.startswith("win") else "adb"
        bundled_adb = frozen_res / "bin" / exe_name
        if bundled_adb.is_file():
            env_adb = str(bundled_adb)

    env_jar = (os.environ.get("ATP_SCRCPY_SERVER_PATH") or "").strip()
    if not env_jar and frozen_res is not None:
        bundled_jar = frozen_res / "scrcpy-server.jar"
        if bundled_jar.is_file():
            env_jar = str(bundled_jar)

    env_browsers = (
        os.environ.get("ATP_DESKTOP_PLAYWRIGHT_BROWSERS_PATH") or os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or ""
    ).strip()
    if not env_browsers and frozen_res is not None:
        bundled_browsers = frozen_res / "playwright-browsers"
        if bundled_browsers.is_dir():
            env_browsers = str(bundled_browsers)

    cfg = GatewayConfig(
        client_id=client_id,
        machine_name=str(raw.get("machine_name") or socket.gethostname()),
        platform=sys.platform,
        server_url=normalized_url,
        local_token=token,
        adb_path=adb_path or env_adb or (str(raw.get("adb_path")) if raw.get("adb_path") else None),
        scrcpy_server_path=scrcpy_server_path
        or env_jar
        or (str(raw.get("scrcpy_server_path")) if raw.get("scrcpy_server_path") else None),
        playwright_browsers_path=env_browsers
        or (str(raw.get("playwright_browsers_path")) if raw.get("playwright_browsers_path") else None),
        config_path=config_path,
        outbox_db_path=resolved_dir / "outbox.db",
        frontend_dist_dir=frontend_dist_dir or default_frontend_dist_dir(),
    )
    if persist:
        save_config(cfg)
    return cfg


def save_config(cfg: GatewayConfig) -> None:
    """Persist non-secret client identity and server URL to disk."""
    cfg.config_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "client_id": cfg.client_id,
        "machine_name": cfg.machine_name,
        "server_url": cfg.server_url,
        "adb_path": cfg.adb_path,
        "scrcpy_server_path": cfg.scrcpy_server_path,
        "playwright_browsers_path": cfg.playwright_browsers_path,
    }
    cfg.config_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
