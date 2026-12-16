"""Standalone cross-platform Android special runners (startup, perf, fluency/Perfetto, stability/Fastbot)."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable

from atp_device_engine.adb_driver import AdbDriver
from atp_device_engine.models import ArtifactRef, RoundResult, RunSummary
from atp_device_engine.perfetto import capture_perfetto_trace, detect_perfetto_support
from atp_device_engine.sink import ExecutionSink, InMemorySink
from atp_device_engine.special_parsers import (
    parse_am_start_timing,
    parse_batterystats,
    parse_cpuinfo,
    parse_gfxinfo_framestats,
    parse_logcat_anr,
    parse_logcat_crash,
    parse_meminfo,
    parse_pid,
    parse_proc_status_memory,
)

_SAFE_COMPONENT_RE = re.compile(r"^[a-zA-Z0-9._/$]+$")


def _is_cancelled(cancel_check: Callable[[], bool] | None) -> bool:
    if cancel_check is None:
        return False
    try:
        return bool(cancel_check())
    except Exception:
        return False


def _sleep_sliced(seconds: float, cancel_check: Callable[[], bool] | None) -> bool:
    """Sleep in <=0.25s slices; returns True if cancelled early."""
    remaining = max(0.0, float(seconds))
    while remaining > 0:
        if _is_cancelled(cancel_check):
            return True
        step = min(0.25, remaining)
        time.sleep(step)
        remaining -= step
    return _is_cancelled(cancel_check)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_device_online(driver: AdbDriver, serial: str) -> tuple[bool, str]:
    if not serial:
        return False, "未指定执行设备 serial"
    state = driver.run("-s", serial, "get-state", timeout=8)
    if state and "device" in state.lower():
        return True, "device"
    return False, state or "device offline or unreachable"


def _resolve_main_activity(driver: AdbDriver, serial: str, package: str, activity: str | None = None) -> str:
    if activity and activity.strip():
        clean_act = activity.strip()
        if "/" in clean_act:
            return clean_act
        if clean_act.startswith("."):
            return f"{package}/{clean_act}"
        return f"{package}/{clean_act}"
    resolved = driver.run("-s", serial, "cmd", "package", "resolve-activity", "--brief", package, timeout=10)
    if resolved:
        for line in reversed(resolved.splitlines()):
            line = line.strip()
            if "/" in line and not line.lower().startswith("priority"):
                return line
    return package


def _launch_app(
    driver: AdbDriver,
    serial: str,
    package: str,
    activity: str | None = None,
    *,
    wait: bool = False,
) -> tuple[bool, str]:
    target = _resolve_main_activity(driver, serial, package, activity)
    if not _SAFE_COMPONENT_RE.match(target):
        return False, f"非法应用包名/组件名: {target}"
    if "/" in target:
        args = ["-s", serial, "shell", "am", "start"]
        if wait:
            args.append("-W")
        args.extend(["-n", target])
        return driver.run_status(*args, timeout=20)
    ok, out = driver.run_status(
        "-s", serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1", timeout=15
    )
    return ok, out


def _terminate_popen(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=2)
        except Exception:
            pass


def _finish_screenrecord(
    driver: AdbDriver,
    serial: str,
    proc: subprocess.Popen[bytes] | None,
    remote_path: str | None,
    *,
    local_dir: Path,
    file_name: str,
    save: bool,
) -> Path | None:
    if proc is not None and proc.poll() is None:
        driver.run_status("-s", serial, "shell", "pkill", "-INT", "screenrecord", timeout=5)
        try:
            proc.wait(timeout=5)
        except Exception:
            _terminate_popen(proc)
    pulled_path: Path | None = None
    if save and remote_path:
        dest = local_dir / file_name
        ok, _ = driver.run_status("-s", serial, "pull", remote_path, str(dest), timeout=60)
        if ok and dest.is_file() and dest.stat().st_size > 0:
            pulled_path = dest
        else:
            dest.unlink(missing_ok=True)
    if remote_path:
        driver.run_status("-s", serial, "shell", "rm", "-f", remote_path, timeout=8)
    return pulled_path


def _emit_file_artifact(
    sink: ExecutionSink,
    *,
    run_id: int,
    artifact_type: str,
    file_path: Path,
    content_type: str,
    cleanup_after_sync: bool,
) -> ArtifactRef:
    ref = ArtifactRef(
        artifact_type=artifact_type,
        local_path=str(file_path),
        file_name=file_path.name,
        content_type=content_type,
        size_bytes=file_path.stat().st_size,
        idempotency_key=f"artifact:{run_id}:{artifact_type}:{file_path.name}",
        cleanup_after_sync=cleanup_after_sync,
    )
    sink.on_artifact(run_id, ref)
    return ref


def _emit_csv_artifact(
    sink: ExecutionSink,
    *,
    run_id: int,
    work_dir: Path,
    file_name: str,
    fieldnames: list[str],
    rows: list[dict[str, Any]],
    cleanup_after_sync: bool = False,
) -> ArtifactRef | None:
    if not rows:
        return None
    csv_path = work_dir / file_name
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
    return _emit_file_artifact(
        sink,
        run_id=run_id,
        artifact_type="csv",
        file_path=csv_path,
        content_type="text/csv",
        cleanup_after_sync=cleanup_after_sync,
    )


def _sample_perf_once(
    driver: AdbDriver,
    serial: str,
    package: str,
    *,
    collect_performance: bool = True,
    collect_jank: bool = False,
) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    sample_time = _now_iso()
    if collect_performance:
        raw_cpu = driver.run("-s", serial, "shell", "dumpsys", "cpuinfo", package, timeout=10)
        cpu = parse_cpuinfo(raw_cpu or "", package)
        if cpu:
            samples.append({**cpu, "sample_time": sample_time})
        else:
            pid = parse_pid(driver.run("-s", serial, "shell", "pidof", package, timeout=5) or "")
            if pid is not None:
                samples.append(
                    {
                        "metric_type": "cpu_pct",
                        "metric_value": 0.0,
                        "source": "dumpsys cpuinfo",
                        "extra": {"package": package, "assumed_zero": True},
                        "sample_time": sample_time,
                    }
                )

        raw_mem = driver.run("-s", serial, "shell", "dumpsys", "meminfo", package, timeout=10)
        mem = parse_meminfo(raw_mem or "", package)
        if not mem:
            pid = parse_pid(driver.run("-s", serial, "shell", "pidof", package, timeout=5) or "")
            if pid is not None:
                raw_status = driver.run("-s", serial, "shell", "cat", f"/proc/{pid}/status", timeout=5)
                mem = parse_proc_status_memory(raw_status or "", package)
        if mem:
            samples.append({**mem, "sample_time": sample_time})

        raw_batt = driver.run("-s", serial, "shell", "dumpsys", "battery", timeout=10)
        batt = parse_batterystats(raw_batt or "", package)
        if batt:
            samples.append({**batt, "sample_time": sample_time})
            temp = batt.get("extra", {}).get("temperature_c")
            if isinstance(temp, (int, float)):
                samples.append(
                    {
                        "metric_type": "temperature_c",
                        "metric_value": float(temp),
                        "source": "dumpsys battery",
                        "extra": {"package": package},
                        "sample_time": sample_time,
                    }
                )

    if collect_jank:
        raw_gfx = driver.run("-s", serial, "shell", "dumpsys", "gfxinfo", package, "framestats", timeout=15)
        gfx = parse_gfxinfo_framestats(raw_gfx or "", package)
        if gfx:
            samples.append({**gfx, "sample_time": sample_time})
            jank_count = gfx.get("extra", {}).get("jank_count")
            if isinstance(jank_count, (int, float)):
                samples.append(
                    {
                        "metric_type": "jank_count",
                        "metric_value": float(jank_count),
                        "source": "dumpsys gfxinfo framestats",
                        "extra": {"package": package},
                        "sample_time": sample_time,
                    }
                )
    return samples


def _collect_logcat_incidents(driver: AdbDriver, serial: str) -> tuple[list[dict[str, Any]], str]:
    raw = driver.run("-s", serial, "logcat", "-d", "-v", "time", "-t", "10000", timeout=25) or ""
    if not raw:
        return [], ""
    return parse_logcat_crash(raw) + parse_logcat_anr(raw), raw


def _compute_p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 2)


def execute_startup_test(
    driver: AdbDriver,
    serial: str,
    *,
    run_id: int,
    package: str,
    activity: str | None = None,
    startup_mode: str = "cold",
    rounds: int = 5,
    wait_after_launch_sec: float = 1.5,
    enable_perfetto: bool = False,
    sink: ExecutionSink | None = None,
    job_id: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
    output_dir: str | Path | None = None,
) -> RunSummary:
    """Measure cold/warm/hot Android app startup latency across multiple rounds."""
    target_sink = sink or InMemorySink()
    work_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix=f"atp_startup_{abs(run_id)}_"))
    work_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    if not package or not _SAFE_COMPONENT_RE.match(package):
        summary = RunSummary(status="failed", duration_ms=0, error_message="未指定或非法的 app_package")
        target_sink.on_finish(run_id, summary)
        return summary

    online, msg = _check_device_online(driver, serial)
    if not online:
        summary = RunSummary(status="failed", duration_ms=0, error_message=f"设备不可达: {msg}")
        target_sink.on_finish(run_id, summary)
        return summary

    mode = startup_mode.lower() if startup_mode else "cold"
    if mode not in {"cold", "warm", "hot"}:
        mode = "cold"
    total_rounds = max(1, min(int(rounds or 5), 50))
    component = _resolve_main_activity(driver, serial, package, activity)
    round_records: list[dict[str, Any]] = []
    metrics: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    perfetto_trace: Path | None = None
    cancelled = False
    error_message: str | None = None

    if mode in {"warm", "hot"}:
        driver.run_status("-s", serial, "shell", "am", "force-stop", package, timeout=10)
        _launch_app(driver, serial, package, activity, wait=True)
        _sleep_sliced(1.0, cancel_check)

    for idx in range(1, total_rounds + 1):
        if _is_cancelled(cancel_check):
            cancelled = True
            break

        if mode == "cold":
            driver.run_status("-s", serial, "shell", "am", "force-stop", package, timeout=10)
            _sleep_sliced(0.5, cancel_check)
        elif mode == "warm":
            driver.run_status("-s", serial, "shell", "input", "keyevent", "3", timeout=8)
            driver.run_status("-s", serial, "shell", "am", "send-trim-memory", package, "UI_HIDDEN", timeout=8)
            _sleep_sliced(0.4, cancel_check)
        else:
            driver.run_status("-s", serial, "shell", "input", "keyevent", "3", timeout=8)
            _sleep_sliced(0.25, cancel_check)

        if _is_cancelled(cancel_check):
            cancelled = True
            break

        ok, am_out = driver.run_status("-s", serial, "shell", "am", "start", "-W", "-n", component, timeout=25)
        parsed = parse_am_start_timing(am_out)
        if not ok or parsed is None:
            error_message = f"第 {idx} 轮启动测速失败: {am_out[:200]}"
            break

        round_data = {
            "round_index": idx,
            "startup_mode": mode,
            "total_time_ms": parsed["total_time_ms"],
            "wait_time_ms": parsed["wait_time_ms"],
            "this_time_ms": parsed["this_time_ms"],
            "launch_state": parsed.get("launch_state") or mode.upper(),
            "component": component,
        }
        round_records.append(round_data)
        target_sink.on_round(
            run_id,
            RoundResult(
                round_index=idx,
                status="completed",
                duration_ms=int(parsed["total_time_ms"]),
                metrics=round_data,
                idempotency_key=f"round:{run_id}:{idx}",
            ),
        )
        metrics.append(
            {
                "metric_type": "frame_time_ms",
                "metric_value": float(parsed["total_time_ms"]),
                "sample_time": _now_iso(),
                "source": f"am start -W ({mode})",
                "extra": round_data,
            }
        )
        events.append(
            {
                "event_type": "startup_round",
                "phase": "startup",
                "action": f"{mode}_start",
                "level": "info",
                "message": f"第 {idx}/{total_rounds} 轮 {mode} 启动 TotalTime={parsed['total_time_ms']}ms",
                "result": round_data,
                "duration_ms": int(parsed["total_time_ms"]),
                "event_time": _now_iso(),
            }
        )
        if job_id is not None:
            target_sink.on_progress(
                job_id,
                {
                    "phase": "startup",
                    "progress": min(95, round(idx / total_rounds * 90)),
                    "current_step": f"启动测速第 {idx}/{total_rounds} 轮",
                    "last_round": round_data,
                },
            )

        if enable_perfetto and idx == 1 and perfetto_trace is None and not _is_cancelled(cancel_check):
            support = detect_perfetto_support(driver, serial)
            if support.available:
                perfetto_trace, _ = capture_perfetto_trace(
                    driver,
                    serial,
                    package,
                    run_id=run_id,
                    duration_seconds=5,
                    frame_timeline_supported=support.frame_timeline_supported,
                    cancel_check=cancel_check,
                    output_dir=work_dir,
                )
                if perfetto_trace is not None:
                    _emit_file_artifact(
                        target_sink,
                        run_id=run_id,
                        artifact_type="trace",
                        file_path=perfetto_trace,
                        content_type="application/octet-stream",
                        cleanup_after_sync=output_dir is None,
                    )

        if _sleep_sliced(wait_after_launch_sec, cancel_check):
            cancelled = True
            break

    total_ms = int((time.monotonic() - started) * 1000)
    totals = [float(r["total_time_ms"]) for r in round_records]
    summary_dict: dict[str, Any] = {
        "test_mode": "startup",
        "startup_mode": mode,
        "requested_rounds": total_rounds,
        "completed_rounds": len(round_records),
        "avg_startup_ms": round(sum(totals) / len(totals), 2) if totals else None,
        "min_startup_ms": min(totals) if totals else None,
        "max_startup_ms": max(totals) if totals else None,
        "p95_startup_ms": _compute_p95(totals),
        "perfetto_captured": perfetto_trace is not None,
        "rounds": round_records,
    }

    _emit_csv_artifact(
        target_sink,
        run_id=run_id,
        work_dir=work_dir,
        file_name=f"run_{abs(run_id)}_startup.csv",
        fieldnames=["round_index", "startup_mode", "total_time_ms", "wait_time_ms", "this_time_ms", "launch_state"],
        rows=round_records,
        cleanup_after_sync=output_dir is None,
    )

    final_status = "stopped" if cancelled else ("failed" if error_message or not round_records else "completed")
    if error_message:
        summary_dict["error_message"] = error_message
    summary = RunSummary(
        status=final_status,
        duration_ms=total_ms,
        error_message=error_message,
        summary=summary_dict,
        idempotency_key=f"special_finish:{run_id}:{final_status}",
        metrics=metrics,
        events=events,
        rounds=round_records,
    )
    target_sink.on_finish(run_id, summary)
    return summary


def execute_perf_test(
    driver: AdbDriver,
    serial: str,
    *,
    run_id: int,
    package: str,
    activity: str | None = None,
    duration_seconds: float = 60.0,
    interval_seconds: float = 5.0,
    collect_performance: bool = True,
    collect_jank: bool = False,
    collect_incidents: bool = True,
    capture_replay: bool = False,
    sink: ExecutionSink | None = None,
    job_id: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
    output_dir: str | Path | None = None,
) -> RunSummary:
    """Execute Android performance sampling (CPU, Memory, Battery, Temperature, optional Jank & Replay)."""
    target_sink = sink or InMemorySink()
    work_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix=f"atp_perf_{abs(run_id)}_"))
    work_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    if not package or not _SAFE_COMPONENT_RE.match(package):
        summary = RunSummary(status="failed", duration_ms=0, error_message="未指定或非法的 app_package")
        target_sink.on_finish(run_id, summary)
        return summary

    online, msg = _check_device_online(driver, serial)
    if not online:
        summary = RunSummary(status="failed", duration_ms=0, error_message=f"设备不可达: {msg}")
        target_sink.on_finish(run_id, summary)
        return summary

    _launch_app(driver, serial, package, activity, wait=True)
    if collect_incidents:
        driver.run_status("-s", serial, "logcat", "-c", timeout=8)

    recording_proc: subprocess.Popen[bytes] | None = None
    remote_video = f"/sdcard/atp_desktop_perf_{abs(run_id)}.mp4" if capture_replay else None
    if capture_replay and remote_video:
        recording_proc = driver.popen(
            "-s",
            serial,
            "shell",
            "screenrecord",
            "--time-limit",
            str(max(5, min(int(duration_seconds) + 15, 1800))),
            "--bit-rate",
            "4000000",
            remote_video,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    all_samples: list[dict[str, Any]] = []
    round_records: list[dict[str, Any]] = []
    sample_idx = 0
    cancelled = False
    device_lost = False
    duration = max(1.0, float(duration_seconds or 60.0))
    interval = max(0.5, float(interval_seconds or 5.0))

    while (time.monotonic() - started) < duration:
        if _is_cancelled(cancel_check):
            cancelled = True
            break
        ok_dev, _ = _check_device_online(driver, serial)
        if not ok_dev:
            device_lost = True
            break
        sample_idx += 1
        batch = _sample_perf_once(
            driver,
            serial,
            package,
            collect_performance=collect_performance,
            collect_jank=collect_jank,
        )
        all_samples.extend(batch)
        rnd = {
            "round_index": sample_idx,
            "sample_count": len(batch),
            "elapsed_sec": round(time.monotonic() - started, 1),
        }
        round_records.append(rnd)
        target_sink.on_round(
            run_id,
            RoundResult(
                round_index=sample_idx,
                status="completed",
                metrics=rnd,
                idempotency_key=f"round:{run_id}:{sample_idx}",
            ),
        )
        if job_id is not None:
            target_sink.on_progress(
                job_id,
                {
                    "phase": "sampling",
                    "progress": min(95, round((time.monotonic() - started) / duration * 85 + 10)),
                    "current_step": f"性能指标第 {sample_idx} 次采样",
                },
            )
        if _sleep_sliced(interval, cancel_check):
            cancelled = True
            break

    incidents: list[dict[str, Any]] = []
    raw_logcat = ""
    if collect_incidents and not device_lost:
        incidents, raw_logcat = _collect_logcat_incidents(driver, serial)

    replay_local = _finish_screenrecord(
        driver,
        serial,
        recording_proc,
        remote_video,
        local_dir=work_dir,
        file_name=f"run_{abs(run_id)}_replay.mp4",
        save=bool(capture_replay and incidents),
    )
    if replay_local is not None:
        _emit_file_artifact(
            target_sink,
            run_id=run_id,
            artifact_type="replay",
            file_path=replay_local,
            content_type="video/mp4",
            cleanup_after_sync=output_dir is None,
        )
    if incidents and raw_logcat:
        log_path = work_dir / f"run_{abs(run_id)}_incident.log"
        log_path.write_text(raw_logcat[:5_000_000], encoding="utf-8", errors="replace")
        _emit_file_artifact(
            target_sink,
            run_id=run_id,
            artifact_type="raw_log",
            file_path=log_path,
            content_type="text/plain; charset=utf-8",
            cleanup_after_sync=output_dir is None,
        )

    _emit_csv_artifact(
        target_sink,
        run_id=run_id,
        work_dir=work_dir,
        file_name=f"run_{abs(run_id)}_metrics.csv",
        fieldnames=["sample_time", "metric_type", "metric_value", "source"],
        rows=all_samples,
        cleanup_after_sync=output_dir is None,
    )

    by_type: dict[str, list[float]] = {}
    for item in all_samples:
        by_type.setdefault(str(item["metric_type"]), []).append(float(item["metric_value"]))
    avg = lambda vals: round(sum(vals) / len(vals), 2) if vals else None  # noqa: E731
    peak = lambda vals: round(max(vals), 2) if vals else None  # noqa: E731
    crash_count = sum(1 for i in incidents if i.get("incident_type") == "crash")
    anr_count = sum(1 for i in incidents if i.get("incident_type") == "anr")

    total_ms = int((time.monotonic() - started) * 1000)
    summary_dict: dict[str, Any] = {
        "avg_cpu_pct": avg(by_type.get("cpu_pct", [])),
        "peak_cpu_pct": peak(by_type.get("cpu_pct", [])),
        "avg_mem_mb": avg(by_type.get("mem_mb", [])),
        "peak_mem_mb": peak(by_type.get("mem_mb", [])),
        "avg_battery_pct": avg(by_type.get("battery_pct", [])),
        "avg_temperature_c": avg(by_type.get("temperature_c", [])),
        "peak_temperature_c": peak(by_type.get("temperature_c", [])),
        "avg_fps": avg(by_type.get("fps", [])),
        "crash_count": crash_count,
        "anr_count": anr_count,
    }
    err_msg = None
    if cancelled:
        final_status = "stopped"
    elif device_lost:
        final_status = "failed"
        err_msg = f"设备 {serial} 在采集期间失联"
    elif not all_samples and not incidents:
        final_status = "failed"
        err_msg = "未采集到有效性能指标"
    else:
        final_status = "completed"
    if err_msg:
        summary_dict["error_message"] = err_msg

    summary = RunSummary(
        status=final_status,
        duration_ms=total_ms,
        error_message=err_msg,
        summary=summary_dict,
        idempotency_key=f"special_finish:{run_id}:{final_status}",
        metrics=all_samples,
        incidents=incidents,
        rounds=round_records,
    )
    target_sink.on_finish(run_id, summary)
    return summary


def execute_fluency_test(
    driver: AdbDriver,
    serial: str,
    *,
    run_id: int,
    package: str,
    activity: str | None = None,
    stages: list[dict[str, Any]] | None = None,
    enable_perfetto: bool = True,
    perfetto_duration_seconds: int = 12,
    sink: ExecutionSink | None = None,
    job_id: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
    output_dir: str | Path | None = None,
) -> RunSummary:
    """Execute Android UI fluency stages with gfxinfo FPS/jank sampling and optional Perfetto trace."""
    target_sink = sink or InMemorySink()
    work_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix=f"atp_fluency_{abs(run_id)}_"))
    work_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    if not package or not _SAFE_COMPONENT_RE.match(package):
        summary = RunSummary(status="failed", duration_ms=0, error_message="未指定或非法的 app_package")
        target_sink.on_finish(run_id, summary)
        return summary

    online, msg = _check_device_online(driver, serial)
    if not online:
        summary = RunSummary(status="failed", duration_ms=0, error_message=f"设备不可达: {msg}")
        target_sink.on_finish(run_id, summary)
        return summary

    stage_list = stages or [{"name": "默认滑动流畅度", "action": "swipe", "duration_seconds": 3}]
    _launch_app(driver, serial, package, activity, wait=True)

    perfetto_holder: dict[str, Any] = {"trace_path": None, "error": None}
    perfetto_thread: threading.Thread | None = None
    if enable_perfetto:
        support = detect_perfetto_support(driver, serial)
        if support.available:
            dur = max(5, min(int(perfetto_duration_seconds or 12), 30))

            def _capture_bg() -> None:
                path, err = capture_perfetto_trace(
                    driver,
                    serial,
                    package,
                    run_id=run_id,
                    duration_seconds=dur,
                    frame_timeline_supported=support.frame_timeline_supported,
                    cancel_check=cancel_check,
                    output_dir=work_dir,
                )
                perfetto_holder["trace_path"] = path
                perfetto_holder["error"] = err

            perfetto_thread = threading.Thread(target=_capture_bg, daemon=True, name=f"Perfetto-{abs(run_id)}")
            perfetto_thread.start()
        else:
            perfetto_holder["error"] = support.reason

    all_samples: list[dict[str, Any]] = []
    round_records: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    cancelled = False
    error_message: str | None = None

    for idx, stage in enumerate(stage_list, start=1):
        if _is_cancelled(cancel_check):
            cancelled = True
            break
        stage_name = str(stage.get("name") or f"阶段 {idx}")
        action = str(stage.get("action") or "swipe").lower()
        coords = dict(stage.get("coords") or {})
        duration_sec = float(stage.get("duration_seconds") or 3.0)

        driver.run_status("-s", serial, "shell", "dumpsys", "gfxinfo", package, "reset", timeout=8)
        if action == "swipe":
            ok_act, out_act = driver.run_status(
                "-s",
                serial,
                "shell",
                "input",
                "swipe",
                str(coords.get("x1", 540)),
                str(coords.get("y1", 1200)),
                str(coords.get("x2", 540)),
                str(coords.get("y2", 400)),
                "300",
                timeout=10,
            )
        elif action == "tap":
            ok_act, out_act = driver.run_status(
                "-s",
                serial,
                "shell",
                "input",
                "tap",
                str(coords.get("x", 540)),
                str(coords.get("y", 1000)),
                timeout=10,
            )
        elif action == "wait":
            ok_act, out_act = True, ""
        else:
            ok_act, out_act = False, f"不支持的流畅度操作: {action}"

        if not ok_act:
            error_message = out_act or f"流畅度步骤失败: {stage_name}"
            break

        if _sleep_sliced(duration_sec, cancel_check):
            cancelled = True
            break

        raw_gfx = driver.run("-s", serial, "shell", "dumpsys", "gfxinfo", package, "framestats", timeout=10)
        sample = parse_gfxinfo_framestats(raw_gfx or "", package)
        if sample:
            sample["sample_time"] = _now_iso()
            sample.setdefault("extra", {})["stage_name"] = stage_name
            all_samples.append(sample)

        rnd = {
            "round_index": idx,
            "stage_name": stage_name,
            "fps": sample["metric_value"] if sample else None,
            "jank_count": sample["extra"].get("jank_count", 0) if sample else 0,
        }
        round_records.append(rnd)
        target_sink.on_round(
            run_id,
            RoundResult(round_index=idx, status="completed", metrics=rnd, idempotency_key=f"round:{run_id}:{idx}"),
        )
        events.append(
            {
                "event_type": "stage_end",
                "phase": "stage",
                "action": action,
                "message": stage_name,
                "result": rnd,
                "event_time": _now_iso(),
            }
        )
        if job_id is not None:
            target_sink.on_progress(
                job_id,
                {
                    "phase": "stage",
                    "progress": min(92, 20 + round(idx / max(len(stage_list), 1) * 70)),
                    "current_step": f"完成流畅度阶段：{stage_name}",
                },
            )

    if perfetto_thread is not None:
        perfetto_thread.join(timeout=35.0)
        trace_path: Path | None = perfetto_holder.get("trace_path")
        if trace_path is not None and trace_path.is_file():
            _emit_file_artifact(
                target_sink,
                run_id=run_id,
                artifact_type="trace",
                file_path=trace_path,
                content_type="application/octet-stream",
                cleanup_after_sync=output_dir is None,
            )

    fps_vals = [float(s["metric_value"]) for s in all_samples if s.get("metric_type") == "fps"]
    jank_total = sum(int(s.get("extra", {}).get("jank_count", 0)) for s in all_samples)
    total_ms = int((time.monotonic() - started) * 1000)

    summary_dict: dict[str, Any] = {
        "avg_fps": round(sum(fps_vals) / len(fps_vals), 2) if fps_vals else None,
        "peak_fps": round(max(fps_vals), 2) if fps_vals else None,
        "total_jank_count": jank_total,
        "perfetto_captured": perfetto_holder.get("trace_path") is not None,
        "perfetto_error": perfetto_holder.get("error"),
        "rounds": round_records,
    }
    if cancelled:
        final_status = "stopped"
    elif error_message:
        final_status = "failed"
        summary_dict["error_message"] = error_message
    else:
        final_status = "completed"

    summary = RunSummary(
        status=final_status,
        duration_ms=total_ms,
        error_message=error_message,
        summary=summary_dict,
        idempotency_key=f"special_finish:{run_id}:{final_status}",
        metrics=all_samples,
        events=events,
        rounds=round_records,
    )
    target_sink.on_finish(run_id, summary)
    return summary


def execute_stability_test(
    driver: AdbDriver,
    serial: str,
    *,
    run_id: int,
    package: str,
    duration_seconds: float = 60.0,
    operation_interval_ms: int = 500,
    seed: int = 12345,
    engine: str = "monkey",
    fastbot_jar_path: str = "/sdcard/fastbot-thirdpart.jar",
    capture_replay: bool = False,
    sink: ExecutionSink | None = None,
    job_id: int | None = None,
    cancel_check: Callable[[], bool] | None = None,
    output_dir: str | Path | None = None,
) -> RunSummary:
    """Execute Monkey or Fastbot stability test with logcat crash/ANR capture and optional video replay."""
    target_sink = sink or InMemorySink()
    work_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix=f"atp_stability_{abs(run_id)}_"))
    work_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()

    if not package or not _SAFE_COMPONENT_RE.match(package):
        summary = RunSummary(status="failed", duration_ms=0, error_message="未指定或非法的 app_package")
        target_sink.on_finish(run_id, summary)
        return summary

    online, msg = _check_device_online(driver, serial)
    if not online:
        summary = RunSummary(status="failed", duration_ms=0, error_message=f"设备不可达: {msg}")
        target_sink.on_finish(run_id, summary)
        return summary

    driver.run_status("-s", serial, "logcat", "-c", timeout=8)
    duration = max(1.0, float(duration_seconds or 60.0))
    interval_ms = max(50, int(operation_interval_ms or 500))
    eng = (engine or "monkey").strip().lower()

    recording_proc: subprocess.Popen[bytes] | None = None
    remote_video = f"/sdcard/atp_desktop_stab_{abs(run_id)}.mp4" if capture_replay else None
    if capture_replay and remote_video:
        recording_proc = driver.popen(
            "-s",
            serial,
            "shell",
            "screenrecord",
            "--time-limit",
            str(max(5, min(int(duration) + 15, 1800))),
            remote_video,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    if eng == "fastbot":
        dur_min = max(1, math.ceil(duration / 60.0))
        explore_args = [
            "-s",
            serial,
            "shell",
            f"CLASSPATH={fastbot_jar_path}:/sdcard/monkeyq.jar:/sdcard/framework.jar",
            "app_process",
            "/system/bin",
            "com.bytedance.fastbot.Monkey",
            "-p",
            package,
            "--running-minutes",
            str(dur_min),
            "--throttle",
            str(interval_ms),
            "-v",
        ]
    else:
        explore_args = [
            "-s",
            serial,
            "shell",
            "monkey",
            "-p",
            package,
            "-s",
            str(seed),
            "--throttle",
            str(interval_ms),
            "--pct-syskeys",
            "0",
            "--pct-nav",
            "0",
            "--pct-majornav",
            "0",
            "-v",
            "999999999",
        ]

    proc = driver.popen(*explore_args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    action_count = 0
    events: list[dict[str, Any]] = []
    reader_done = threading.Event()

    def _drain_stdout() -> None:
        nonlocal action_count
        if proc.stdout is None:
            reader_done.set()
            return
        try:
            for raw_line in iter(proc.stdout.readline, b""):
                text = raw_line.decode("utf-8", errors="replace").strip()
                if text and (":Sending" in text or "Fastbot" in text):
                    action_count += 1
                    # Match the report timeline limit, while still counting all actions in a long run.
                    if eng == "monkey" and text.startswith(":Sending") and len(events) < 5000:
                        events.append(
                            {
                                "event_type": "monkey_action",
                                "phase": "monkey",
                                "action": text[1:].split(":", 1)[0][:128],
                                "parameters": {"index": action_count, "raw": text[:300]},
                            }
                        )
        finally:
            reader_done.set()

    drain_t = threading.Thread(target=_drain_stdout, daemon=True)
    drain_t.start()

    cancelled = False
    slice_index = 0
    round_records: list[dict[str, Any]] = []
    next_checkpoint = started + 5.0
    if _is_cancelled(cancel_check):
        cancelled = True
    while not cancelled and (time.monotonic() - started) < duration and not reader_done.is_set():
        if _is_cancelled(cancel_check):
            cancelled = True
            break
        now_t = time.monotonic()
        if now_t >= next_checkpoint:
            slice_index += 1
            rnd = {"round_index": slice_index, "elapsed_sec": round(now_t - started, 1), "actions": action_count}
            round_records.append(rnd)
            target_sink.on_round(
                run_id,
                RoundResult(
                    round_index=slice_index,
                    status="completed",
                    metrics=rnd,
                    idempotency_key=f"round:{run_id}:{slice_index}",
                ),
            )
            if job_id is not None:
                target_sink.on_progress(
                    job_id,
                    {
                        "phase": eng,
                        "progress": min(95, round((now_t - started) / duration * 90 + 5)),
                        "current_step": f"{eng.capitalize()} 稳定性探索中 ({action_count} 动作)",
                    },
                )
            next_checkpoint = now_t + 5.0
        time.sleep(0.25)

    if _is_cancelled(cancel_check):
        cancelled = True

    _terminate_popen(proc)
    drain_t.join(timeout=2.0)

    incidents, raw_logcat = _collect_logcat_incidents(driver, serial)
    crash_count = sum(1 for i in incidents if i.get("incident_type") == "crash")
    anr_count = sum(1 for i in incidents if i.get("incident_type") == "anr")

    replay_local = _finish_screenrecord(
        driver,
        serial,
        recording_proc,
        remote_video,
        local_dir=work_dir,
        file_name=f"run_{abs(run_id)}_stability.mp4",
        save=bool(capture_replay and (incidents or round_records)),
    )
    if replay_local is not None:
        _emit_file_artifact(
            target_sink,
            run_id=run_id,
            artifact_type="replay",
            file_path=replay_local,
            content_type="video/mp4",
            cleanup_after_sync=output_dir is None,
        )
    if raw_logcat:
        log_path = work_dir / f"run_{abs(run_id)}_stability.log"
        log_path.write_text(raw_logcat[:5_000_000], encoding="utf-8", errors="replace")
        _emit_file_artifact(
            target_sink,
            run_id=run_id,
            artifact_type="raw_log",
            file_path=log_path,
            content_type="text/plain; charset=utf-8",
            cleanup_after_sync=output_dir is None,
        )

    total_ms = int((time.monotonic() - started) * 1000)
    final_status = "stopped" if cancelled else "completed"
    summary_dict: dict[str, Any] = {
        "engine": eng,
        "explore_duration_seconds": int(total_ms / 1000),
        "operation_interval_ms": interval_ms,
        "monkey_seed": seed,
        "crash_count": crash_count,
        "anr_count": anr_count,
        "completed_action_count": action_count,
        "rounds": round_records,
    }
    summary = RunSummary(
        status=final_status,
        duration_ms=total_ms,
        summary=summary_dict,
        idempotency_key=f"special_finish:{run_id}:{final_status}",
        incidents=incidents,
        events=events,
        rounds=round_records,
    )
    target_sink.on_finish(run_id, summary)
    return summary
