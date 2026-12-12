"""执行上下文错误到 HTTP 状态的映射。"""

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.execution_context import ExecutionContext, ExecutionContextError, build_execution_context


async def request_execution_context(
    db: AsyncSession, project_id: int, env_id: int | None, overrides: dict, *, auto_login: bool = True
) -> ExecutionContext:
    try:
        return await build_execution_context(db, project_id, env_id, overrides, auto_login=auto_login)
    except ExecutionContextError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
