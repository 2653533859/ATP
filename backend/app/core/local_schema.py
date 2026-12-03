"""Versioned SQLite schema lifecycle for the single-user Windows profile.

Version 1 is the mapped schema first shipped with the local prototype. Existing
unversioned prototype databases are adopted only after their table/column
layout matches that baseline. Every later model change needs an explicit
versioned migration here; ``create_all`` must never silently patch old data.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from sqlalchemy import Engine, inspect
from sqlalchemy.engine import Connection

from app.models.base import Base

CURRENT_LOCAL_SCHEMA_VERSION = 28


def _create_sync_outbox(connection: Connection) -> None:
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS local_sync_outbox ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "client_id TEXT NOT NULL, "
        "run_type TEXT NOT NULL, "
        "run_id INTEGER NOT NULL, "
        "unique_key TEXT NOT NULL UNIQUE, "
        "payload_json TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'pending', "
        "attempts INTEGER NOT NULL DEFAULT 0, "
        "last_error TEXT, "
        "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "synced_at TEXT"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_local_sync_outbox_status_id ON local_sync_outbox(status, id)"
    )
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS cloud_run_summaries ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "client_id VARCHAR(64) NOT NULL, "
        "machine_name VARCHAR(64) NOT NULL, "
        "unique_key VARCHAR(128) NOT NULL, "
        "run_type VARCHAR(32) NOT NULL, "
        "run_id INTEGER NOT NULL, "
        "project_name VARCHAR(128) NOT NULL, "
        "project_code VARCHAR(64) NOT NULL, "
        "title VARCHAR(256) NOT NULL, "
        "status VARCHAR(32) NOT NULL, "
        "started_at DATETIME, "
        "finished_at DATETIME, "
        "duration_ms INTEGER, "
        "triggered_by VARCHAR(64) NOT NULL DEFAULT 'admin', "
        "environment VARCHAR(64), "
        "metrics JSON NOT NULL DEFAULT '{}', "
        "error_summary TEXT, "
        "steps_summary JSON NOT NULL DEFAULT '[]', "
        "reported_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_cloud_run_summaries_unique_key UNIQUE (unique_key)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_cloud_run_summaries_client_id ON cloud_run_summaries(client_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_cloud_run_summaries_run_type ON cloud_run_summaries(run_type)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_cloud_run_summaries_project_code ON cloud_run_summaries(project_code)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_cloud_run_summaries_status ON cloud_run_summaries(status)"
    )


def _create_job_queue(connection: Connection, table_name: str = "local_jobs") -> None:
    connection.exec_driver_sql(f"""CREATE TABLE {table_name} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_name TEXT NOT NULL,
        run_id INTEGER NOT NULL,
        run_created_at TEXT,
        args_json TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued',
        error TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        started_at TEXT,
        finished_at TEXT,
        UNIQUE(task_name, run_id, run_created_at)
    )""")
    if table_name == "local_jobs":
        connection.exec_driver_sql("CREATE INDEX ix_local_jobs_status_id ON local_jobs(status, id)")


def _upgrade_job_queue_identity(connection: Connection) -> None:
    """Old SQLite run IDs may be reused after a case is deleted."""
    _create_job_queue(connection, "local_jobs_next")
    rows = connection.exec_driver_sql(
        "SELECT id, task_name, run_id, args_json, status, error, created_at, started_at, finished_at " "FROM local_jobs"
    ).all()
    for row in rows:
        job_id, task_name, run_id, payload, status, error, created_at, started_at, finished_at = row
        if status in {"queued", "running"}:
            status, error = "interrupted", "本地队列升级；请检查原运行后重新提交"
            table = {"run_test_case": "test_runs", "run_test_suite": "suite_runs", "run_test_plan": "plan_runs"}.get(
                task_name
            )
            if table:
                connection.exec_driver_sql(
                    f"UPDATE {table} SET status='error', error_message=? "
                    "WHERE id=? AND status IN ('pending', 'running')",
                    (error, run_id),
                )
        connection.exec_driver_sql(
            "INSERT INTO local_jobs_next(id, task_name, run_id, args_json, status, error, "
            "created_at, started_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (job_id, task_name, run_id, payload, status, error, created_at, started_at, finished_at),
        )
    connection.exec_driver_sql("DROP TABLE local_jobs")
    connection.exec_driver_sql("ALTER TABLE local_jobs_next RENAME TO local_jobs")
    connection.exec_driver_sql("CREATE INDEX ix_local_jobs_status_id ON local_jobs(status, id)")


def _create_run_id_allocator(connection: Connection) -> None:
    connection.exec_driver_sql("CREATE TABLE local_run_ids (id INTEGER PRIMARY KEY AUTOINCREMENT)")
    highest = connection.exec_driver_sql(
        "SELECT MAX(value) FROM ("
        "SELECT COALESCE(MAX(id), 0) AS value FROM test_runs UNION ALL "
        "SELECT COALESCE(MAX(id), 0) FROM suite_runs UNION ALL "
        "SELECT COALESCE(MAX(id), 0) FROM plan_runs UNION ALL "
        "SELECT COALESCE(MAX(id), 0) FROM mobile_special_runs UNION ALL "
        "SELECT COALESCE(MAX(run_id), 0) FROM local_jobs UNION ALL "
        "SELECT COALESCE(MAX(run_id), 0) FROM execution_run_leases)"
    ).scalar_one()
    if highest:
        connection.exec_driver_sql("INSERT INTO local_run_ids(id) VALUES (?)", (highest,))


LOCAL_MIGRATIONS: dict[int, Callable[[Connection], None]] = {
    2: _create_job_queue,
    3: _upgrade_job_queue_identity,
    4: _create_run_id_allocator,
}


def _extend_run_id_allocator(connection: Connection) -> None:
    highest = connection.exec_driver_sql(
        "SELECT MAX(value) FROM (SELECT COALESCE(MAX(id), 0) AS value FROM performance_runs "
        "UNION ALL SELECT COALESCE(MAX(id), 0) FROM mobile_special_runs "
        "UNION ALL SELECT COALESCE(MAX(id), 0) FROM local_run_ids)"
    ).scalar_one()
    if highest:
        connection.exec_driver_sql("INSERT OR IGNORE INTO local_run_ids(id) VALUES (?)", (highest,))


LOCAL_MIGRATIONS[5] = _extend_run_id_allocator


def _deprecated_group_cancellations(connection: Connection) -> None:
    """版本 6 曾创建 local_group_cancellations 表；该表与 request_group_cancel 均无调用方，已删除。

    保留空迁移维持版本链连续：老库从版本 5 升级时不会因缺号失败；已建过该表的
    开发库由版本 12 负责把它删掉。
    """


LOCAL_MIGRATIONS[6] = _deprecated_group_cancellations


def _create_hermes_actions(connection: Connection) -> None:
    # Freeze version 7's shape; using current model metadata would add version
    # 8's identity column early and make the following migration fail.
    connection.exec_driver_sql("""CREATE TABLE hermes_actions (
        id INTEGER NOT NULL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        command_id VARCHAR(64) NOT NULL,
        action VARCHAR(32) NOT NULL,
        request_hash VARCHAR(64) NOT NULL,
        resource_id INTEGER NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT uq_hermes_action_command UNIQUE(user_id, command_id)
    )""")


LOCAL_MIGRATIONS[7] = _create_hermes_actions


def _create_command_resource_identities(connection: Connection) -> None:
    for table_name in ("test_suites", "suite_runs"):
        connection.exec_driver_sql(
            f"ALTER TABLE {table_name} ADD COLUMN identity_token VARCHAR(32) NOT NULL DEFAULT ''"
        )
        last_id = -1
        while True:
            ids = (
                connection.exec_driver_sql(
                    f"SELECT id FROM {table_name} WHERE id > ? ORDER BY id LIMIT 1000", (last_id,)
                )
                .scalars()
                .all()
            )
            if not ids:
                break
            for resource_id in ids:
                connection.exec_driver_sql(
                    f"UPDATE {table_name} SET identity_token=? WHERE id=?", (uuid4().hex, resource_id)
                )
            last_id = ids[-1]
    # Old receipts remain unverified; looking up the current ID could bind the wrong resource.
    connection.exec_driver_sql("ALTER TABLE hermes_actions ADD COLUMN resource_identity VARCHAR(32)")


LOCAL_MIGRATIONS[8] = _create_command_resource_identities


def _create_execution_dispatches(connection: Connection) -> None:
    # Freeze version 9's shape so later mapped fields cannot leak into this migration.
    connection.exec_driver_sql("""CREATE TABLE execution_dispatches (
        id VARCHAR(32) NOT NULL PRIMARY KEY,
        project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        run_id INTEGER NOT NULL,
        run_identity VARCHAR(32) NOT NULL,
        task_name VARCHAR(64) NOT NULL,
        queue VARCHAR(128) NOT NULL,
        mode VARCHAR(16) NOT NULL,
        args_ciphertext TEXT NOT NULL,
        status VARCHAR(16) NOT NULL DEFAULT 'pending',
        attempt_count INTEGER NOT NULL DEFAULT 0,
        claim_token VARCHAR(32),
        claimed_at DATETIME,
        submitted_at DATETIME,
        error_code VARCHAR(64),
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT uq_execution_dispatches_task_identity UNIQUE(task_name, run_identity)
    )""")
    connection.exec_driver_sql(
        "CREATE INDEX ix_execution_dispatches_mode_status_created " "ON execution_dispatches(mode, status, created_at)"
    )


LOCAL_MIGRATIONS[9] = _create_execution_dispatches


def _extend_execution_acceptance(connection: Connection) -> None:
    connection.exec_driver_sql("ALTER TABLE execution_dispatches ADD COLUMN execution_token VARCHAR(32)")
    connection.exec_driver_sql("ALTER TABLE execution_dispatches ADD COLUMN accepted_at DATETIME")
    connection.exec_driver_sql("ALTER TABLE execution_run_leases ADD COLUMN run_identity VARCHAR(32)")
    _extend_job_dispatch_identity(connection)


def _extend_job_dispatch_identity(connection: Connection) -> None:
    connection.exec_driver_sql("ALTER TABLE local_jobs ADD COLUMN dispatch_id VARCHAR(32)")
    connection.exec_driver_sql("ALTER TABLE local_jobs ADD COLUMN run_identity VARCHAR(32)")
    # Only bind queue records whose existing timestamp still identifies this run.
    connection.exec_driver_sql("""UPDATE local_jobs SET run_identity=(
        SELECT identity_token FROM suite_runs
        WHERE suite_runs.id=local_jobs.run_id AND suite_runs.created_at=local_jobs.run_created_at
    ) WHERE task_name='run_test_suite'""")
    connection.exec_driver_sql("""UPDATE local_jobs SET dispatch_id=(
        SELECT id FROM execution_dispatches WHERE task_name='run_test_suite'
        AND mode='local' AND run_id=local_jobs.run_id AND run_identity=local_jobs.run_identity
    ) WHERE task_name='run_test_suite' AND run_identity IS NOT NULL""")
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX uq_local_jobs_dispatch ON local_jobs(dispatch_id) WHERE dispatch_id IS NOT NULL"
    )


LOCAL_MIGRATIONS[10] = _extend_execution_acceptance


def _create_group_recovery(connection: Connection) -> None:
    connection.exec_driver_sql("ALTER TABLE suite_runs ADD COLUMN cancel_requested_at DATETIME")
    connection.exec_driver_sql("ALTER TABLE plan_runs ADD COLUMN cancel_requested_at DATETIME")
    connection.exec_driver_sql("ALTER TABLE plan_runs ADD COLUMN identity_token VARCHAR(32) NOT NULL DEFAULT ''")
    last_id = -1
    while True:
        ids = (
            connection.exec_driver_sql("SELECT id FROM plan_runs WHERE id > ? ORDER BY id LIMIT 1000", (last_id,))
            .scalars()
            .all()
        )
        if not ids:
            break
        for run_id in ids:
            connection.exec_driver_sql("UPDATE plan_runs SET identity_token=? WHERE id=?", (uuid4().hex, run_id))
        last_id = ids[-1]
    connection.exec_driver_sql("""UPDATE local_jobs SET run_identity=(
        SELECT identity_token FROM plan_runs WHERE plan_runs.id=local_jobs.run_id
        AND plan_runs.created_at=local_jobs.run_created_at
    ) WHERE task_name='run_test_plan'""")
    connection.exec_driver_sql("""CREATE TABLE group_run_children (
        id INTEGER NOT NULL PRIMARY KEY,
        parent_kind VARCHAR(16) NOT NULL,
        parent_run_id INTEGER NOT NULL,
        parent_identity VARCHAR(32) NOT NULL,
        child_kind VARCHAR(16) NOT NULL,
        child_id INTEGER NOT NULL,
        child_identity VARCHAR(128) NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT uq_group_run_children_identity UNIQUE(parent_kind, parent_identity, child_id, child_identity)
    )""")
    connection.exec_driver_sql(
        "CREATE INDEX ix_group_run_children_parent_identity ON group_run_children(parent_identity)"
    )


LOCAL_MIGRATIONS[11] = _create_group_recovery


def _drop_group_cancellations(connection: Connection) -> None:
    # 版本 6 曾建表、后确认无任何调用方；只有经历过版本 6..11 升级的开发库才带着这张空表。
    connection.exec_driver_sql("DROP TABLE IF EXISTS local_group_cancellations")


LOCAL_MIGRATIONS[12] = _drop_group_cancellations


def _create_device_agents_tables(connection: Connection) -> None:
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS remote_agents ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "name VARCHAR(128) NOT NULL UNIQUE, "
        "status VARCHAR(32) NOT NULL DEFAULT 'OFFLINE', "
        "agent_version VARCHAR(32), "
        "os_info VARCHAR(256), "
        "last_seen_at DATETIME, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL"
        ")"
    )
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_remote_agents_name ON remote_agents(name)")
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS remote_agent_devices ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "agent_id INTEGER NOT NULL REFERENCES remote_agents(id) ON DELETE CASCADE, "
        "usb_serial VARCHAR(128) NOT NULL, "
        "tunnel_port INTEGER NOT NULL UNIQUE, "
        "model VARCHAR(128), "
        "brand VARCHAR(128), "
        "os_version VARCHAR(64), "
        "last_seen_at DATETIME, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "CONSTRAINT uq_remote_agent_device_agent_serial UNIQUE(agent_id, usb_serial)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_remote_agent_devices_agent_id ON remote_agent_devices(agent_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_remote_agent_devices_usb_serial ON remote_agent_devices(usb_serial)"
    )


LOCAL_MIGRATIONS[13] = _create_device_agents_tables


def _create_api_keys_table(connection: Connection) -> None:
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS api_keys ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "name VARCHAR(128) NOT NULL, "
        "key_hash VARCHAR(64) NOT NULL UNIQUE, "
        "key_prefix VARCHAR(16) NOT NULL, "
        "user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
        "project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE, "
        "environment_id INTEGER REFERENCES environments(id) ON DELETE SET NULL, "
        "role VARCHAR(32) NOT NULL DEFAULT 'engineer', "
        "ip_allowlist JSON NOT NULL DEFAULT '[]', "
        "expires_at DATETIME, "
        "is_active BOOLEAN NOT NULL DEFAULT 1, "
        "last_used_at DATETIME, "
        "last_used_ip VARCHAR(64), "
        "total_calls INTEGER NOT NULL DEFAULT 0, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL"
        ")"
    )
    connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_api_keys_key_hash ON api_keys(key_hash)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_api_keys_project ON api_keys(project_id)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_api_keys_user ON api_keys(user_id)")


LOCAL_MIGRATIONS[14] = _create_api_keys_table
LOCAL_MIGRATIONS[15] = _create_sync_outbox


def _create_remote_node_grants(connection: Connection) -> None:
    """D5 多用户授权表：与 ``RemoteNodeGrant`` 模型逐字段一致。

    该表由云端判定、本地不写入；但本地库必须包含全部映射表，否则新版本
    启动时会被 ``_assert_current_schema`` 拒绝。
    """
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS remote_node_grants ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "node_client_id VARCHAR(64) NOT NULL, "
        "user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, "
        "project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE, "
        "access_level VARCHAR(16) NOT NULL, "
        "created_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "revoked_at DATETIME, "
        "revoked_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT ck_remote_node_grants_subject_exclusive "
        "CHECK ((user_id IS NULL) <> (project_id IS NULL))"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_remote_node_grants_node_client_id ON remote_node_grants(node_client_id)"
    )
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_remote_node_grants_active_user "
        "ON remote_node_grants(node_client_id, user_id) WHERE revoked_at IS NULL"
    )
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_remote_node_grants_active_project "
        "ON remote_node_grants(node_client_id, project_id) WHERE revoked_at IS NULL"
    )


LOCAL_MIGRATIONS[16] = _create_remote_node_grants


def _create_api_asset_tables(connection: Connection) -> None:
    """版本 17 补齐两张 API 资产表：与 ``ApiSchemaAsset``/``ApiContractAsset`` 模型逐字段一致。

    这两张表当年只随 Alembic 0051/0052 建到云端（Postgres），本地版本链里没有对应
    迁移：2026-08-07 之前由 ``create_all`` 建的本地库既没有它们，升级时也补不出来，
    升到版本 16 后会被 ``_assert_current_schema`` 拒绝启动（现场库 73 表即此形态）。
    """
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS api_schema_assets ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "name VARCHAR(128) NOT NULL, "
        "description TEXT, "
        "definition JSON NOT NULL, "
        "version INTEGER NOT NULL, "
        "owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_api_schema_assets_project_name UNIQUE (project_id, name)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS api_contract_assets ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "name VARCHAR(128) NOT NULL, "
        "role VARCHAR(16) NOT NULL, "
        "format VARCHAR(16) NOT NULL, "
        "description TEXT, "
        "definition JSON NOT NULL, "
        "version INTEGER NOT NULL, "
        "owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_api_contract_assets_project_role_name UNIQUE (project_id, role, name)"
        ")"
    )


LOCAL_MIGRATIONS[17] = _create_api_asset_tables


def _create_system_settings(connection: Connection) -> None:
    """补齐系统设置表，兼容升级前的本地数据库。"""
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS system_settings ("
        "key VARCHAR(128) PRIMARY KEY NOT NULL, "
        "value_encrypted TEXT NOT NULL"
        ")"
    )


LOCAL_MIGRATIONS[18] = _create_system_settings


def _create_android_agent_tables(connection: Connection) -> None:
    """创建 Android 自然语言自动化（Agent）会话、事件与命令表。"""
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS android_agent_sessions ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "device_id INTEGER REFERENCES devices(id) ON DELETE SET NULL, "
        "created_by INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "title VARCHAR(128) NOT NULL DEFAULT 'Android Agent Session', "
        "goal TEXT NOT NULL, "
        "expected_outcome TEXT NOT NULL, "
        "package_name VARCHAR(128) NOT NULL, "
        "llm_config_id INTEGER REFERENCES ai_llm_configs(id) ON DELETE SET NULL, "
        "status VARCHAR(32) NOT NULL DEFAULT 'created', "
        "controller VARCHAR(16) NOT NULL DEFAULT 'agent', "
        "version INTEGER NOT NULL DEFAULT 1, "
        "control_epoch INTEGER NOT NULL DEFAULT 0, "
        "lease_token VARCHAR(64), "
        "budget_max_steps INTEGER NOT NULL DEFAULT 30, "
        "budget_max_calls INTEGER NOT NULL DEFAULT 40, "
        "steps_count INTEGER NOT NULL DEFAULT 0, "
        "model_calls_count INTEGER NOT NULL DEFAULT 0, "
        "total_tokens INTEGER NOT NULL DEFAULT 0, "
        "error_code VARCHAR(64), "
        "context_values JSON NOT NULL DEFAULT '{}', "
        "started_at DATETIME, "
        "finished_at DATETIME, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_sessions_project_id ON android_agent_sessions(project_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_sessions_device_id ON android_agent_sessions(device_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_sessions_status ON android_agent_sessions(status)"
    )

    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS android_agent_events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "session_id INTEGER NOT NULL REFERENCES android_agent_sessions(id) ON DELETE CASCADE, "
        "seq INTEGER NOT NULL, "
        "event_type VARCHAR(32) NOT NULL, "
        "payload JSON NOT NULL DEFAULT '{}', "
        "artifact_refs JSON NOT NULL DEFAULT '[]', "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_android_agent_events_session_seq UNIQUE (session_id, seq)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_events_session_id ON android_agent_events(session_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_events_event_type ON android_agent_events(event_type)"
    )

    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS android_agent_commands ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "session_id INTEGER NOT NULL REFERENCES android_agent_sessions(id) ON DELETE CASCADE, "
        "seq INTEGER NOT NULL, "
        "control_epoch INTEGER NOT NULL, "
        "observation_id VARCHAR(64) NOT NULL, "
        "idempotency_key VARCHAR(64) NOT NULL, "
        "action VARCHAR(32) NOT NULL, "
        "status VARCHAR(32) NOT NULL DEFAULT 'prepared', "
        "params JSON NOT NULL DEFAULT '{}', "
        "error_message VARCHAR(256), "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_android_agent_commands_session_idempotency UNIQUE (session_id, idempotency_key)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_commands_session_id ON android_agent_commands(session_id)"
    )


LOCAL_MIGRATIONS[19] = _create_android_agent_tables


def _create_workbench_tables(connection: Connection) -> None:
    """创建工作台待办暂缓与任务归档表 (v20)。"""
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS workbench_todo_snoozes ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "todo_id VARCHAR(128) NOT NULL, "
        "user_id INTEGER NOT NULL, "
        "project_id INTEGER, "
        "reason TEXT, "
        "snoozed_until DATETIME, "
        "created_at DATETIME NOT NULL, "
        "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE, "
        "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE, "
        "CONSTRAINT uq_workbench_todo_snoozes_user_todo UNIQUE (user_id, todo_id)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_workbench_todo_snoozes_todo_id ON workbench_todo_snoozes(todo_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_workbench_todo_snoozes_user_id ON workbench_todo_snoozes(user_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_workbench_todo_snoozes_project_id ON workbench_todo_snoozes(project_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_workbench_todo_snoozes_snoozed_until ON workbench_todo_snoozes(snoozed_until)"
    )
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS workbench_archived_tasks ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "task_type VARCHAR(32) NOT NULL, "
        "run_id INTEGER NOT NULL, "
        "project_id INTEGER, "
        "archived_by INTEGER NOT NULL, "
        "archived_at DATETIME NOT NULL, "
        "FOREIGN KEY (archived_by) REFERENCES users(id) ON DELETE CASCADE, "
        "FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE, "
        "CONSTRAINT uq_workbench_archived_tasks_type_run UNIQUE (task_type, run_id)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_workbench_archived_tasks_project_id ON workbench_archived_tasks(project_id)"
    )


LOCAL_MIGRATIONS[20] = _create_workbench_tables


def _create_android_agent_draft_replay_tables(connection: Connection) -> None:
    """创建 Android Agent 草稿版本与独立回放表（v21，对应 Alembic 20261111_0088）。"""
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS android_agent_drafts ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "session_id INTEGER NOT NULL REFERENCES android_agent_sessions(id) ON DELETE CASCADE, "
        "version INTEGER NOT NULL, "
        "schema_version INTEGER NOT NULL DEFAULT 1, "
        "status VARCHAR(32) NOT NULL DEFAULT 'replayable', "
        "content_hash VARCHAR(64) NOT NULL, "
        "steps JSON NOT NULL DEFAULT '[]', "
        "assertions JSON NOT NULL DEFAULT '[]', "
        "variables JSON NOT NULL DEFAULT '[]', "
        "preconditions JSON NOT NULL DEFAULT '[]', "
        "blocking_issues JSON NOT NULL DEFAULT '[]', "
        "source_map JSON NOT NULL DEFAULT '{}', "
        "environment_snapshot JSON NOT NULL DEFAULT '{}', "
        "created_by INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "published_case_id INTEGER, "
        "published_at DATETIME, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_android_agent_drafts_session_version UNIQUE (session_id, version), "
        "CONSTRAINT uq_android_agent_drafts_session_hash UNIQUE (session_id, content_hash)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_drafts_project_id ON android_agent_drafts(project_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_drafts_session_id ON android_agent_drafts(session_id)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_android_agent_drafts_status ON android_agent_drafts(status)"
    )

    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS android_agent_replays ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "session_id INTEGER NOT NULL REFERENCES android_agent_sessions(id) ON DELETE CASCADE, "
        "draft_id INTEGER NOT NULL REFERENCES android_agent_drafts(id) ON DELETE CASCADE, "
        "draft_version INTEGER NOT NULL, "
        "content_hash VARCHAR(64) NOT NULL, "
        "idempotency_key VARCHAR(128) NOT NULL, "
        "status VARCHAR(32) NOT NULL DEFAULT 'queued', "
        "initial_state_confirmed BOOLEAN NOT NULL DEFAULT 0, "
        "module_id INTEGER REFERENCES modules(id) ON DELETE SET NULL, "
        "case_id INTEGER REFERENCES test_cases(id) ON DELETE SET NULL, "
        "run_id INTEGER REFERENCES test_runs(id) ON DELETE SET NULL, "
        "environment_snapshot JSON NOT NULL DEFAULT '{}', "
        "evidence JSON NOT NULL DEFAULT '{}', "
        "error_code VARCHAR(64), "
        "started_at DATETIME, "
        "finished_at DATETIME, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "CONSTRAINT uq_android_agent_replays_draft_idempotency UNIQUE (draft_id, idempotency_key)"
        ")"
    )
    for index_name, column in (
        ("ix_android_agent_replays_project_id", "project_id"),
        ("ix_android_agent_replays_session_id", "session_id"),
        ("ix_android_agent_replays_draft_id", "draft_id"),
        ("ix_android_agent_replays_status", "status"),
        ("ix_android_agent_replays_case_id", "case_id"),
        ("ix_android_agent_replays_run_id", "run_id"),
    ):
        connection.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS {index_name} ON android_agent_replays({column})")


LOCAL_MIGRATIONS[21] = _create_android_agent_draft_replay_tables


def _add_android_agent_terminal_assertions(connection: Connection) -> None:
    """v22：会话增加用户确认的终态断言列（对应 Alembic 20261111_0089）。"""
    columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(android_agent_sessions)")}
    if "terminal_assertions" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE android_agent_sessions ADD COLUMN terminal_assertions JSON NOT NULL DEFAULT '[]'"
        )


LOCAL_MIGRATIONS[22] = _add_android_agent_terminal_assertions


def _create_device_package_snapshots(connection: Connection) -> None:
    """v23：设备包名读取快照（对应 Alembic 20261111_0090）。"""
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS device_package_snapshots ("
        "id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
        "device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE, "
        "serial VARCHAR(128) NOT NULL, "
        "current_package VARCHAR(128), "
        "current_activity VARCHAR(256), "
        "packages JSON NOT NULL DEFAULT '[]', "
        "source VARCHAR(32) NOT NULL DEFAULT 'manual', "
        "triggered_by INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "read_at DATETIME NOT NULL, "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_device_package_snapshots_device_id " "ON device_package_snapshots(device_id)"
    )


LOCAL_MIGRATIONS[23] = _create_device_package_snapshots


def _create_recording_records(connection: Connection) -> None:
    """v24：录制历史、未保存草稿与 Web Trace/HAR 记录表（对应 Alembic 20261113_0091）。"""
    connection.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS recording_records ("
        "id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
        "project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, "
        "owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL, "
        "kind VARCHAR(16) NOT NULL, "
        "source VARCHAR(32) NOT NULL DEFAULT 'workbench', "
        "session_id VARCHAR(64), "
        "title VARCHAR(255) NOT NULL, "
        "target_url VARCHAR(1024), "
        "browser VARCHAR(32), "
        "device_id INTEGER REFERENCES devices(id) ON DELETE SET NULL, "
        "device_serial VARCHAR(128), "
        "case_id INTEGER REFERENCES test_cases(id) ON DELETE SET NULL, "
        "status VARCHAR(24) NOT NULL DEFAULT 'draft', "
        "steps JSON NOT NULL DEFAULT '[]', "
        "asset_ids JSON NOT NULL DEFAULT '[]', "
        "artifacts JSON NOT NULL DEFAULT '{}', "
        "summary JSON NOT NULL DEFAULT '{}', "
        "created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "CONSTRAINT uq_recording_records_project_kind_session_id UNIQUE (project_id, kind, session_id)"
        ")"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_recording_records_project_kind_updated "
        "ON recording_records(project_id, kind, updated_at)"
    )
    connection.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_recording_records_owner_updated " "ON recording_records(owner_id, updated_at)"
    )


LOCAL_MIGRATIONS[24] = _create_recording_records


def _add_device_worker_ownership(connection: Connection) -> None:
    inspector = inspect(connection)
    existing_columns = {col["name"] for col in inspector.get_columns("devices")}
    if "worker_id" in existing_columns and "worker_hostname" in existing_columns:
        connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_devices_serial ON devices(serial)")
        connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_devices_worker_id ON devices(worker_id)")
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_unclaimed_serial "
            "ON devices(serial) WHERE worker_id IS NULL"
        )
        return

    raw_conn = getattr(getattr(connection, "connection", None), "dbapi_connection", None)
    restore_fk = False
    if raw_conn is not None and not getattr(raw_conn, "in_transaction", True):
        cursor = raw_conn.cursor()
        try:
            row = cursor.execute("PRAGMA foreign_keys").fetchone()
            if row and int(row[0]):
                cursor.execute("PRAGMA foreign_keys=OFF")
                restore_fk = True
        finally:
            cursor.close()

    try:
        connection.exec_driver_sql(
            "CREATE TABLE devices_new ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "serial VARCHAR(128) NOT NULL, "
            "worker_id VARCHAR(128), "
            "worker_hostname VARCHAR(128), "
            "name VARCHAR(128), "
            "model VARCHAR(128), "
            "brand VARCHAR(64), "
            "os_version VARCHAR(32), "
            "sdk_version VARCHAR(16), "
            "resolution VARCHAR(32), "
            "status VARCHAR(7), "
            "ip_address VARCHAR(64), "
            "port INTEGER, "
            "description TEXT, "
            "last_seen_at DATETIME, "
            "created_at DATETIME NOT NULL, "
            "updated_at DATETIME NOT NULL, "
            "CONSTRAINT uq_devices_worker_id_serial UNIQUE (worker_id, serial)"
            ")"
        )
        connection.exec_driver_sql(
            "INSERT INTO devices_new ("
            "id, serial, worker_id, worker_hostname, name, model, brand, os_version, sdk_version, "
            "resolution, status, ip_address, port, description, last_seen_at, created_at, updated_at"
            ") SELECT "
            "id, serial, NULL, NULL, name, model, brand, os_version, sdk_version, "
            "resolution, status, ip_address, port, description, last_seen_at, created_at, updated_at "
            "FROM devices"
        )
        connection.exec_driver_sql("DROP TABLE devices")
        connection.exec_driver_sql("ALTER TABLE devices_new RENAME TO devices")
        connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_devices_serial ON devices(serial)")
        connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_devices_worker_id ON devices(worker_id)")
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_unclaimed_serial "
            "ON devices(serial) WHERE worker_id IS NULL"
        )
        fk_issues = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        if fk_issues:
            raise RuntimeError(f"local SQLite foreign key check failed on devices migration: {fk_issues[:3]}")
    finally:
        if restore_fk and raw_conn is not None and not getattr(raw_conn, "in_transaction", True):
            cursor = raw_conn.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()


LOCAL_MIGRATIONS[25] = _add_device_worker_ownership


def _add_performance_run_notified_at(connection: Connection) -> None:
    columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(performance_runs)")}
    if "notified_at" not in columns:
        connection.exec_driver_sql("ALTER TABLE performance_runs ADD COLUMN notified_at DATETIME")


LOCAL_MIGRATIONS[26] = _add_performance_run_notified_at


def _add_device_client_ownership_columns(connection: Connection) -> None:
    """对齐 Alembic 0095：devices 增加客户端归属与连接模式列。

    v25 的 devices 重建只覆盖 worker 归属；0095 之后模型新增的 client_id /
    owner_id / connection_mode 一直缺少 SQLite 迁移，旧库会在列校验时报错。
    """
    columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(devices)")}
    if "client_id" not in columns:
        connection.exec_driver_sql("ALTER TABLE devices ADD COLUMN client_id VARCHAR(128)")
    if "owner_id" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE devices ADD COLUMN owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL"
        )
    if "connection_mode" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE devices ADD COLUMN connection_mode VARCHAR(32) NOT NULL DEFAULT 'server_local'"
        )
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_devices_client_id ON devices(client_id)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_devices_owner_id ON devices(owner_id)")


LOCAL_MIGRATIONS[27] = _add_device_client_ownership_columns


def _add_query_plan_indexes(connection: Connection) -> None:
    for statement in (
        "CREATE INDEX IF NOT EXISTS ix_suite_runs_created_at ON suite_runs(created_at)",
        "CREATE INDEX IF NOT EXISTS ix_test_runs_created_at ON test_runs(created_at)",
        "CREATE INDEX IF NOT EXISTS ix_test_runs_case_id_status_created_at ON test_runs(case_id, status, created_at)",
        "CREATE INDEX IF NOT EXISTS ix_step_results_run_id ON step_results(run_id)",
    ):
        connection.exec_driver_sql(statement)


LOCAL_MIGRATIONS[28] = _add_query_plan_indexes


def _read_version(connection: Connection) -> int:
    return int(connection.exec_driver_sql("PRAGMA user_version").scalar_one())


def _set_version(connection: Connection, version: int) -> None:
    connection.exec_driver_sql(f"PRAGMA user_version={version}")


def _assert_current_schema(connection: Connection) -> None:
    inspector = inspect(connection)
    existing_tables = set(inspector.get_table_names())
    for table in Base.metadata.tables.values():
        if table.name not in existing_tables:
            raise RuntimeError(f"local SQLite schema is missing table {table.name}; restore a matching backup")
        actual_columns = {column["name"] for column in inspector.get_columns(table.name)}
        expected_columns = {column.name for column in table.columns}
        if actual_columns != expected_columns:
            raise RuntimeError(f"local SQLite schema differs at {table.name}; a versioned migration is required")


def ensure_local_schema(engine: Engine) -> int:
    """Create a fresh local database or apply explicit migrations in order.

    SQLite ignores ``PRAGMA foreign_keys=OFF`` inside an active transaction.
    Because table-rebuild migrations (such as v25 ``devices``) run ``DROP TABLE``,
    leaving ``foreign_keys=ON`` would either fail on referencing rows or trigger
    ``ON DELETE CASCADE / SET NULL`` on child tables. Disable ``foreign_keys``
    outside the transaction before applying migrations, verify ``foreign_key_check``
    before commit, and restore ``foreign_keys=ON`` afterwards.
    """
    from app.models.bootstrap import load_all_models

    load_all_models()

    with engine.connect() as connection:
        if connection.dialect.name != "sqlite":
            raise RuntimeError("local schema manager requires SQLite")

        raw_conn = getattr(getattr(connection, "connection", None), "dbapi_connection", None)
        fk_was_on = False
        if raw_conn is not None:
            cursor = raw_conn.cursor()
            try:
                fk_row = cursor.execute("PRAGMA foreign_keys").fetchone()
                fk_was_on = bool(fk_row and int(fk_row[0]))
                ver_row = cursor.execute("PRAGMA user_version").fetchone()
                initial_ver = int(ver_row[0]) if ver_row else 0
                if 0 < initial_ver < CURRENT_LOCAL_SCHEMA_VERSION and fk_was_on:
                    if getattr(raw_conn, "in_transaction", False):
                        raw_conn.commit()
                    cursor.execute("PRAGMA foreign_keys=OFF")
            finally:
                cursor.close()

        try:
            with connection.begin():
                version = _read_version(connection)
                if version > CURRENT_LOCAL_SCHEMA_VERSION:
                    raise RuntimeError("local SQLite database was created by a newer ATP version")

                existing_tables = set(inspect(connection).get_table_names())
                if not existing_tables:
                    Base.metadata.create_all(bind=connection)
                    _create_job_queue(connection)
                    _extend_job_dispatch_identity(connection)
                    _create_run_id_allocator(connection)
                    _extend_run_id_allocator(connection)
                    _create_sync_outbox(connection)
                    _set_version(connection, CURRENT_LOCAL_SCHEMA_VERSION)
                elif version == 0:
                    # Adopt only a complete prototype database. Incomplete databases
                    # stay untouched so the user can restore a prior backup.
                    _assert_current_schema(connection)
                    _create_job_queue(connection)
                    _extend_job_dispatch_identity(connection)
                    _create_run_id_allocator(connection)
                    _extend_run_id_allocator(connection)
                    _create_sync_outbox(connection)
                    _set_version(connection, CURRENT_LOCAL_SCHEMA_VERSION)
                else:
                    migrated = version < CURRENT_LOCAL_SCHEMA_VERSION
                    for next_version in range(version + 1, CURRENT_LOCAL_SCHEMA_VERSION + 1):
                        migration = LOCAL_MIGRATIONS.get(next_version)
                        if migration is None:
                            raise RuntimeError(f"missing local SQLite migration {next_version}")
                        migration(connection)
                        _set_version(connection, next_version)
                    if migrated:
                        fk_issues = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                        if fk_issues:
                            raise RuntimeError(f"local SQLite foreign key check failed: {fk_issues[:3]}")
                _assert_current_schema(connection)
                if "local_jobs" not in inspect(connection).get_table_names():
                    raise RuntimeError("local SQLite job queue is missing")
                if "local_run_ids" not in inspect(connection).get_table_names():
                    raise RuntimeError("local SQLite run ID allocator is missing")
                if "local_sync_outbox" not in inspect(connection).get_table_names():
                    raise RuntimeError("local SQLite sync outbox is missing")
                return _read_version(connection)
        finally:
            if fk_was_on and raw_conn is not None:
                if getattr(raw_conn, "in_transaction", False):
                    raw_conn.rollback()
                cursor = raw_conn.cursor()
                try:
                    cursor.execute("PRAGMA foreign_keys=ON")
                finally:
                    cursor.close()
