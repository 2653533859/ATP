"""Persist explicit suite and plan cancellations separately from execution errors."""

from alembic import op
import sqlalchemy as sa

revision: str = "20261228_0105"
down_revision: str | None = "20261227_0104"
branch_labels: str | None = None
depends_on: str | None = None

_QUEUED = "用户取消了排队执行；未继续启动子任务"
_GROUPS = (
    ("suite", "case_run_ids", "套件", "套件已请求停止或执行归属无法确认；已启动子任务/批次已结束，后续用例未继续执行"),
    ("plan", "suite_run_ids", "计划", "计划已请求停止或执行归属无法确认；当前批次已结束，后续套件未继续执行"),
)


def _restore_cancellations(kind: str, child_column: str, label: str, old_message: str) -> None:
    # 取消请求与实际失败可能同时出现。只恢复旧编排器明确写入且没有失败证据的记录。
    bind = op.get_bind()
    message = f"用户取消了{label}执行"
    candidates = sa.text(f"""
        SELECT r.id, r.identity_token, r.error_message, r.result_summary, r.{child_column} AS children
        FROM {kind}_runs r
        WHERE r.status = 'error' AND r.cancel_requested_at IS NOT NULL
          AND r.error_message IN (:queued, :old_message, :message)
          AND NOT EXISTS (
            SELECT 1 FROM execution_run_leases l
            WHERE l.task_type = :kind AND l.run_id = r.id AND l.run_identity = r.identity_token
              AND l.status <> 'released'
          )
    """).columns(result_summary=sa.JSON, children=sa.JSON)
    rows = bind.execute(candidates, dict(queued=_QUEUED, old_message=old_message, message=message, kind=kind))
    for row in rows.mappings():
        summary, children = row["result_summary"], row["children"]
        if not isinstance(summary, dict) or not isinstance(children, list):
            continue
        fixtures = summary.get("fixtures") or {}
        if (
            summary.get("failed")
            or summary.get("error")
            or not isinstance(fixtures, dict)
            or fixtures.get("status") == "failed"
        ):
            continue
        if any(not isinstance(child, dict) or child.get("status") not in {"passed", "skipped"} for child in children):
            continue
        if row["error_message"] == old_message and (not children or summary.get("total") != len(children)):
            continue
        bind.execute(
            sa.text(f"""
                UPDATE {kind}_runs SET status = 'cancelled', error_message = :message
                WHERE id = :id AND identity_token = :identity AND status = 'error' AND error_message = :original
            """),
            dict(
                id=row["id"],
                identity=row["identity_token"],
                original=row["error_message"],
                message=_QUEUED if row["error_message"] == _QUEUED else message,
            ),
        )


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # PostgreSQL 要求提交新增枚举值后，后续 UPDATE 才能使用该值。
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE suiterunstatus ADD VALUE IF NOT EXISTS 'cancelled'")
            op.execute("ALTER TYPE planrunstatus ADD VALUE IF NOT EXISTS 'cancelled'")
    for group in _GROUPS:
        _restore_cancellations(*group)
    op.add_column("test_runs", sa.Column("suite_cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    # 回滚为旧客户端可读的终态。保留枚举值，避免重建依赖它们的列。
    op.execute("UPDATE suite_runs SET status = 'error' WHERE status = 'cancelled'")
    op.execute("UPDATE plan_runs SET status = 'error' WHERE status = 'cancelled'")
    op.drop_column("test_runs", "suite_cancel_requested")
