"""Rolling H.264 ring-buffer recorder for pre-crash / pre-failure video replay."""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Iterable
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Deque
from uuid import uuid4

logger = logging.getLogger(__name__)
MAX_ACTIVE_BUFFERS = 16


def _collect_nal_types(data: bytes) -> set[int]:
    nal_types: set[int] = set()
    n = len(data)
    i = 0
    while i < n - 3:
        if data[i : i + 4] == b"\x00\x00\x00\x01":
            sc_len = 4
        elif data[i : i + 3] == b"\x00\x00\x01":
            sc_len = 3
        else:
            i += 1
            continue
        idx = i + sc_len
        if idx < n:
            nal_types.add(data[idx] & 0x1F)
        i = idx + 1
    return nal_types


@dataclass
class _TimedChunk:
    ts: float
    data: bytes
    is_keyframe: bool
    is_param_set: bool
    param_sets: tuple[bytes, ...] = ()


@dataclass
class RollingCaptureResult:
    status: str
    file_path: str = ""
    filename: str = ""
    media_type: str = "video/h264"
    format: str = "h264"
    duration_sec: float = 0.0
    packet_count: int = 0
    byte_count: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "file_path": self.file_path,
            "filename": self.filename,
            "media_type": self.media_type,
            "format": self.format,
            "duration_sec": self.duration_sec,
            "packet_count": self.packet_count,
            "byte_count": self.byte_count,
            "error": self.error,
        }


class _SerialRingBuffer:
    def __init__(self, *, pre_roll_sec: float, max_bytes: int) -> None:
        self.pre_roll_sec = max(2.0, float(pre_roll_sec))
        self.max_bytes = max(512 * 1024, int(max_bytes))
        self.chunks: Deque[_TimedChunk] = deque()
        self.total_bytes = 0
        self.sps_pps_packets: list[bytes] = []

    def append(self, data: bytes, now: float | None = None) -> None:
        if not data:
            return
        ts = now if now is not None else time.monotonic()
        nal_types = _collect_nal_types(data)
        is_param = bool(nal_types & {7, 8})
        is_key = 5 in nal_types
        if 7 in nal_types and 8 in nal_types:
            self.sps_pps_packets = [data]
        elif 7 in nal_types:
            pps_only = [
                p for p in self.sps_pps_packets if 8 in _collect_nal_types(p) and 7 not in _collect_nal_types(p)
            ]
            self.sps_pps_packets = [data, *pps_only[-1:]]
        elif 8 in nal_types:
            sps_only = [p for p in self.sps_pps_packets if 7 in _collect_nal_types(p)]
            self.sps_pps_packets = [*sps_only[-1:], data]

        paired_params = tuple(p for p in self.sps_pps_packets if p)
        self.chunks.append(
            _TimedChunk(
                ts=ts,
                data=data,
                is_keyframe=is_key,
                is_param_set=is_param,
                param_sets=paired_params,
            )
        )
        self.total_bytes += len(data)
        self._trim(ts)

    def _trim(self, now: float) -> None:
        cutoff = now - self.pre_roll_sec
        # Drop old GOP groups when exceeding time window or memory budget, keeping at least the newest keyframe
        while len(self.chunks) > 1:
            oldest = self.chunks[0]
            if oldest.ts >= cutoff and self.total_bytes <= self.max_bytes:
                break
            # Find next keyframe so we never leave an orphaned P-frame head without an IDR
            next_idr = next((idx for idx in range(1, len(self.chunks)) if self.chunks[idx].is_keyframe), None)
            if next_idr is None:
                if self.total_bytes > self.max_bytes:
                    removed = self.chunks.popleft()
                    self.total_bytes -= len(removed.data)
                    continue
                break
            if self.chunks[next_idr].ts < cutoff or self.total_bytes > self.max_bytes:
                for _ in range(next_idr):
                    removed = self.chunks.popleft()
                    self.total_bytes -= len(removed.data)
            else:
                break

    def collect_decodable_packets(self) -> tuple[list[bytes], float]:
        if not self.chunks:
            return [], 0.0
        items = list(self.chunks)
        first_idr = next((idx for idx, c in enumerate(items) if c.is_keyframe), None)
        if first_idr is None:
            return [], 0.0
        retained = items[first_idr:]
        packets: list[bytes] = []
        active_params = retained[0].param_sets or tuple(self.sps_pps_packets)
        for param in active_params:
            if param:
                packets.append(param)
        for idx, chunk in enumerate(retained):
            if idx == 0 and chunk.is_param_set and chunk.data in active_params:
                continue
            packets.append(chunk.data)
        duration = max(0.0, retained[-1].ts - retained[0].ts) if len(retained) >= 2 else 0.0
        return packets, round(duration, 2)


class RollingScrcpyRecorder:
    """Manages active pre-failure H.264 ring buffers keyed by device serial."""

    def __init__(self, *, max_buffers: int = MAX_ACTIVE_BUFFERS) -> None:
        self._lock = threading.Lock()
        self._max_buffers = max(1, int(max_buffers))
        self._buffers: OrderedDict[str, _SerialRingBuffer] = OrderedDict()

    def start(
        self,
        serial: str,
        *,
        pre_roll_sec: float = 20.0,
        max_bytes: int = 24 * 1024 * 1024,
        seed_packets: Iterable[bytes] | None = None,
    ) -> None:
        key = str(serial or "").strip()
        if not key:
            return
        buf = _SerialRingBuffer(pre_roll_sec=pre_roll_sec, max_bytes=max_bytes)
        if seed_packets:
            for pkt in seed_packets:
                if pkt:
                    buf.append(pkt)
        with self._lock:
            self._buffers[key] = buf
            self._buffers.move_to_end(key)
            while len(self._buffers) > self._max_buffers:
                self._buffers.popitem(last=False)

    def stop(self, serial: str) -> None:
        key = str(serial or "").strip()
        with self._lock:
            self._buffers.pop(key, None)

    def is_active(self, serial: str) -> bool:
        key = str(serial or "").strip()
        with self._lock:
            return key in self._buffers

    def record_chunk(self, serial: str, data: bytes, *, now: float | None = None) -> None:
        key = str(serial or "").strip()
        if not key or not data:
            return
        with self._lock:
            buf = self._buffers.get(key)
            if buf is not None:
                buf.append(data, now=now)
                self._buffers.move_to_end(key)

    def export_snapshot(self, serial: str, *, output_dir: str | None = None) -> RollingCaptureResult:
        key = str(serial or "").strip()
        with self._lock:
            buf = self._buffers.get(key)
            if buf is None:
                return RollingCaptureResult(status="not_active", error="该设备未开启滚存录制")
            packets, duration = buf.collect_decodable_packets()

        if not packets:
            return RollingCaptureResult(status="empty", error="滚存缓冲区暂无可用关键帧")

        target_dir = Path(output_dir) if output_dir else Path(tempfile.gettempdir())
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = f"{int(time.time() * 1000)}_{uuid4().hex[:8]}"
        safe_serial = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in key)
        h264_path = target_dir / f"rolling_{safe_serial}_{stamp}.h264"
        with open(h264_path, "wb") as handle:
            for pkt in packets:
                handle.write(pkt)

        total_bytes = os.path.getsize(h264_path)
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            mp4_path = target_dir / f"rolling_{safe_serial}_{stamp}.mp4"
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-f",
                        "h264",
                        "-i",
                        str(h264_path),
                        "-c:v",
                        "copy",
                        "-movflags",
                        "+faststart",
                        str(mp4_path),
                    ],
                    capture_output=True,
                    timeout=20,
                )
                if proc.returncode == 0 and mp4_path.exists() and mp4_path.stat().st_size > 0:
                    h264_path.unlink(missing_ok=True)
                    return RollingCaptureResult(
                        status="captured",
                        file_path=str(mp4_path),
                        filename=mp4_path.name,
                        media_type="video/mp4",
                        format="mp4",
                        duration_sec=duration,
                        packet_count=len(packets),
                        byte_count=mp4_path.stat().st_size,
                    )
                logger.warning(
                    "ffmpeg mux failed for rolling snapshot %s (rc=%s): %s",
                    key,
                    proc.returncode,
                    (proc.stderr or b"")[:300],
                )
                mp4_path.unlink(missing_ok=True)
            except Exception as exc:
                logger.warning("ffmpeg mux error for rolling snapshot %s: %s", key, exc)
                mp4_path.unlink(missing_ok=True)

        return RollingCaptureResult(
            status="captured",
            file_path=str(h264_path),
            filename=h264_path.name,
            media_type="video/h264",
            format="h264",
            duration_sec=duration,
            packet_count=len(packets),
            byte_count=total_bytes,
        )


rolling_scrcpy_recorder = RollingScrcpyRecorder()
