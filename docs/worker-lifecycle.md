# Worker State, Retry, Timeout, and Recovery Policy

This document defines the runtime policy for Celery workers and persisted run state. Use it when changing `backend/app/worker/*`, execution models, or cleanup tasks.

## State Model

### Case / Suite / Plan Execution

| State | Meaning | Owner | Next States |
| --- | --- | --- | --- |
| `pending` | A run exists. The dispatch may still be waiting for publication or client pickup. | API or scheduler | `running`, `error`, `cancelled` (case only) |
| `running` | The worker or client claimed the run. | Execution worker or client | `passed`, `failed`, `error`, `cancelled` (case only) |
| `passed` | Execution completed and all required checks passed. | Executor / suite / plan orchestration | terminal |
| `failed` | Execution completed but assertions, child cases, or pass-rate policy failed. | Executor / suite / plan orchestration | terminal |
| `error` | Infrastructure, configuration, missing resource, timeout cleanup, or unhandled exception prevented normal execution. | Worker / cleanup / executor | terminal |
| `skipped` | Child item was not run because fail-fast or policy stopped a parent run. | Suite / plan orchestration | terminal child item only |

For server runs, commit the run and its dispatch intent together before waking the publisher. Reconcile `uncertain` deliveries individually before any replay. Desktop runs use `ClientDispatchJob`. See [dispatch and recovery](execution-reliability-plan-2026-12-12.md).

`PerformanceRun` uses `pending`, `running`, and `cancelling` as active states and `success`, `failed`, and `cancelled` as terminal states.

### Scheduled mobile special runs

`check_mobile_special_schedules` advances the due time with a conditional update. For deterministic five-field UTC schedules bound to a `client_owned` device ID, the [desktop gateway](../desktop/README.md) owns execution, even while offline. The server dispatches expressions with random `R` fields using the stored `next_run_at`. The scanner and gateway share a per-task, per-minute claim in `client_idempotency_records` for five-field schedules. The scanner leaves the claim to the gateway for desktop-owned schedules.

For server-owned schedules, the scanner commits the cursor and run with a `ClientDispatchJob` for a desktop target or an `ExecutionDispatch` for a Celery target. A routing failure records a failed run. The API publisher polls for committed intents and sends `run_mobile_special_task` with the run ID to `mobile_special` or the selected node queue. The message header `atp_run_identity` carries the identity from `config_snapshot._schedule_identity`. The worker takes the execution lease and atomically moves a matching `pending` run to `running` before device access. Manual launches use the direct enqueue path.

## Retry Policy

| Task Type | Retry Rule | Reason |
| --- | --- | --- |
| `run_test_case`, `run_test_suite`, `run_test_plan` | Do not auto-retry. | They mutate run records and may call external systems; retrying can duplicate child runs, reports, or bug creation. |
| `run_mobile_special_task` | Skip duplicate deliveries. | Repeating a launch can repeat device actions. Check the recorded result before starting a new run. |
| `diagnose_step_failure`, `diagnose_run_failure` | Do not auto-retry. | LLM diagnosis is best-effort and non-idempotent from the user's perspective. |
| `aggregate_healing_feedback` | Retry once after 300 seconds. | Aggregation is idempotent and safe to rerun. |
| `backup_postgres_daily`, `backup_postgres_weekly` | Retry twice after 300 seconds. | Backup script failure is operational and retryable. |
| cleanup / alert / scan tasks | Return structured failure summaries or log and continue unless explicitly declared retryable. | Maintenance tasks should not poison queues on persistent external failures. |

New tasks must choose one of these categories and document the choice in the task docstring or this file.

## Timeout Policy

Celery worker defaults are defined in `backend/app/worker/celery_app.py`:

- `task_soft_time_limit = 1500` seconds.
- `task_time_limit = 1800` seconds.
- `task_track_started = True`.
- `worker_prefetch_multiplier = 1`.
- `worker_max_tasks_per_child = 50`.

The five user-facing long-running tasks (`run_test_case`, `run_test_suite`, `run_test_plan`, `run_mobile_special_task`, and `run_performance_test`) explicitly set both Celery limits to `0`. They use renewable database leases instead, so legitimate runs longer than 30 minutes are not killed by a wall-clock threshold. Other tasks keep the defaults above.

Soft timeouts emit `celery_soft_timeout` logs and `atp_celery_timeouts_total{kind="soft"}`. Hard terminations emit `celery_hard_timeout` logs and `atp_celery_timeouts_total{kind="hard"}` through `backend/app/worker/timeout_alerts.py`.

Timeout signals for tasks that retain the defaults do not directly mutate run rows because Celery signal payloads do not reliably include ATP run IDs for every task. Long-running execution recovery is driven by its persisted lease and fencing token.

## Recovery Policy

| Scenario | Recovery Path |
| --- | --- |
| Celery task never starts after API created a run | `cleanup_stale_pending_runs` marks old `pending` `TestRun`, `SuiteRun`, and `PlanRun` rows as `error`. |
| Mobile special run stays `pending` for over two hours | `cleanup_stale_mobile_special_runs` changes it to `stopped`. The publisher skips terminal runs. |
| Worker crashes before commit to `running` | Same stale pending cleanup path. |
| Worker crashes after setting `running` | `reconcile_expired_execution_run_leases` locks the expired lease and changes a still-active run to its domain-safe terminal failure state. |
| Duplicate or delayed Celery delivery | The permanent `(task_type, run_id)` lease record rejects it; an explicit retry must use a newly created run ID. |
| Old Worker returns after lease recovery | Its fencing token can no longer release the lease; the exit guard restores the lost-worker failure state instead of accepting the stale result. |
| Soft/hard timeout on a non-execution task | Timeout alert/metric is emitted; task-specific cleanup remains responsible for persisted state. |
| Maintenance task failure | Task returns a structured summary or logs an exception; it should not leave partial user-facing run state without a compensating cleanup path. |

## Cancellation Policy

The shared workbench policy supports stop for Android special tasks and performance runs. Case runs use a separate [stop endpoint](../backend/app/api/v1/cases/runs.py) for Web, low-code Android and runs with associated desktop jobs. It accepts `pending` and `running` runs. Pending cases can become `cancelled` immediately. Active cases receive a cooperative cancellation request. Preserve the final state when a late worker reports completion.

Suite and plan runs retain their domain-specific terminal states. See the [state matrix](execution-state-contract.md) for retry and stop eligibility.

## Implementation Checklist

When adding or changing a worker task:

1. Pick the queue in `task_routes`.
2. Define retry behavior explicitly.
3. Ensure persisted rows follow the state model.
4. Commit state transitions before long-running external work starts.
5. Catch exceptions and write a terminal status for user-facing runs.
6. Add cleanup/recovery behavior if a task can leave `pending` or `running`.
7. Long-running execution tasks must use `execution_run_lease`; never add a fixed duration as a substitute for worker-loss evidence.
8. Add tests for route, retry, timeout, and stale-state behavior.

## Known Follow-Ups

- Split suite/plan execution orchestration out of `worker/tasks.py` into service helpers before adding richer cancellation.
- Add an operations page or metric for active/expired execution leases if production triage needs direct visibility.
- Consider a dedicated `cancelled` state only after API, worker, and reporting semantics are designed together.

Scheduled plan incident triage and controlled recovery are documented in `docs/scheduled-plan-incident-drill.md`.
