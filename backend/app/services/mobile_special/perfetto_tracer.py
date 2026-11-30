"""Perfetto trace capture helpers for Android fluency diagnostics."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import inspect
import logging
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time

from app.services.adb_service import adb_subprocess_kwargs

logger = logging.getLogger(__name__)

PERFETTO_MIN_SDK_INT = 29
FRAME_TIMELINE_MIN_SDK_INT = 31
PERFETTO_REMOTE_CONFIG_DIR = "/data/misc/perfetto-configs"
PERFETTO_REMOTE_TRACE_DIR = "/data/misc/perfetto-traces"
_PACKAGE_NAME_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")
_SAFE_PBTX_APP_RE = re.compile(r"^[a-zA-Z0-9._-]+$")


@dataclass
class PerfettoSupportInfo:
    available: bool
    frame_timeline_supported: bool
    sdk_int: int
    reason: str = ""


def _decode_pipe(raw: bytes | str | None) -> str:
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return raw or ""


def _run_adb(
    serial: str,
    *args: str,
    timeout: int = 15,
    cancel_event: threading.Event | None = None,
) -> tuple[bool, str]:
    proc: subprocess.Popen[bytes] | None = None
    try:
        proc = subprocess.Popen(
            ["adb", "-s", serial, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **adb_subprocess_kwargs(),
        )
        deadline = time.monotonic() + max(1.0, float(timeout))
        while True:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    out_b, err_b = proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    out_b, err_b = proc.communicate(timeout=2)
                msg = (_decode_pipe(out_b) + _decode_pipe(err_b)).strip() or "操作已取消"
                return False, msg
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.terminate()
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate(timeout=2)
                return False, f"adb command timed out after {timeout}s"
            try:
                out_b, err_b = proc.communicate(timeout=min(0.25, remaining))
                return proc.returncode == 0, (_decode_pipe(out_b) + _decode_pipe(err_b)).strip()
            except subprocess.TimeoutExpired:
                continue
    except (FileNotFoundError, OSError, Exception) as exc:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        return False, str(exc)


def detect_perfetto_support(serial: str) -> PerfettoSupportInfo:
    """Detect whether the target Android device supports Perfetto and FrameTimeline."""
    ok_sdk, sdk_out = _run_adb(serial, "shell", "getprop", "ro.build.version.sdk", timeout=10)
    sdk_int = int(sdk_out.strip()) if ok_sdk and sdk_out.strip().isdigit() else 0
    if sdk_int < PERFETTO_MIN_SDK_INT:
        return PerfettoSupportInfo(
            available=False,
            frame_timeline_supported=False,
            sdk_int=sdk_int,
            reason=f"Android API {sdk_int or '?'} 低于 Perfetto 最低要求 ({PERFETTO_MIN_SDK_INT})",
        )
    ok_bin, bin_out = _run_adb(serial, "shell", "which", "perfetto", timeout=10)
    if not ok_bin or not bin_out.strip():
        return PerfettoSupportInfo(
            available=False,
            frame_timeline_supported=False,
            sdk_int=sdk_int,
            reason="设备未提供 perfetto 可执行程序",
        )
    return PerfettoSupportInfo(
        available=True,
        frame_timeline_supported=sdk_int >= FRAME_TIMELINE_MIN_SDK_INT,
        sdk_int=sdk_int,
    )


def build_perfetto_trace_config(
    package_name: str,
    *,
    frame_timeline_supported: bool,
    duration_ms: int = 15000,
) -> str:
    """Generate a bounded Perfetto ASCII pbtx configuration string."""
    safe_duration = max(3000, min(int(duration_ms), 60000))
    clean_pkg = str(package_name or "").strip()
    if clean_pkg and not _SAFE_PBTX_APP_RE.match(clean_pkg):
        raise ValueError(f"非法 Android 包名，拒绝写入 Perfetto 配置: {clean_pkg!r}")
    atrace_app_line = f'\n      atrace_apps: "{clean_pkg}"' if clean_pkg else ""
    sources = [
        """
data_sources {
  config {
    name: "linux.process_stats"
    target_buffer: 1
    process_stats_config {
      scan_all_processes_on_start: true
    }
  }
}
""".strip(),
        f"""
data_sources {{
  config {{
    name: "linux.ftrace"
    target_buffer: 0
    ftrace_config {{
      ftrace_events: "sched/sched_switch"
      ftrace_events: "power/suspend_resume"
      atrace_categories: "gfx"
      atrace_categories: "view"
      atrace_categories: "am"
      atrace_categories: "wm"{atrace_app_line}
    }}
  }}
}}
""".strip(),
    ]
    if frame_timeline_supported:
        sources.insert(
            0,
            """
data_sources {
  config {
    name: "android.surfaceflinger.frametimeline"
    target_buffer: 0
  }
}
""".strip(),
        )
    return (
        "\n".join(
            [
                f"duration_ms: {safe_duration}",
                "write_into_file: true",
                "file_write_period_ms: 2500",
                "buffers { size_kb: 16384 fill_policy: RING_BUFFER }",
                "buffers { size_kb: 2048 fill_policy: RING_BUFFER }",
                *sources,
            ]
        )
        + "\n"
    )


def capture_perfetto_trace_sync(
    serial: str,
    package_name: str,
    *,
    run_id: int,
    duration_seconds: int = 12,
    frame_timeline_supported: bool = True,
    cancel_event: threading.Event | None = None,
) -> tuple[Path | None, str | None]:
    """Run a bounded Perfetto trace on device and pull the resulting file to a local temp path."""
    clean_pkg = str(package_name or "").strip()
    if clean_pkg and not _PACKAGE_NAME_RE.match(clean_pkg):
        return None, f"app_package 格式非法，已跳过 Perfetto 抓包: {clean_pkg}"
    remote_cfg = f"{PERFETTO_REMOTE_CONFIG_DIR}/atp_{run_id}.pbtx"
    remote_trace = f"{PERFETTO_REMOTE_TRACE_DIR}/atp_{run_id}.perfetto-trace"
    cfg_text = build_perfetto_trace_config(
        clean_pkg,
        frame_timeline_supported=frame_timeline_supported,
        duration_ms=duration_seconds * 1000,
    )
    local_cfg: Path | None = None
    local_trace: Path | None = None
    supports_cancel = "cancel_event" in inspect.signature(_run_adb).parameters
    transferred_trace = False

    def _invoke_adb(*args: str, timeout: int = 15) -> tuple[bool, str]:
        if supports_cancel:
            return _run_adb(serial, *args, timeout=timeout, cancel_event=cancel_event)
        return _run_adb(serial, *args, timeout=timeout)

    try:
        with tempfile.NamedTemporaryFile(prefix=f"atp_perfetto_cfg_{run_id}_", suffix=".pbtx", delete=False) as cfg_tf:
            local_cfg = Path(cfg_tf.name)
        local_cfg.write_text(cfg_text, encoding="utf-8")
        ok_push, out_push = _invoke_adb("push", str(local_cfg), remote_cfg, timeout=15)
        if cancel_event is not None and cancel_event.is_set():
            return None, "Perfetto 抓包已取消"
        if not ok_push:
            return None, f"推送 Perfetto 配置失败: {out_push}"

        ok_rec, out_rec = _invoke_adb(
            "shell",
            "perfetto",
            "--txt",
            "-c",
            remote_cfg,
            "-o",
            remote_trace,
            timeout=max(20, duration_seconds + 20),
        )
        if cancel_event is not None and cancel_event.is_set():
            return None, "Perfetto 抓包已取消"
        if not ok_rec:
            return None, f"Perfetto 抓包失败: {out_rec}"

        with tempfile.NamedTemporaryFile(
            prefix=f"atp_perfetto_{run_id}_", suffix=".perfetto-trace", delete=False
        ) as trace_tf:
            local_trace = Path(trace_tf.name)
        ok_pull, out_pull = _invoke_adb("pull", remote_trace, str(local_trace), timeout=30)
        if cancel_event is not None and cancel_event.is_set():
            return None, "Perfetto 抓包已取消"
        if not ok_pull or not local_trace.exists() or local_trace.stat().st_size == 0:
            return None, f"拉取 Perfetto trace 失败: {out_pull}"
        transferred_trace = True
        return local_trace, None
    except Exception:
        if local_trace is not None:
            local_trace.unlink(missing_ok=True)
        raise
    finally:
        if not transferred_trace and local_trace is not None:
            local_trace.unlink(missing_ok=True)
        if local_cfg is not None:
            local_cfg.unlink(missing_ok=True)
        if cancel_event is not None and cancel_event.is_set():
            _run_adb(serial, "shell", "pkill", "-f", f"atp_{run_id}", timeout=5)
        _run_adb(serial, "shell", "rm", "-f", remote_cfg, remote_trace, timeout=10)


async def capture_perfetto_trace(
    serial: str,
    package_name: str,
    *,
    run_id: int,
    duration_seconds: int = 12,
    frame_timeline_supported: bool = True,
) -> tuple[Path | None, str | None]:
    cancel_event = threading.Event()
    try:
        return await asyncio.to_thread(
            capture_perfetto_trace_sync,
            serial,
            package_name,
            run_id=run_id,
            duration_seconds=duration_seconds,
            frame_timeline_supported=frame_timeline_supported,
            cancel_event=cancel_event,
        )
    except asyncio.CancelledError:
        cancel_event.set()
        raise
