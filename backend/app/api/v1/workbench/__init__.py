"""Workbench aggregation and unified task actions package.

The workbench is intentionally a read/dispatch layer. It does not introduce a
second execution engine or a second source of truth for run state: list data is
read from the existing run tables and actions delegate to the existing domain
endpoints, so their project-role and executor checks remain authoritative.

import 顺序设计：先把所有可被 monkeypatch 的外部依赖与共享辅助挂到包命名空间，
再 import 子模块；子模块通过 ``import app.api.v1.workbench as _wb`` 引用它们，
确保原有 ``monkeypatch.setattr(workbench, "X", fake)`` 100% 兼容。
"""

from __future__ import annotations

from fastapi import APIRouter

# === 1. 外部依赖（先于子模块 import） ===
from app.api.deps import assert_project_access, get_current_user
from app.models.user_project import ProjectRole
from app.schemas.workbench import WorkbenchTaskActionOut
from app.services.audit import write_audit_log
from app.services.execution_commands import (
    claim_execution_command,
    complete_execution_command,
    fail_execution_command,
    mark_execution_command_indeterminate,
    normalize_execution_command_id,
)
from app.services.workbench_diagnosis import generate_workbench_failure_diagnosis

# === 2. 共享常量与辅助函数 ===
from .common import (
    StatusFilter,
    _ACTIVE_STATUSES,
    _FAILED_STATUSES,
    _STATUS_VALUES_BY_TYPE,
    _TASK_TYPES,
    _apply_archived_filter,
    _apply_case_status_filter,
    _apply_status_filter,
    _enum_value,
    _project_filter,
    _safe_rollback,
    _snapshot_user,
    _status_filter_for_type,
    _task_item,
    _workbench_task_project_id,
    _workbench_task_status,
)

# === 3. 子模块（路由与业务逻辑） ===
from . import actions, queries, todos
from .queries import (
    _apply_task_action_permissions,
    _collect_android_tasks,
    _collect_case_tasks,
    _collect_performance_tasks,
    _collect_plan_tasks,
    _collect_suite_tasks,
    _collect_tasks,
    _collect_todos,
    _count_tasks,
    _count_todos,
    _get_active_snooze_map,
    _parse_snoozed_targets,
    get_workbench_overview,
    list_workbench_tasks,
)
from .actions import (
    _ensure_retryable,
    _execute_action,
    _execute_idempotent_action,
    _retry_task,
    _stop_task,
    batch_workbench_action,
    diagnose_workbench_task_failure,
    retry_workbench_task,
    stop_workbench_task,
)
from .todos import (
    _batch_resolve_task_projects_and_authorize,
    _cleanup_orphaned_snooze,
    _delete_failed_run_todo,
    _delete_review_todo,
    _delete_todo_item,
    _logger,
    _resolve_todo_project_and_authorize,
    _snooze_todo_item,
    _unsnooze_todo_item,
    archive_workbench_tasks,
    batch_delete_workbench_todos,
    batch_snooze_workbench_todos,
    batch_unsnooze_workbench_todos,
    delete_workbench_todo,
    snooze_workbench_todo,
    unarchive_workbench_tasks,
    unsnooze_workbench_todo,
)

router = APIRouter(tags=["工作台"])
router.include_router(queries.router)
router.include_router(actions.router)
router.include_router(todos.router)

__all__ = [
    "router",
    "assert_project_access",
    "get_current_user",
    "ProjectRole",
    "WorkbenchTaskActionOut",
    "write_audit_log",
    "claim_execution_command",
    "complete_execution_command",
    "fail_execution_command",
    "mark_execution_command_indeterminate",
    "normalize_execution_command_id",
    "generate_workbench_failure_diagnosis",
    "StatusFilter",
    "_ACTIVE_STATUSES",
    "_FAILED_STATUSES",
    "_STATUS_VALUES_BY_TYPE",
    "_TASK_TYPES",
    "_apply_archived_filter",
    "_apply_case_status_filter",
    "_apply_status_filter",
    "_enum_value",
    "_project_filter",
    "_safe_rollback",
    "_snapshot_user",
    "_status_filter_for_type",
    "_task_item",
    "_workbench_task_project_id",
    "_workbench_task_status",
    "_apply_task_action_permissions",
    "_collect_android_tasks",
    "_collect_case_tasks",
    "_collect_performance_tasks",
    "_collect_plan_tasks",
    "_collect_suite_tasks",
    "_collect_tasks",
    "_collect_todos",
    "_count_tasks",
    "_count_todos",
    "_get_active_snooze_map",
    "_parse_snoozed_targets",
    "get_workbench_overview",
    "list_workbench_tasks",
    "_ensure_retryable",
    "_execute_action",
    "_execute_idempotent_action",
    "_retry_task",
    "_stop_task",
    "batch_workbench_action",
    "diagnose_workbench_task_failure",
    "retry_workbench_task",
    "stop_workbench_task",
    "_batch_resolve_task_projects_and_authorize",
    "_cleanup_orphaned_snooze",
    "_delete_failed_run_todo",
    "_delete_review_todo",
    "_delete_todo_item",
    "_logger",
    "_resolve_todo_project_and_authorize",
    "_snooze_todo_item",
    "_unsnooze_todo_item",
    "archive_workbench_tasks",
    "batch_delete_workbench_todos",
    "batch_snooze_workbench_todos",
    "batch_unsnooze_workbench_todos",
    "delete_workbench_todo",
    "snooze_workbench_todo",
    "unarchive_workbench_tasks",
    "unsnooze_workbench_todo",
    "queries",
    "actions",
    "todos",
]
