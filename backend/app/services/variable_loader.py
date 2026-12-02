"""全局与项目级环境变量加载辅助。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import decrypt, decrypt_env_vars
from app.models.environment import Environment, EnvVariable
from app.models.global_variable import GlobalVariable, ScopeType


async def load_global_variables_map(db: AsyncSession, project_id: int | None) -> dict[str, str]:
    """加载生效的全局变量：全局作用域 < 当前项目作用域。"""
    if project_id is not None:
        stmt = select(GlobalVariable).where(
            or_(
                GlobalVariable.scope_type == ScopeType.global_scope,
                and_(
                    GlobalVariable.scope_type == ScopeType.project,
                    GlobalVariable.project_id == project_id,
                ),
            )
        )
    else:
        stmt = select(GlobalVariable).where(GlobalVariable.scope_type == ScopeType.global_scope)

    execute_fn = getattr(db, "execute", None)
    if not callable(execute_fn):
        return {}
    result = await execute_fn(stmt)
    scalars_fn = getattr(result, "scalars", None)
    if not callable(scalars_fn):
        return {}
    rows = scalars_fn().all()

    global_vars: dict[str, str] = {}
    project_vars: dict[str, str] = {}
    for row in rows:
        key = getattr(row, "key", None)
        if not isinstance(key, str) or not key:
            continue
        raw_val = getattr(row, "value_encrypted", "")
        try:
            plain = decrypt(raw_val)
        except Exception:
            plain = str(raw_val or "")
        if getattr(row, "scope_type", None) == ScopeType.project:
            project_vars[key] = plain
        else:
            global_vars[key] = plain
    return {**global_vars, **project_vars}


async def load_environment_variables_map(db: AsyncSession, env_id: int) -> dict[str, str]:
    """加载并解密指定环境下的环境变量映射，并补充 base_url / web_base_url 默认值。"""
    execute_fn = getattr(db, "execute", None)
    if not callable(execute_fn):
        return {}
    result = await execute_fn(select(EnvVariable).where(EnvVariable.env_id == env_id))
    scalars_fn = getattr(result, "scalars", None)
    if not callable(scalars_fn):
        return {}
    vars_map = decrypt_env_vars(scalars_fn().all())

    get_fn = getattr(db, "get", None)
    if callable(get_fn):
        env = await get_fn(Environment, env_id)
        if env is not None:
            api_base = str(getattr(env, "base_url", None) or "").strip().rstrip("/")
            web_base = str(getattr(env, "web_base_url", None) or "").strip().rstrip("/") or api_base
            if api_base:
                vars_map.setdefault("base_url", api_base)
                vars_map.setdefault("BASE_URL", api_base)
            if web_base:
                vars_map.setdefault("web_base_url", web_base)
                vars_map.setdefault("WEB_BASE_URL", web_base)
    return vars_map
