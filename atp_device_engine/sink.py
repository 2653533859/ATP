"""ExecutionSink protocol and crash-safe SQLite WAL outbox implementation."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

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
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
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

    def mark_synced(self, idempotency_key: str, *, now: float | None = None) -> None:
        current = float(now if now is not None else time.time())
        self._conn.execute(
            "UPDATE outbox_events SET status = 'synced', last_error = NULL, updated_at = ? WHERE idempotency_key = ?",
            (current, idempotency_key),
        )
        self._conn.commit()

    def mark_failed(self, idempotency_key: str, error: str, *, now: float | None = None) -> None:
        current = float(now if now is not None else time.time())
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
        row = self._conn.execute(
            "SELECT COUNT(*) AS cnt FROM outbox_events WHERE status IN ('pending', 'failed')"
        ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def close(self) -> None:
        self._conn.close()
