"""ExecutionSink protocol and crash-safe SQLite WAL outbox implementation."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from uuid import uuid4

from atp_device_engine.models import ArtifactRef, RoundResult, RunSummary, StepEvent

_BACKOFF_SECONDS = (5.0, 15.0, 45.0, 120.0, 300.0)


@runtime_checkable
class ExecutionSink(Protocol):
    """Decoupled sink interface shared by direct server and HTTP desktop runners."""

    def on_step(self, run_id: int, event: StepEvent) -> None: ...

    def on_progress(self, job_id: int, progress: dict[str, Any]) -> None: ...

    def on_round(self, run_id: int, result: RoundResult) -> None: ...

    def on_artifact(self, run_id: int, artifact: ArtifactRef) -> None: ...

    def on_finish(self, run_id: int, summary: RunSummary) -> None: ...


class InMemorySink:
    """In-memory ExecutionSink useful for standalone runner unit tests."""

    def __init__(self) -> None:
        self.steps: list[tuple[int, StepEvent]] = []
        self.progress: list[tuple[int, dict[str, Any]]] = []
        self.rounds: list[tuple[int, RoundResult]] = []
        self.artifacts: list[tuple[int, ArtifactRef]] = []
        self.finishes: list[tuple[int, RunSummary]] = []

    def on_step(self, run_id: int, event: StepEvent) -> None:
        self.steps.append((run_id, event))

    def on_progress(self, job_id: int, progress: dict[str, Any]) -> None:
        self.progress.append((job_id, dict(progress)))

    def on_round(self, run_id: int, result: RoundResult) -> None:
        self.rounds.append((run_id, result))

    def on_artifact(self, run_id: int, artifact: ArtifactRef) -> None:
        self.artifacts.append((run_id, artifact))

    def on_finish(self, run_id: int, summary: RunSummary) -> None:
        self.finishes.append((run_id, summary))


class LocalWalOutboxSink:
    """SQLite WAL-backed durable outbox implementing ExecutionSink."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS outbox_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_kind TEXT NOT NULL,
                    target_id INTEGER NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    artifact_path TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_retry_at REAL NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_outbox_status_retry ON outbox_events(status, next_retry_at, id)"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS run_id_mappings (
                    local_run_id INTEGER PRIMARY KEY,
                    remote_run_id INTEGER NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kv_state (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            self._conn.commit()

    def next_local_run_id(self) -> int:
        """Allocate a monotonically decreasing negative local run ID for offline special runs."""
        with self._lock:
            cur = self.get_state("next_local_run_id", -1)
            local_id = int(cur)
            if local_id >= 0:
                local_id = -1
            self.set_state("next_local_run_id", local_id - 1)
            return local_id

    def set_run_id_mapping(self, local_run_id: int, remote_run_id: int, *, now: float | None = None) -> None:
        ts = float(now if now is not None else time.time())
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO run_id_mappings (local_run_id, remote_run_id, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(local_run_id) DO UPDATE SET remote_run_id = excluded.remote_run_id
                """,
                (int(local_run_id), int(remote_run_id), ts),
            )
            self._conn.commit()

    def resolve_run_id(self, run_id: int) -> int:
        if int(run_id) > 0:
            return int(run_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT remote_run_id FROM run_id_mappings WHERE local_run_id = ?",
                (int(run_id),),
            ).fetchone()
            return int(row["remote_run_id"]) if row is not None else int(run_id)

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value_json FROM kv_state WHERE key = ?", (key,)).fetchone()
            if row is None:
                return default
            try:
                return json.loads(row["value_json"])
            except Exception:
                return default

    def set_state(self, key: str, value: Any, *, now: float | None = None) -> None:
        ts = float(now if now is not None else time.time())
        serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO kv_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, serialized, ts),
            )
            self._conn.commit()

    def enqueue(
        self,
        event_kind: str,
        target_id: int,
        idempotency_key: str,
        payload: dict[str, Any],
        *,
        artifact_path: str | None = None,
        now: float | None = None,
    ) -> bool:
        """Persist an outbox item idempotently; returns False on duplicate key."""
        ts = float(now if now is not None else time.time())
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            cursor = self._conn.execute(
                """
                INSERT OR IGNORE INTO outbox_events (
                    event_kind, target_id, idempotency_key, payload_json,
                    artifact_path, status, attempts, next_retry_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', 0, 0, ?, ?)
                """,
                (event_kind, int(target_id), idempotency_key, serialized, artifact_path, ts, ts),
            )
            self._conn.commit()
            return cursor.rowcount > 0

    def on_step(self, run_id: int, event: StepEvent) -> None:
        key = event.idempotency_key or f"step:{run_id}:{event.step_index}"
        payload = event.to_dict()
        payload["idempotency_key"] = key
        self.enqueue("step", run_id, key, payload, artifact_path=event.screenshot_path)

    def on_progress(self, job_id: int, progress: dict[str, Any]) -> None:
        key = str(progress.get("idempotency_key") or f"progress:{job_id}:{time.monotonic_ns()}")
        self.enqueue("progress", job_id, key, dict(progress))

    def on_round(self, run_id: int, result: RoundResult) -> None:
        key = result.idempotency_key or f"round:{run_id}:{result.round_index}"
        payload = result.to_dict()
        payload["idempotency_key"] = key
        self.enqueue("round", run_id, key, payload)

    def on_artifact(self, run_id: int, artifact: ArtifactRef) -> None:
        key = artifact.idempotency_key or f"artifact:{run_id}:{artifact.artifact_type}:{artifact.file_name}"
        if not artifact.upload_id:
            artifact.upload_id = uuid4().hex
        payload = artifact.to_dict()
        payload["idempotency_key"] = key
        self.enqueue("artifact", run_id, key, payload, artifact_path=artifact.local_path)

    def on_finish(self, run_id: int, summary: RunSummary) -> None:
        key = summary.idempotency_key or f"finish:{run_id}:{summary.status}"
        payload = summary.to_dict()
        payload["idempotency_key"] = key
        self.enqueue("finish", run_id, key, payload)

    def list_due(self, limit: int = 50, *, now: float | None = None) -> list[dict[str, Any]]:
        """Return pending or backoff-elapsed failed events in insertion order."""
        current = float(now if now is not None else time.time())
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, event_kind, target_id, idempotency_key, payload_json,
                       artifact_path, status, attempts, next_retry_at, last_error,
                       created_at, updated_at
                FROM outbox_events
                WHERE status IN ('pending', 'failed') AND next_retry_at <= ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (current, max(1, int(limit))),
            ).fetchall()
            results: list[dict[str, Any]] = []
            for row in rows:
                item = dict(row)
                item["payload"] = json.loads(item["payload_json"])
                results.append(item)
            return results

    def has_pending_prerequisites(self, target_id: int) -> bool:
        """Return True if any non-finish event for ``target_id`` is still unsynced."""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT 1 FROM outbox_events
                WHERE target_id = ?
                  AND status IN ('pending', 'failed')
                  AND event_kind IN ('special_create', 'step', 'round', 'artifact')
                LIMIT 1
                """,
                (int(target_id),),
            ).fetchone()
            return row is not None

    def mark_synced(self, idempotency_key: str, *, now: float | None = None) -> None:
        current = float(now if now is not None else time.time())
        with self._lock:
            self._conn.execute(
                "UPDATE outbox_events SET status = 'synced', last_error = NULL, updated_at = ? WHERE idempotency_key = ?",
                (current, idempotency_key),
            )
            self._conn.commit()

    def mark_failed(self, idempotency_key: str, error: str, *, now: float | None = None) -> None:
        current = float(now if now is not None else time.time())
        with self._lock:
            row = self._conn.execute(
                "SELECT attempts FROM outbox_events WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            next_attempts = (int(row["attempts"]) if row is not None else 0) + 1
            delay = _BACKOFF_SECONDS[min(next_attempts - 1, len(_BACKOFF_SECONDS) - 1)]
            self._conn.execute(
                """
                UPDATE outbox_events
                SET status = 'failed',
                    attempts = ?,
                    next_retry_at = ?,
                    last_error = ?,
                    updated_at = ?
                WHERE idempotency_key = ?
                """,
                (next_attempts, current + delay, error[:500], current, idempotency_key),
            )
            self._conn.commit()

    def pending_count(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM outbox_events WHERE status IN ('pending', 'failed')"
            ).fetchone()
            return int(row["cnt"]) if row is not None else 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class LocalWalHttpSink:
    """Writes durably to LocalWalOutboxSink first, then pushes over DesktopProtocolClient."""

    def __init__(
        self,
        outbox: LocalWalOutboxSink,
        protocol_client: Any = None,
        *,
        dispatch_job_id: int | None = None,
        lease_token: str | None = None,
        sink_mode: str = "case",
        chunk_threshold_bytes: int = 4 * 1024 * 1024,
        chunk_size_bytes: int = 2 * 1024 * 1024,
    ) -> None:
        self.outbox = outbox
        self.protocol_client = protocol_client
        self.dispatch_job_id = dispatch_job_id
        self.lease_token = lease_token
        self.sink_mode = sink_mode
        self.chunk_threshold_bytes = max(1024, int(chunk_threshold_bytes))
        self.chunk_size_bytes = max(1024, int(chunk_size_bytes))

    def create_special_run(
        self,
        local_run_id: int,
        task_id: int,
        *,
        device_id: int | None = None,
        device_serial: str | None = None,
        idempotency_key: str | None = None,
    ) -> int:
        """Create a MobileSpecialRun now if online, or buffer creation in WAL for offline replay."""
        key = idempotency_key or f"special_create:{task_id}:{local_run_id}"
        payload = {
            "local_run_id": int(local_run_id),
            "task_id": int(task_id),
            "device_id": device_id,
            "device_serial": device_serial,
            "dispatch_job_id": self.dispatch_job_id,
            "idempotency_key": key,
        }
        self.outbox.enqueue("special_create", local_run_id, key, payload)
        if self.protocol_client is None:
            return local_run_id
        try:
            remote_id = self._deliver_special_create(payload, key)
            self.outbox.mark_synced(key)
            return remote_id
        except Exception as exc:
            self.outbox.mark_failed(key, str(exc))
            return local_run_id

    def _deliver_special_create(self, payload: dict[str, Any], key: str) -> int:
        res = self.protocol_client.create_client_special_run(
            task_id=int(payload["task_id"]),
            device_id=payload.get("device_id"),
            device_serial=payload.get("device_serial"),
            dispatch_job_id=payload.get("dispatch_job_id"),
            idempotency_key=key,
        )
        remote_id = int(res["id"])
        local_id = int(payload["local_run_id"])
        if local_id < 0:
            self.outbox.set_run_id_mapping(local_id, remote_id)
        return remote_id

    def _deliver_step(self, run_id: int, payload: dict[str, Any], key: str) -> None:
        if self.protocol_client is None:
            return
        step = StepEvent(
            step_index=int(payload["step_index"]),
            name=str(payload["name"]),
            status=str(payload["status"]),
            duration_ms=int(payload.get("duration_ms", 0)),
            request_data=payload.get("request_data"),
            response_data=payload.get("response_data"),
            screenshot_path=payload.get("screenshot_path"),
            screenshot_url=payload.get("screenshot_url"),
            error_message=payload.get("error_message"),
            idempotency_key=key,
        )
        self.protocol_client.report_client_run_steps(run_id, steps=[step], idempotency_key=key)

    def _deliver_round(self, payload: dict[str, Any], key: str) -> None:
        if self.protocol_client is None:
            return
        job_id = payload.get("dispatch_job_id") or self.dispatch_job_id
        if not job_id:
            return
        rnd = RoundResult(
            round_index=int(payload["round_index"]),
            status=str(payload.get("status") or "completed"),
            duration_ms=payload.get("duration_ms"),
            metrics=dict(payload.get("metrics") or {}),
            error_message=payload.get("error_message"),
            idempotency_key=key,
        )
        self.protocol_client.recover_job(int(job_id), rounds=[rnd], idempotency_key=key)

    def _deliver_artifact(self, remote_run_id: int, payload: dict[str, Any], key: str) -> None:
        if self.protocol_client is None:
            return
        if remote_run_id <= 0:
            raise RuntimeError("remote_run_id_pending")
        local_path = Path(str(payload["local_path"]))
        if not local_path.is_file():
            raise FileNotFoundError(f"Artifact missing on disk: {local_path}")
        size = local_path.stat().st_size
        artifact_type = str(payload["artifact_type"])
        file_name = str(payload.get("file_name") or local_path.name)
        content_type = str(payload.get("content_type") or "application/octet-stream")

        if size <= self.chunk_threshold_bytes:
            self.protocol_client.upload_client_special_artifact(
                remote_run_id,
                artifact_type=artifact_type,
                file_path=local_path,
                file_name=file_name,
                content_type=content_type,
                idempotency_key=key,
            )
            return

        upload_id = str(payload.get("upload_id") or uuid4().hex)
        total_chunks = max(1, math.ceil(size / self.chunk_size_bytes))
        digest = hashlib.sha256()
        with local_path.open("rb") as fh:
            while block := fh.read(1024 * 1024):
                digest.update(block)
        expected_sha256 = digest.hexdigest()

        uploaded_set: set[int] = set()
        try:
            status_res = self.protocol_client.get_uploaded_artifact_chunks(remote_run_id, upload_id)
            uploaded_set = {int(idx) for idx in (status_res.get("uploaded_chunks") or [])}
        except Exception:
            uploaded_set = set()

        with local_path.open("rb") as fh:
            for chunk_index in range(total_chunks):
                if chunk_index in uploaded_set:
                    continue
                fh.seek(chunk_index * self.chunk_size_bytes)
                chunk_bytes = fh.read(self.chunk_size_bytes)
                if not chunk_bytes:
                    break
                self.protocol_client.upload_client_special_artifact_chunk(
                    remote_run_id,
                    upload_id=upload_id,
                    chunk_index=chunk_index,
                    total_chunks=total_chunks,
                    chunk_bytes=chunk_bytes,
                    file_name=file_name,
                )

        self.protocol_client.complete_client_special_artifact_chunks(
            remote_run_id,
            upload_id=upload_id,
            artifact_type=artifact_type,
            file_name=file_name,
            total_chunks=total_chunks,
            idempotency_key=key,
            content_type=content_type,
            expected_sha256=expected_sha256,
        )

    def _deliver_finish(self, run_id: int, payload: dict[str, Any], key: str) -> None:
        if self.protocol_client is None:
            return
        self.protocol_client.finish_client_run(
            run_id,
            status=str(payload["status"]),
            duration_ms=int(payload.get("duration_ms", 0)),
            error_message=payload.get("error_message"),
            result_summary=dict(payload.get("summary") or {}),
            dispatch_job_id=payload.get("dispatch_job_id") or self.dispatch_job_id,
            lease_token=payload.get("lease_token") or self.lease_token,
            idempotency_key=key,
        )

    def _deliver_special_finish(self, remote_run_id: int, payload: dict[str, Any], key: str) -> None:
        if self.protocol_client is None:
            return
        if remote_run_id <= 0:
            raise RuntimeError("remote_run_id_pending")
        summary_dict = dict(payload.get("summary") or {})
        if payload.get("rounds"):
            summary_dict.setdefault("rounds", payload["rounds"])
        if payload.get("error_message") and "error_message" not in summary_dict:
            summary_dict["error_message"] = payload["error_message"]
        self.protocol_client.finish_client_special_run(
            remote_run_id,
            status=str(payload["status"]),
            duration_ms=int(payload.get("duration_ms") or 0),
            summary=summary_dict,
            metrics=list(payload.get("metrics") or []),
            incidents=list(payload.get("incidents") or []),
            events=list(payload.get("events") or []),
            dispatch_job_id=payload.get("dispatch_job_id") or self.dispatch_job_id,
            lease_token=payload.get("lease_token") or self.lease_token,
            idempotency_key=key,
        )

    def on_step(self, run_id: int, event: StepEvent) -> None:
        key = event.idempotency_key or f"step:{run_id}:{event.step_index}"
        self.outbox.on_step(run_id, event)
        if self.protocol_client is None:
            return
        try:
            self.protocol_client.report_client_run_steps(run_id, steps=[event], idempotency_key=key)
            self.outbox.mark_synced(key)
        except Exception as exc:
            self.outbox.mark_failed(key, str(exc))

    def on_progress(self, job_id: int, progress: dict[str, Any]) -> None:
        key = str(progress.get("idempotency_key") or f"progress:{job_id}:{time.monotonic_ns()}")
        self.outbox.on_progress(job_id, {**progress, "idempotency_key": key})
        if self.protocol_client is None or not self.lease_token:
            return
        try:
            self.protocol_client.report_progress(job_id, lease_token=self.lease_token, progress=progress)
            self.outbox.mark_synced(key)
        except Exception as exc:
            self.outbox.mark_failed(key, str(exc))

    def on_round(self, run_id: int, result: RoundResult) -> None:
        key = result.idempotency_key or f"round:{run_id}:{result.round_index}"
        payload = result.to_dict()
        payload["idempotency_key"] = key
        payload["dispatch_job_id"] = self.dispatch_job_id
        self.outbox.enqueue("round", run_id, key, payload)
        if self.protocol_client is None or not self.dispatch_job_id:
            return
        try:
            self._deliver_round(payload, key)
            self.outbox.mark_synced(key)
        except Exception as exc:
            self.outbox.mark_failed(key, str(exc))

    @staticmethod
    def _cleanup_synced_artifact(payload: dict[str, Any]) -> None:
        if not payload.get("cleanup_after_sync"):
            return
        raw_path = payload.get("local_path")
        if not raw_path:
            return
        try:
            file_path = Path(str(raw_path))
            file_path.unlink(missing_ok=True)
            parent = file_path.parent
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            pass

    def on_artifact(self, run_id: int, artifact: ArtifactRef) -> None:
        key = artifact.idempotency_key or f"artifact:{run_id}:{artifact.artifact_type}:{artifact.file_name}"
        if not artifact.upload_id:
            artifact.upload_id = uuid4().hex
        payload = artifact.to_dict()
        payload["idempotency_key"] = key
        self.outbox.enqueue("artifact", run_id, key, payload, artifact_path=artifact.local_path)
        remote_run_id = self.outbox.resolve_run_id(run_id)
        if self.protocol_client is None or remote_run_id <= 0:
            return
        try:
            self._deliver_artifact(remote_run_id, payload, key)
            self.outbox.mark_synced(key)
            self._cleanup_synced_artifact(payload)
        except Exception as exc:
            self.outbox.mark_failed(key, str(exc))

    def on_finish(self, run_id: int, summary: RunSummary) -> None:
        is_special = self.sink_mode == "special"
        kind = "special_finish" if is_special else "finish"
        key = summary.idempotency_key or f"{kind}:{run_id}:{summary.status}"
        payload = summary.to_dict()
        payload["idempotency_key"] = key
        if self.dispatch_job_id is not None:
            payload["dispatch_job_id"] = self.dispatch_job_id
        if self.lease_token is not None:
            payload["lease_token"] = self.lease_token
        self.outbox.enqueue(kind, run_id, key, payload)

        remote_run_id = self.outbox.resolve_run_id(run_id)
        if self.protocol_client is None or remote_run_id <= 0 or self.outbox.has_pending_prerequisites(run_id):
            return
        try:
            if is_special:
                self._deliver_special_finish(remote_run_id, payload, key)
            else:
                self._deliver_finish(remote_run_id, payload, key)
            self.outbox.mark_synced(key)
        except Exception as exc:
            self.outbox.mark_failed(key, str(exc))

    def flush_due(self, limit: int = 50, *, force: bool = False) -> int:
        """Retry pending/failed outbox items in causal insertion order when connectivity is restored."""
        if self.protocol_client is None:
            return 0
        synced = 0
        blocked_targets: set[int] = set()
        now_arg = (time.time() + 86400.0) if force else None
        for row in self.outbox.list_due(limit=limit, now=now_arg):
            kind = str(row["event_kind"])
            key = str(row["idempotency_key"])
            target_id = int(row["target_id"])
            if target_id in blocked_targets:
                continue
            payload = dict(row.get("payload") or {})
            try:
                resolved_run_id = self.outbox.resolve_run_id(target_id)
                if kind == "special_create":
                    self._deliver_special_create(payload, key)
                elif kind == "step":
                    self._deliver_step(resolved_run_id, payload, key)
                elif kind == "round":
                    self._deliver_round(payload, key)
                elif kind == "artifact":
                    self._deliver_artifact(resolved_run_id, payload, key)
                elif kind == "finish":
                    self._deliver_finish(resolved_run_id, payload, key)
                elif kind == "special_finish":
                    self._deliver_special_finish(resolved_run_id, payload, key)
                elif kind == "progress":
                    token = str(payload.get("lease_token") or self.lease_token or "")
                    if not token:
                        continue
                    self.protocol_client.report_progress(target_id, lease_token=token, progress=payload)
                else:
                    continue
                self.outbox.mark_synced(key)
                if kind == "artifact":
                    self._cleanup_synced_artifact(payload)
                synced += 1
            except Exception as exc:
                self.outbox.mark_failed(key, str(exc))
                if kind in {"special_create", "step", "round", "artifact"}:
                    blocked_targets.add(target_id)
        return synced
