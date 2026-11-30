"""Report helpers shared by performance exports and the UI contract."""

from __future__ import annotations

from typing import Any


def build_threshold_rows(summary: dict[str, Any] | None) -> list[dict[str, Any]]:
    thresholds = summary.get("thresholds") if isinstance(summary, dict) else None
    if not isinstance(thresholds, dict):
        return []

    rows: list[dict[str, Any]] = []
    for metric, rules in thresholds.items():
        if not isinstance(rules, dict):
            continue
        for rule, result in rules.items():
            rows.append(
                {
                    "metric": str(metric),
                    "rule": str(rule),
                    "ok": _threshold_result_ok(result),
                }
            )
    return rows


def build_threshold_gate(summary: dict[str, Any] | None) -> dict[str, Any]:
    rows = build_threshold_rows(summary)
    passed = sum(1 for row in rows if row["ok"])
    failed = len(rows) - passed
    return {
        "status": "not_configured" if not rows else ("passed" if failed == 0 else "failed"),
        "total": len(rows),
        "passed": passed,
        "failed": failed,
    }


def build_performance_gate(status: str, summary: dict[str, Any] | None) -> dict[str, Any]:
    """Build the stable gate contract used by the UI and CI clients."""
    threshold_gate = build_threshold_gate(summary)
    if status in {"pending", "running", "cancelling"}:
        gate_status = "pending"
        ready = False
    elif status == "cancelled":
        gate_status = "cancelled"
        ready = True
    elif status != "success":
        gate_status = "failed"
        ready = True
    else:
        gate_status = threshold_gate["status"]
        ready = True
    return {
        "status": gate_status,
        "ready": ready,
        "run_status": status,
        "total": threshold_gate["total"],
        "passed": threshold_gate["passed"],
        "failed": threshold_gate["failed"],
    }


def apply_baseline_gate(
    gate: dict[str, Any],
    *,
    run_id: int,
    baseline_run_id: int | None,
    baseline_available: bool,
    baseline_summary: dict[str, Any] | None,
    current_summary: dict[str, Any] | None,
    require_baseline: bool = False,
    fail_on_baseline_regression: bool = False,
) -> dict[str, Any]:
    """Apply optional baseline policy without changing the default gate contract."""

    result = dict(gate)
    if not result["ready"]:
        return result
    if result["run_status"] != "success":
        return result
    if require_baseline and not baseline_available:
        result["status"] = "not_configured"
        return result
    if fail_on_baseline_regression and baseline_available and baseline_run_id != run_id:
        comparison = build_baseline_comparison(
            baseline_run_id=baseline_run_id or 0,
            run_id=run_id,
            baseline_summary=baseline_summary,
            current_summary=current_summary,
        )
        if any(metric["direction"] == "regression" for metric in comparison["metrics"]):
            result["status"] = "failed"
    return result


_BASELINE_METRICS: tuple[tuple[str, str], ...] = (
    ("rps", "higher"),
    ("p95_ms", "lower"),
    ("p99_ms", "lower"),
    ("error_rate", "lower"),
)


def build_baseline_comparison(
    baseline_run_id: int,
    run_id: int,
    baseline_summary: dict[str, Any] | None,
    current_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compare the core performance indicators against a persisted baseline."""
    baseline_summary = baseline_summary if isinstance(baseline_summary, dict) else {}
    current_summary = current_summary if isinstance(current_summary, dict) else {}
    metrics: list[dict[str, Any]] = []
    for metric, preferred_direction in _BASELINE_METRICS:
        baseline = _numeric_metric(baseline_summary.get(metric))
        current = _numeric_metric(current_summary.get(metric))
        delta = current - baseline if baseline is not None and current is not None else None
        delta_percent = (delta / abs(baseline) * 100) if delta is not None and baseline else None
        if delta is None or delta == 0:
            direction = "unknown" if delta is None else "unchanged"
        elif (preferred_direction == "higher" and delta > 0) or (preferred_direction == "lower" and delta < 0):
            direction = "improvement"
        else:
            direction = "regression"
        metrics.append(
            {
                "metric": metric,
                "preferred_direction": preferred_direction,
                "baseline": baseline,
                "current": current,
                "delta": delta,
                "delta_percent": delta_percent,
                "direction": direction,
            }
        )
    has_severe_regression = False
    has_improvement = False
    for m in metrics:
        metric_name = m["metric"]
        direction = m["direction"]
        delta = m.get("delta")
        delta_percent = m.get("delta_percent")

        if direction == "regression":
            if metric_name == "error_rate" and delta is not None and delta > 0.02:
                has_severe_regression = True
            elif metric_name == "rps" and delta_percent is not None and delta_percent < -15.0:
                has_severe_regression = True
            elif metric_name in {"p95_ms", "p99_ms"} and delta_percent is not None and delta_percent > 20.0:
                has_severe_regression = True
        elif direction == "improvement":
            has_improvement = True

    all_unknown = all(m["direction"] == "unknown" for m in metrics)
    if has_severe_regression:
        verdict = "regression"
        summary_verdict = "性能较基线发生显著劣化，未通过质量门禁"
    elif has_improvement:
        verdict = "improvement"
        summary_verdict = "性能较基线有显著提升"
    elif all_unknown:
        verdict = "insufficient_data"
        summary_verdict = "核心性能指标缺失，数据不足，无法判定是否回归"
    else:
        verdict = "passed"
        summary_verdict = "性能处于基线容差范围内，判定通过"

    return {
        "baseline_run_id": baseline_run_id,
        "run_id": run_id,
        "metrics": metrics,
        "verdict": verdict,
        "summary_verdict": summary_verdict,
    }


def _threshold_result_ok(result: object) -> bool:
    if isinstance(result, bool):
        return not result
    if isinstance(result, dict):
        return result.get("ok") is True
    return False


def _numeric_metric(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
