"""Load split and summary aggregation for distributed performance runs."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from app.services.performance_report import build_threshold_rows


class PerformanceShardingError(ValueError):
    pass


def split_performance_options(options: dict[str, Any], shard_count: int) -> list[dict[str, Any]]:
    if shard_count < 2:
        raise PerformanceShardingError("多节点分片至少需要 2 个节点")
    load_key = next((key for key in ("vus", "users", "concurrency") if _positive_int(options.get(key))), None)
    if load_key is None:
        raise PerformanceShardingError("多节点分片需要配置 vus、users 或 concurrency")
    total = int(options[load_key])
    base, remainder = divmod(total, shard_count)
    if base < 1:
        raise PerformanceShardingError("总负载必须不少于节点数")
    result = []
    for index in range(shard_count):
        shard = deepcopy(options)
        shard[load_key] = base + (1 if index < remainder else 0)
        shard["__shard_index"] = index
        shard["__shard_count"] = shard_count
        result.append(shard)
    return result


def aggregate_performance_summaries(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    if not summaries:
        return {"sharded": True, "shard_count": 0, "executor": "distributed"}
    result: dict[str, Any] = {
        "executor": "distributed",
        "sharded": True,
        "shard_count": len(summaries),
        "shards": summaries,
    }
    # 同一阈值需要所有上报该规则的分片通过。兼容 k6 布尔值和 {ok: ...} 两种结果。
    thresholds: dict[str, dict[str, dict[str, bool]]] = {}
    for item in summaries:
        for row in build_threshold_rows(item):
            rules = thresholds.setdefault(row["metric"], {})
            outcome = rules.setdefault(row["rule"], {"ok": True})
            outcome["ok"] = outcome["ok"] and row["ok"]
    if thresholds:
        result["thresholds"] = thresholds
    for metric in ("rps", "iterations", "data_received", "data_sent"):
        values: list[float] = []
        for item in summaries:
            value = item.get(metric)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values.append(float(value))
        if values:
            result[metric] = sum(values)
    for metric in ("p95_ms", "p99_ms"):
        values = []
        for item in summaries:
            value = item.get(metric)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values.append(float(value))
        if values:
            result[metric] = max(values)
    weighted_errors = []
    for item in summaries:
        rate = item.get("error_rate")
        count = item.get("iterations")
        if isinstance(rate, (int, float)) and isinstance(count, (int, float)):
            weighted_errors.append((rate, count))
    if weighted_errors:
        total = sum(count for _, count in weighted_errors)
        result["error_rate"] = sum(rate * count for rate, count in weighted_errors) / total if total else None
    return result


def aggregate_distributed_timeseries_samples(
    shard_samples: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate time-series metric samples across distributed K8s performance Pods.

    Groups samples by timestamp / epoch:
    - Throughput metrics (rps, tps, requests, data_received_bytes, data_sent_bytes) are summed across shards;
    - Latency percentiles (p50_ms, p90_ms, p95_ms, p99_ms, max_ms) take peak value across shards;
    - Error rate is averaged across reporting shards.
    """
    if not shard_samples:
        return []

    bucket_by_time: dict[str, list[dict[str, Any]]] = {}
    for sample in shard_samples:
        ts = str(sample.get("captured_at") or sample.get("time") or "")
        if ts:
            bucket_by_time.setdefault(ts, []).append(sample)

    aggregated: list[dict[str, Any]] = []
    for ts, samples in sorted(bucket_by_time.items()):
        entry: dict[str, Any] = {"captured_at": ts, "shard_count": len(samples)}

        # 1. Sum throughput metrics
        for key in ("rps", "tps", "requests", "data_received_bytes", "data_sent_bytes"):
            vals = [
                float(s[key])
                for s in samples
                if isinstance(s.get(key), (int, float)) and not isinstance(s.get(key), bool)
            ]
            if vals:
                entry[key] = round(sum(vals), 2)

        # 2. Peak / Max latency percentiles
        for key in ("p50_ms", "p90_ms", "p95_ms", "p99_ms", "max_ms"):
            vals = [
                float(s[key])
                for s in samples
                if isinstance(s.get(key), (int, float)) and not isinstance(s.get(key), bool)
            ]
            if vals:
                entry[key] = round(max(vals), 2)

        # 3. Mean error rate
        err_vals = [
            float(s["error_rate"])
            for s in samples
            if isinstance(s.get("error_rate"), (int, float)) and not isinstance(s.get("error_rate"), bool)
        ]
        if err_vals:
            entry["error_rate"] = round(sum(err_vals) / len(err_vals), 4)

        aggregated.append(entry)

    return aggregated


def _positive_int(value: object) -> bool:
    try:
        return int(str(value)) > 0 if value is not None else False
    except (TypeError, ValueError):
        return False


def aggregate_live_samples(parent_id: int, samples: list[Any], interval: float) -> list[dict[str, Any]]:
    """按来源、采样时间窗聚合，每个分片在一个窗口只贡献一次。"""
    interval = max(0.5, interval)
    buckets: dict[tuple[int, str], dict[int, Any]] = {}
    for sample in samples:
        captured = sample.captured_at
        if captured.tzinfo is None:
            captured = captured.replace(tzinfo=timezone.utc)
        key = (int(captured.timestamp() // interval), sample.source)
        buckets.setdefault(key, {})[sample.run_id] = sample
    results = []
    for (bucket, source), by_run in sorted(buckets.items()):
        captured_at = datetime.fromtimestamp(bucket * interval, tz=timezone.utc)
        rows = list(by_run.values())
        # 共享的 Prometheus 目标可能被所有 Pod 重复观测，资源及目标指标取峰值。
        metrics: dict[str, float] = {}
        for row in rows:
            for name, value in row.metrics.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    metrics[name] = max(metrics.get(name, value), value)
        if source != "target-service-prometheus":
            merged = aggregate_distributed_timeseries_samples(
                [{**row.metrics, "captured_at": captured_at} for row in rows]
            )[0]
            merged.pop("captured_at")
            metrics.update(merged)
        metrics["shard_count"] = len(rows)
        results.append(
            {
                "id": min(row.id for row in rows),
                "run_id": parent_id,
                "captured_at": captured_at,
                "node_id": "distributed",
                "source": source,
                "metrics": metrics,
                "errors": [f"{row.node_id}: {error}" for row in rows for error in row.errors],
            }
        )
    return results
