"""In-memory sliding-window device transport metrics for ADB/Scrcpy diagnostics."""

from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any


_DURATION_SAMPLES = 120


class DeviceTransportMetrics:
    """Thread-safe per-device, per-operation latency/throughput recorder."""

    def __init__(self, maxlen: int = _DURATION_SAMPLES) -> None:
        self._maxlen = max(10, int(maxlen))
        self._lock = threading.Lock()
        self._devices: dict[str, dict[str, dict[str, Any]]] = {}

    def record(
        self,
        serial: str,
        operation: str,
        duration_seconds: float = 0.0,
        *,
        success: bool = True,
        timed_out: bool = False,
        byte_count: int = 0,
        dropped: int = 0,
        queue_depth: int | None = None,
    ) -> None:
        key = str(serial or "").strip()
        if not key:
            return
        name = str(operation or "other").strip() or "other"
        duration_ms = max(0.0, float(duration_seconds or 0.0) * 1000.0)
        with self._lock:
            operations = self._devices.setdefault(key, {})
            metric = operations.get(name)
            if metric is None:
                metric = {
                    "count": 0,
                    "failures": 0,
                    "timeouts": 0,
                    "bytes": 0,
                    "dropped": 0,
                    "max_queue_depth": 0,
                    "durations_ms": deque(maxlen=self._maxlen),
                    "updated_at": 0.0,
                }
                operations[name] = metric
            metric["count"] += 1
            if not success:
                metric["failures"] += 1
            if timed_out:
                metric["timeouts"] += 1
            metric["bytes"] += max(0, int(byte_count or 0))
            metric["dropped"] += max(0, int(dropped or 0))
            if queue_depth is not None:
                metric["max_queue_depth"] = max(metric["max_queue_depth"], max(0, int(queue_depth)))
            if duration_ms > 0:
                metric["durations_ms"].append(duration_ms)
            metric["updated_at"] = time.time()

    def snapshot(self, serial: str) -> dict[str, Any]:
        key = str(serial or "").strip()
        with self._lock:
            operations = self._devices.get(key, {})
            result: dict[str, Any] = {}
            for name, metric in operations.items():
                samples = sorted(metric["durations_ms"])
                result[name] = {
                    "count": metric["count"],
                    "failures": metric["failures"],
                    "timeouts": metric["timeouts"],
                    "bytes": metric["bytes"],
                    "dropped": metric["dropped"],
                    "max_queue_depth": metric["max_queue_depth"],
                    "sample_count": len(samples),
                    "p50_ms": self._percentile(samples, 0.50),
                    "p95_ms": self._percentile(samples, 0.95),
                    "updated_at": metric["updated_at"],
                }
        return {"serial": key, "operations": result}

    def reset(self, serial: str | None = None) -> None:
        with self._lock:
            if serial is None:
                self._devices.clear()
            else:
                self._devices.pop(str(serial).strip(), None)

    @staticmethod
    def _percentile(samples: list[float], percentile: float) -> float | None:
        if not samples:
            return None
        index = min(len(samples) - 1, max(0, int((len(samples) - 1) * percentile)))
        return round(samples[index], 2)


device_transport_metrics = DeviceTransportMetrics()
