"""Cooperative group stop checks for suite and plan execution."""

from typing import Any, Literal

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus, TestRun
from app.models.suite import SuiteRun


async def record_suite_stop_request(db: AsyncSession, suite: SuiteRun, child: TestRun) -> bool:
    """仅在父子身份仍有效且父级确有取消请求时，记录由套件转发的停止。"""
    if not child.identity_token or not suite.identity_token:
        return False
    requested = select(SuiteRun.id).where(
        SuiteRun.id == suite.id,
        SuiteRun.identity_token == suite.identity_token,
        SuiteRun.status == "running",
        SuiteRun.cancel_requested_at.is_not(None),
    )
    result = await db.execute(
        update(TestRun)
        .where(
            TestRun.id == child.id,
            TestRun.identity_token == child.identity_token,
            TestRun.status.in_([RunStatus.pending, RunStatus.running]),
            requested.exists(),
        )
        .values(suite_cancel_requested=True)
        .execution_options(synchronize_session=False)
    )
    # 单独提交来源，避免子 Worker 先完成时短暂出现失败待办。
    await db.commit()
    return getattr(result, "rowcount", 0) == 1


async def group_completion_state(
    db: AsyncSession, run: Any, stopped: bool
) -> Literal["complete", "cancelled", "unverified", "superseded"]:
    """停止信号也可能来自归属失效。收尾时和取消接口串行，核对同一条运行的真实请求。"""
    if isinstance(db, AsyncSession) and run in db:
        model = type(run)
        current = await db.scalar(
            select(model)
            .where(model.id == run.id, model.identity_token == run.identity_token)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if current is None or current.status not in {"pending", "running"}:
            # 编号已复用或租约恢复已写入终态，旧执行者不能再覆盖。
            return "superseded"
    if getattr(run, "cancel_requested_at", None) is not None:
        return "cancelled"
    return "unverified" if stopped else "complete"


def is_group_cancelled(kind: str, run_id: int, identity: str | None = None) -> bool:
    if kind not in {"suite", "plan"}:
        raise ValueError("unsupported execution group")
    from app.core.database import sync_engine

    with sync_engine.connect() as connection:
        table = "suite_runs" if kind == "suite" else "plan_runs"
        row = connection.execute(
            text(f"SELECT identity_token, cancel_requested_at, status FROM {table} WHERE id=:id"), {"id": run_id}
        ).first()
        if row is None or (identity is not None and row[0] != identity):
            return True
        if row[1] is not None or row[2] not in {"pending", "running"}:
            return True
        return False
