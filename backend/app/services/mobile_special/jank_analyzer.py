"""Structured Perfetto FrameTimeline / thread / slice jank analyzer."""

from __future__ import annotations

import os
from typing import Any

DEFAULT_ANALYSIS_WINDOW_SEC = 30
TRACE_PROCESSOR_LOAD_TIMEOUT_SEC = 60


def _sql_quote(value: str) -> str:
    return "'" + str(value or "").replace("'", "''") + "'"


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return default if value is None else float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return default if value is None else int(value)
    except (TypeError, ValueError):
        return default


def _query_rows(tp: Any, sql: str) -> list[dict[str, Any]]:
    return [dict(getattr(row, "__dict__", {})) for row in tp.query(sql)]


def _query_first(tp: Any, sql: str) -> dict[str, Any]:
    rows = _query_rows(tp, sql)
    return rows[0] if rows else {}


def _table_exists(tp: Any, table_name: str) -> bool:
    row = _query_first(
        tp,
        f"SELECT COUNT(*) AS c FROM sqlite_master WHERE type IN ('table', 'view') AND name={_sql_quote(table_name)}",
    )
    return bool(row.get("c"))


def _escape_like(value: str) -> str:
    return str(value or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _process_filter(package_name: str) -> str:
    clean_pkg = str(package_name or "").strip()
    if not clean_pkg:
        return "1=1"
    pkg = _sql_quote(clean_pkg)
    pkg_like = _sql_quote(f"{_escape_like(clean_pkg)}:%")
    return f"(process.name = {pkg} OR process.cmdline = {pkg} OR process.name LIKE {pkg_like} ESCAPE '\\')"


def _build_suspected_causes(
    frame_stats: dict[str, Any],
    top_busy_threads: list[dict[str, Any]],
    hot_slices: list[dict[str, Any]],
) -> list[dict[str, str]]:
    causes: list[dict[str, str]] = []
    if _safe_float(frame_stats.get("jank_rate")) >= 5.0:
        causes.append(
            {
                "tag": "high_jank_rate",
                "title": "掉帧率偏高",
                "evidence": (
                    f"jank_rate={_safe_float(frame_stats.get('jank_rate')):.2f}%, "
                    f"jank_frames={_safe_int(frame_stats.get('jank_frames'))}/{_safe_int(frame_stats.get('total_frames'))}"
                ),
            }
        )
    if hot_slices:
        top_slice = hot_slices[0]
        causes.append(
            {
                "tag": "hot_slice",
                "title": f"主/渲染切片耗时集中: {top_slice.get('slice_name') or 'unknown'}",
                "evidence": (
                    f"thread={top_slice.get('thread_name') or '-'}, "
                    f"total_ms={_safe_float(top_slice.get('total_ms')):.2f}ms, "
                    f"max_ms={_safe_float(top_slice.get('max_ms')):.2f}ms"
                ),
            }
        )
    if top_busy_threads:
        busy = top_busy_threads[0]
        causes.append(
            {
                "tag": "busy_thread",
                "title": f"高占用线程: {busy.get('thread_name') or 'unknown'}",
                "evidence": f"running_ms={_safe_float(busy.get('running_ms')):.2f}ms",
            }
        )
    return causes


def analyze_loaded_trace(
    tp: Any,
    package_name: str,
    *,
    capture_mode: str = "diagnostic",
) -> dict[str, Any]:
    """Query structured FrameTimeline + busy threads + hot slices from an opened TraceProcessor."""
    proc_filter = _process_filter(package_name)
    has_ft = _table_exists(tp, "actual_frame_timeline_slice")
    has_sched = _table_exists(tp, "sched")
    has_slice = _table_exists(tp, "slice") and _table_exists(tp, "thread_track")

    frame_stats: dict[str, Any] = {}
    if has_ft:
        row = _query_first(
            tp,
            f"""
            SELECT
                COUNT(*) AS total_frames,
                SUM(CASE WHEN jank_type != 'None' AND jank_type != '' THEN 1 ELSE 0 END) AS jank_frames,
                ROUND(MAX(dur) / 1e6, 2) AS max_frame_ms,
                ROUND(AVG(dur) / 1e6, 2) AS avg_frame_ms,
                ROUND((MAX(ts + dur) - MIN(ts)) / 1e9, 3) AS span_sec
            FROM actual_frame_timeline_slice
            JOIN process USING(upid)
            WHERE {proc_filter}
            """,
        )
        total_frames = _safe_int(row.get("total_frames"))
        jank_frames = _safe_int(row.get("jank_frames"))
        span_sec = _safe_float(row.get("span_sec"))
        frame_stats = {
            "total_frames": total_frames,
            "jank_frames": jank_frames,
            "jank_rate": round(jank_frames / total_frames * 100, 2) if total_frames > 0 else 0.0,
            "effective_fps": round(total_frames / span_sec, 2) if span_sec > 0 else 0.0,
            "avg_frame_ms": _safe_float(row.get("avg_frame_ms")),
            "max_frame_ms": _safe_float(row.get("max_frame_ms")),
        }

    top_busy_threads: list[dict[str, Any]] = []
    if has_sched:
        top_busy_threads = _query_rows(
            tp,
            f"""
            SELECT
                thread.name AS thread_name,
                ROUND(SUM(sched.dur) / 1e6, 2) AS running_ms,
                ROUND(MAX(sched.dur) / 1e6, 2) AS max_slice_ms,
                COUNT(*) AS sched_slices
            FROM sched
            JOIN thread USING(utid)
            JOIN process USING(upid)
            WHERE {proc_filter} AND sched.dur > 0
            GROUP BY thread.name
            ORDER BY SUM(sched.dur) DESC
            LIMIT 8
            """,
        )

    hot_slices: list[dict[str, Any]] = []
    if has_slice:
        hot_slices = _query_rows(
            tp,
            f"""
            SELECT
                thread.name AS thread_name,
                slice.name AS slice_name,
                ROUND(SUM(slice.dur) / 1e6, 2) AS total_ms,
                ROUND(MAX(slice.dur) / 1e6, 2) AS max_ms,
                COUNT(*) AS count
            FROM slice
            JOIN thread_track ON slice.track_id = thread_track.id
            JOIN thread USING(utid)
            JOIN process USING(upid)
            WHERE {proc_filter} AND slice.dur > 0
            GROUP BY thread.name, slice.name
            ORDER BY SUM(slice.dur) DESC
            LIMIT 10
            """,
        )

    suspected_causes = _build_suspected_causes(frame_stats, top_busy_threads, hot_slices)
    analysis_level = "full" if has_ft and has_sched and has_slice else ("frame_timeline_only" if has_ft else "partial")

    return {
        "status": "ANALYZED",
        "analysis": {
            "engine": "perfetto-python",
            "analysis_level": analysis_level,
            "capture_mode": capture_mode,
            "frame_timeline_available": has_ft,
            "frame_stats": frame_stats,
            "top_busy_threads": top_busy_threads,
            "hot_slices": hot_slices,
            "suspected_causes": suspected_causes,
        },
        "error": "",
    }


def analyze_perfetto_trace(
    trace_path: str,
    package_name: str,
    *,
    capture_mode: str = "diagnostic",
) -> dict[str, Any]:
    """Load a local ``.perfetto-trace`` file if ``perfetto.trace_processor`` is available."""
    if not trace_path or not os.path.exists(trace_path):
        return {
            "status": "TRACE_MISSING",
            "analysis": None,
            "error": f"trace file not found: {trace_path}",
        }
    try:
        from perfetto.trace_processor import TraceProcessor, TraceProcessorConfig  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:
        return {
            "status": "TOOL_MISSING",
            "analysis": None,
            "error": f"未安装 perfetto TraceProcessor 依赖: {exc}",
        }

    bin_path = os.getenv("ATP_TRACE_PROCESSOR_BIN", "").strip() or None
    tp = None
    try:
        tp = TraceProcessor(
            trace=trace_path,
            config=TraceProcessorConfig(bin_path=bin_path, load_timeout=TRACE_PROCESSOR_LOAD_TIMEOUT_SEC),
        )
        return analyze_loaded_trace(tp, package_name, capture_mode=capture_mode)
    except Exception as exc:
        return {"status": "FAILED", "analysis": None, "error": str(exc)}
    finally:
        if tp is not None:
            try:
                tp.close()
            except Exception:
                pass


def build_gfxinfo_fallback_analysis(
    summary_json: dict[str, Any],
    samples: list[dict[str, Any]],
) -> dict[str, Any]:
    """Synthesize structured jank facts from gfxinfo FPS/jank samples when Perfetto binary/TP is absent."""
    fps_vals = [
        float(s["metric_value"]) for s in samples if s.get("metric_type") == "fps" and s.get("metric_value") is not None
    ]
    jank_total = _safe_int(summary_json.get("total_jank_count"))
    avg_fps = _safe_float(summary_json.get("avg_fps")) or (round(sum(fps_vals) / len(fps_vals), 2) if fps_vals else 0.0)
    low_fps = round(min(fps_vals), 2) if fps_vals else avg_fps
    raw_max_frame_ms = _safe_float(summary_json.get("max_frame_ms"))
    if raw_max_frame_ms <= 0 and low_fps > 0:
        raw_max_frame_ms = round(1000.0 / low_fps, 2)
    total_frames = max(1, len(fps_vals) * 60)
    jank_rate = round(min(100.0, jank_total / total_frames * 100), 2) if fps_vals else 0.0
    frame_stats = {
        "total_frames": len(fps_vals) * 60 if fps_vals else 0,
        "jank_frames": jank_total,
        "jank_rate": jank_rate,
        "effective_fps": avg_fps,
        "min_fps": low_fps,
        "max_frame_ms": raw_max_frame_ms,
    }
    return {
        "status": "GFXINFO_FALLBACK",
        "analysis": {
            "engine": "gfxinfo-fallback",
            "analysis_level": "partial",
            "capture_mode": "diagnostic",
            "frame_timeline_available": False,
            "frame_stats": frame_stats,
            "top_busy_threads": [],
            "hot_slices": [],
            "suspected_causes": _build_suspected_causes(frame_stats, [], []),
        },
        "error": "",
    }
