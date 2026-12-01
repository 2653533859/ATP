"""Pure-Python ADB output parsers for mobile performance, fluency, startup, and stability."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any


def parse_meminfo(raw: str, package: str) -> dict[str, Any] | None:
    """Parse ``dumpsys meminfo <package>`` output into a normalized metric sample."""
    if not raw or not package:
        return None
    pss_match = re.search(
        r"^\s*(?:Total\s+PSS|PSS)\s*:?\s*([\d,]+(?:\.\d+)?)\s*(?:KB)?\b",
        raw,
        re.IGNORECASE | re.MULTILINE,
    )
    if not pss_match:
        pss_match = re.search(
            r"^\s*TOTAL\s*:?\s*([\d,]+(?:\.\d+)?)\s*(?:KB)?\b",
            raw,
            re.IGNORECASE | re.MULTILINE,
        )
    if not pss_match:
        return None

    total_kb = float(pss_match.group(1).replace(",", ""))
    return {
        "metric_type": "mem_mb",
        "metric_value": round(total_kb / 1024, 2),
        "source": "dumpsys meminfo",
        "extra": {"package": package, "total_kb": total_kb},
    }


def parse_proc_status_memory(raw: str, package: str) -> dict[str, Any] | None:
    """Parse ``VmRSS`` from ``/proc/<pid>/status`` as a meminfo fallback."""
    if not raw or not package:
        return None
    rss_match = re.search(r"^\s*VmRSS:\s*([\d,]+(?:\.\d+)?)\s*kB\b", raw, re.IGNORECASE | re.MULTILINE)
    if not rss_match:
        return None
    rss_kb = float(rss_match.group(1).replace(",", ""))
    return {
        "metric_type": "mem_mb",
        "metric_value": round(rss_kb / 1024, 2),
        "source": "/proc/status VmRSS",
        "extra": {"package": package, "rss_kb": rss_kb, "fallback": True},
    }


def parse_cpuinfo(raw: str, package: str) -> dict[str, Any] | None:
    """Parse ``dumpsys cpuinfo`` output for ``package``."""
    if not raw or not package:
        return None
    patterns = [
        r"\+\s*(\d+\.?\d*)%\s*\d*\s*" + re.escape(package) + r".*?(\d+)%user.*?(\d+)%kernel",
        r"\+\s*(\d+\.?\d*)%\s*\d*\s*" + re.escape(package),
        re.escape(package) + r":\s*(\d+\.?\d*)%",
    ]
    cpu_pct: float | None = None
    for pattern in patterns:
        match = re.search(pattern, raw, re.IGNORECASE)
        if match:
            cpu_pct = float(match.group(1))
            break
    if cpu_pct is None:
        return None
    return {
        "metric_type": "cpu_pct",
        "metric_value": cpu_pct,
        "source": "dumpsys cpuinfo",
        "extra": {"package": package},
    }


def parse_gfxinfo_framestats(raw: str, package: str) -> dict[str, Any] | None:
    """Parse ``dumpsys gfxinfo <package> framestats`` output into FPS + jank count."""
    if not raw:
        return None
    raw_lower = raw.lower()
    if "frame" not in raw_lower and "fps" not in raw_lower:
        return None

    jank_match = re.search(r"Janky.*?:\s*(\d+)", raw, re.IGNORECASE)
    jank_count = int(jank_match.group(1)) if jank_match else 0

    total_match = re.search(r"Total frames:\s*(\d+)", raw, re.IGNORECASE)
    total_frames = int(total_match.group(1)) if total_match else 0

    fps = 0.0
    histogram_count = 0
    weighted_frame_time = 0.0
    frame_histogram_raw = re.split(r"GPU HISTOGRAM", raw, maxsplit=1, flags=re.IGNORECASE)[0]
    for match in re.finditer(r"(\d+\.?\d*)\s*ms\s*[:=]\s*(\d+)", frame_histogram_raw, re.IGNORECASE):
        frame_time_ms = float(match.group(1))
        count = int(match.group(2))
        weighted_frame_time += frame_time_ms * count
        histogram_count += count

    if histogram_count:
        avg_frame_time = weighted_frame_time / histogram_count
        if avg_frame_time > 0:
            fps = round(1000.0 / avg_frame_time, 2)

    if fps == 0 and total_frames > 0 and jank_count > 0:
        good_frames = total_frames - jank_count
        fps = round(good_frames / max(1, total_frames) * 60.0, 2)

    if fps == 0 and total_frames == 0 and jank_count == 0:
        return None

    return {
        "metric_type": "fps",
        "metric_value": fps,
        "source": "dumpsys gfxinfo framestats",
        "extra": {
            "package": package,
            "jank_count": jank_count,
            "total_frames": total_frames,
        },
    }


def parse_batterystats(raw: str, package: str) -> dict[str, Any] | None:
    """Parse ``dumpsys battery`` / ``batterystats`` level and temperature."""
    if not raw:
        return None
    level_match = re.search(
        r"^\s*(?:level|charge|battery)\s*:\s*(\d+(?:\.\d+)?)\s*%?\b",
        raw,
        re.IGNORECASE | re.MULTILINE,
    )
    if not level_match:
        return None

    battery_pct = float(level_match.group(1))
    temp_match = re.search(r"Temperature:\s*(\d+\.?\d*)", raw, re.IGNORECASE)
    temperature_c = float(temp_match.group(1)) if temp_match else None
    if temperature_c is not None and temperature_c > 100:
        temperature_c = round(temperature_c / 10, 1)

    return {
        "metric_type": "battery_pct",
        "metric_value": battery_pct,
        "source": "dumpsys battery",
        "extra": {"package": package, "temperature_c": temperature_c},
    }


def parse_logcat_crash(raw: str) -> list[dict[str, Any]]:
    """Parse logcat output for fatal Java/native crash blocks."""
    if not raw or ("FATAL" not in raw.upper() and "EXCEPTION" not in raw.upper()):
        return []
    incidents: list[dict[str, Any]] = []
    blocks = re.split(r"-+\s*(?:beginning of crash|beginning of|fatal log|motion event)", raw, flags=re.IGNORECASE)
    now_iso = datetime.now(timezone.utc).isoformat()
    for block in blocks:
        if not block.strip():
            continue
        proc_match = re.search(r"Process\s*:\s*([^\s\n]+)", block, re.IGNORECASE)
        process_name = proc_match.group(1) if proc_match else None
        exc_match = re.search(
            r"(?:java\.lang\.)?(\w+Exception|\w+Error)(?:\s*:?\s*(.+))?",
            block,
            re.IGNORECASE,
        )
        if not exc_match:
            continue
        exc_type = exc_match.group(1)
        exc_detail = (exc_match.group(2) or "").strip()
        stack_match = re.search(r"at\s+([^\n]+)", block)
        stack_line = stack_match.group(1) if stack_match else None
        title = f"{exc_type}: {exc_detail[:80]}" if exc_detail else exc_type
        incidents.append(
            {
                "incident_type": "crash",
                "title": title,
                "detail": stack_line or exc_detail,
                "process_name": process_name,
                "thread_name": None,
                "event_time": now_iso,
            }
        )
    return incidents


def parse_logcat_anr(raw: str) -> list[dict[str, Any]]:
    """Parse logcat output for ANR blocks."""
    if not raw or "ANR" not in raw.upper():
        return []
    incidents: list[dict[str, Any]] = []
    blocks = re.split(r"ANR\s+in\s+", raw, flags=re.IGNORECASE)
    now_iso = datetime.now(timezone.utc).isoformat()
    for block in blocks:
        if not block.strip():
            continue
        pkg_match = re.search(r"([a-zA-Z0-9_.]+)", block)
        process_name = pkg_match.group(1) if pkg_match else None
        reason_match = re.search(r"Reason\s*:\s*([^\n]+)", block, re.IGNORECASE)
        reason = reason_match.group(1).strip() if reason_match else "Input dispatching timed out"
        title = f"ANR in {process_name}" if process_name else "ANR"
        incidents.append(
            {
                "incident_type": "anr",
                "title": title,
                "detail": reason,
                "process_name": process_name,
                "thread_name": None,
                "event_time": now_iso,
            }
        )
    return incidents


def parse_pid(raw: str) -> int | None:
    """Parse ``pidof`` stdout into integer PID."""
    if not raw:
        return None
    token = raw.strip().split()[0]
    try:
        return int(token)
    except ValueError:
        return None


def parse_am_start_timing(raw: str) -> dict[str, Any] | None:
    """Parse ``adb shell am start -W`` output into TotalTime / WaitTime / LaunchState."""
    if not raw:
        return None
    total_match = re.search(r"^\s*TotalTime:\s*(\d+)\s*$", raw, re.MULTILINE)
    wait_match = re.search(r"^\s*WaitTime:\s*(\d+)\s*$", raw, re.MULTILINE)
    this_match = re.search(r"^\s*ThisTime:\s*(\d+)\s*$", raw, re.MULTILINE)
    state_match = re.search(r"^\s*LaunchState:\s*(\w+)\s*$", raw, re.MULTILINE)
    activity_match = re.search(r"^\s*Activity:\s*([^\s]+)\s*$", raw, re.MULTILINE)
    if not (total_match or wait_match or this_match):
        return None
    total_ms = int(total_match.group(1)) if total_match else int(wait_match.group(1))  # type: ignore[union-attr]
    wait_ms = int(wait_match.group(1)) if wait_match else total_ms
    this_ms = int(this_match.group(1)) if this_match else total_ms
    return {
        "total_time_ms": total_ms,
        "wait_time_ms": wait_ms,
        "this_time_ms": this_ms,
        "launch_state": state_match.group(1).upper() if state_match else None,
        "activity": activity_match.group(1) if activity_match else None,
    }
