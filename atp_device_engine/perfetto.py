"""Cross-platform Perfetto trace capture for standalone desktop special execution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from typing import Callable

from atp_device_engine.adb_driver import AdbDriver

PERFETTO_MIN_SDK_INT = 29
FRAME_TIMELINE_MIN_SDK_INT = 31
PERFETTO_REMOTE_CONFIG_DIR = "/data/misc/perfetto-configs"
PERFETTO_REMOTE_TRACE_DIR = "/data/misc/perfetto-traces"
_PACKAGE_NAME_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")
_SAFE_PBTX_APP_RE = re.compile(r"^[a-zA-Z0-9._-]+$")


@dataclass(slots=True)
class PerfettoSupportInfo:
    available: bool
    frame_timeline_supported: bool
    sdk_int: int
    reason: str = ""


def detect_perfetto_support(driver: AdbDriver, serial: str) -> PerfettoSupportInfo:
    """Detect whether the connected Android device supports Perfetto and FrameTimeline."""
    ok_sdk, sdk_out = driver.run_status("-s", serial, "shell", "getprop", "ro.build.version.sdk", timeout=10)
    sdk_int = int(sdk_out.strip()) if ok_sdk and sdk_out.strip().isdigit() else 0
    if sdk_int < PERFETTO_MIN_SDK_INT:
        return PerfettoSupportInfo(
            available=False,
            frame_timeline_supported=False,
            sdk_int=sdk_int,
            reason=f"Android API {sdk_int or '?'} 低于 Perfetto 最低要求 ({PERFETTO_MIN_SDK_INT})",
        )
    ok_bin, bin_out = driver.run_status("-s", serial, "shell", "which", "perfetto", timeout=10)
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
    """Build a bounded Perfetto ASCII ``.pbtx`` trace configuration."""
    safe_duration = max(3000, min(int(duration_ms), 60000))
    clean_pkg = str(package_name or "").strip()
    if clean_pkg and not _SAFE_PBTX_APP_RE.match(clean_pkg):
        raise ValueError(f"非法 Android 包名，拒绝生成 Perfetto 配置: {clean_pkg!r}")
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


def _run_cancellable_adb(
    driver: AdbDriver,
    *args: str,
    timeout: int = 15,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[bool, str]:
    proc: subprocess.Popen[bytes] | None = None
    try:
        proc = driver.popen(*args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.monotonic() + max(1.0, float(timeout))
        while True:
            if cancel_check is not None and cancel_check():
                proc.terminate()
                try:
                    out_b, err_b = proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    out_b, err_b = proc.communicate(timeout=2)
                text = (out_b + err_b).decode("utf-8", errors="replace").strip()
                return False, text or "Perfetto 抓包已取消"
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
                text = ((out_b or b"") + (err_b or b"")).decode("utf-8", errors="replace").strip()
                return proc.returncode == 0, text
            except subprocess.TimeoutExpired:
                continue
    except (FileNotFoundError, OSError, Exception) as exc:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        return False, str(exc)


def capture_perfetto_trace(
    driver: AdbDriver,
    serial: str,
    package_name: str,
    *,
    run_id: int,
    duration_seconds: int = 12,
    frame_timeline_supported: bool = True,
    cancel_check: Callable[[], bool] | None = None,
    output_dir: str | Path | None = None,
) -> tuple[Path | None, str | None]:
    """Capture a bounded Perfetto trace on ``serial`` and pull it locally."""
    clean_pkg = str(package_name or "").strip()
    if clean_pkg and not _PACKAGE_NAME_RE.match(clean_pkg):
        return None, f"app_package 格式非法，已跳过 Perfetto 抓包: {clean_pkg}"

    tag = abs(int(run_id))
    remote_cfg = f"{PERFETTO_REMOTE_CONFIG_DIR}/atp_{tag}.pbtx"
    remote_trace = f"{PERFETTO_REMOTE_TRACE_DIR}/atp_{tag}.perfetto-trace"
    cfg_text = build_perfetto_trace_config(
        clean_pkg,
        frame_timeline_supported=frame_timeline_supported,
        duration_ms=duration_seconds * 1000,
    )

    local_cfg: Path | None = None
    local_trace: Path | None = None
    transferred = False
    target_dir = Path(output_dir) if output_dir else Path(tempfile.gettempdir())
    target_dir.mkdir(parents=True, exist_ok=True)
    cancel_evt = threading.Event()

    def _is_cancelled() -> bool:
        return cancel_evt.is_set() or bool(cancel_check and cancel_check())

    try:
        with tempfile.NamedTemporaryFile(
            prefix=f"atp_perfetto_cfg_{tag}_", suffix=".pbtx", dir=target_dir, delete=False
        ) as cfg_tf:
            local_cfg = Path(cfg_tf.name)
        local_cfg.write_text(cfg_text, encoding="utf-8")

        ok_push, out_push = _run_cancellable_adb(
            driver, "-s", serial, "push", str(local_cfg), remote_cfg, timeout=15, cancel_check=_is_cancelled
        )
        if _is_cancelled():
            return None, "Perfetto 抓包已取消"
        if not ok_push:
            return None, f"推送 Perfetto 配置失败: {out_push}"

        ok_rec, out_rec = _run_cancellable_adb(
            driver,
            "-s",
            serial,
            "shell",
            "perfetto",
            "--txt",
            "-c",
            remote_cfg,
            "-o",
            remote_trace,
            timeout=max(20, duration_seconds + 20),
            cancel_check=_is_cancelled,
        )
        if _is_cancelled():
            return None, "Perfetto 抓包已取消"
        if not ok_rec:
            return None, f"Perfetto 抓包失败: {out_rec}"

        with tempfile.NamedTemporaryFile(
            prefix=f"atp_perfetto_{tag}_", suffix=".perfetto-trace", dir=target_dir, delete=False
        ) as trace_tf:
            local_trace = Path(trace_tf.name)
        ok_pull, out_pull = _run_cancellable_adb(
            driver, "-s", serial, "pull", remote_trace, str(local_trace), timeout=30, cancel_check=_is_cancelled
        )
        if _is_cancelled():
            return None, "Perfetto 抓包已取消"
        if not ok_pull or not local_trace.exists() or local_trace.stat().st_size == 0:
            return None, f"拉取 Perfetto trace 失败: {out_pull}"
        transferred = True
        return local_trace, None
    finally:
        if not transferred and local_trace is not None:
            local_trace.unlink(missing_ok=True)
        if local_cfg is not None:
            local_cfg.unlink(missing_ok=True)
        if _is_cancelled():
            driver.run_status("-s", serial, "shell", "pkill", "-f", f"atp_{tag}", timeout=5)
        driver.run_status("-s", serial, "shell", "rm", "-f", remote_cfg, remote_trace, timeout=10)
