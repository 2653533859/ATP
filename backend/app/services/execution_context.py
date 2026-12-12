"""统一解析执行环境。所有可能写入登录缓存的操作必须在创建运行前完成。"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.environment import Environment
from app.services.variable_loader import load_environment_variables_map, load_global_variables_map


class ExecutionContextError(ValueError):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


@dataclass(frozen=True)
class ExecutionContext:
    environment: str | None
    variables: dict[str, Any] = field(repr=False)


async def build_execution_context(
    db: AsyncSession,
    project_id: int,
    env_id: int | None,
    overrides: dict,
    *,
    auto_login: bool = True,
) -> ExecutionContext:
    auth_vars: dict[str, Any] = {}
    env = None
    if env_id is not None:
        env = await db.get(Environment, env_id)
        if env is None:
            raise ExecutionContextError(404, "环境不存在")
        if env.project_id != project_id:
            raise ExecutionContextError(400, "环境不属于当前项目")

    variables: dict[str, Any] = await load_global_variables_map(db, project_id)
    if env is not None:
        variables.update(await load_environment_variables_map(db, env.id))
        if auto_login and getattr(env, "auth_config", None):
            from app.services.env_auth import resolve_environment_auth_context

            try:
                auth = await resolve_environment_auth_context(db, env, variables)
            except ValueError as exc:
                raise ExecutionContextError(400, "环境自动登录配置无效") from exc
            except Exception as exc:
                raise ExecutionContextError(502, "环境自动登录失败") from exc
            variables.update(auth.variables)
            if auth.headers:
                auth_vars["_env_auth_headers"] = auth.headers
            if auth.cookies:
                auth_vars["_env_auth_cookies"] = auth.cookies
    return ExecutionContext(env.name if env else None, {**variables, **overrides, **auth_vars})
