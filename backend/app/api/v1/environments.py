from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.environment import Environment, EnvVariable
from app.models.user_project import ProjectRole
from app.schemas.environment import (
    EnvAuthCacheStatusOut,
    EnvAuthRefreshOut,
    EnvironmentCreate,
    EnvironmentUpdate,
    EnvironmentOut,
    EnvVariableBatchSave,
    EnvVariableOut,
)
from app.api.deps import assert_project_access, get_current_user
from app.core.encryption import encrypt
from app.services.env_auth import (
    clear_environment_auth_cache,
    get_auth_cache_status,
    mask_auth_config,
    merge_masked_auth_config,
    resolve_environment_auth_context,
)
from app.services.variable_loader import load_environment_variables_map, load_global_variables_map

router = APIRouter(tags=["环境管理"])


def _serialize_environment(env: Environment) -> EnvironmentOut:
    status_dict = get_auth_cache_status(env)
    return EnvironmentOut(
        id=env.id,
        name=env.name,
        description=env.description,
        base_url=getattr(env, "base_url", None),
        web_base_url=getattr(env, "web_base_url", None),
        auth_config=mask_auth_config(getattr(env, "auth_config", None)),
        auth_cache_status=EnvAuthCacheStatusOut(**status_dict),
        project_id=env.project_id,
        created_at=env.created_at,
        updated_at=env.updated_at,
    )


@router.get("/environments", response_model=list[EnvironmentOut])
async def list_environments(
    project_id: int = Query(..., description="项目 ID"),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await assert_project_access(db, user, project_id, ProjectRole.viewer)
    result = await db.execute(
        select(Environment).where(Environment.project_id == project_id).order_by(Environment.created_at.desc())
    )
    return [_serialize_environment(env) for env in result.scalars().all()]


@router.post("/environments", response_model=EnvironmentOut, status_code=status.HTTP_201_CREATED)
async def create_environment(
    body: EnvironmentCreate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await assert_project_access(db, user, body.project_id, ProjectRole.editor)
    env = Environment(**body.model_dump())
    db.add(env)
    await db.commit()
    await db.refresh(env)
    return _serialize_environment(env)


@router.patch("/environments/{env_id}", response_model=EnvironmentOut)
async def update_environment(
    env_id: int,
    body: EnvironmentUpdate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    await assert_project_access(db, user, env.project_id, ProjectRole.editor)
    updates = body.model_dump(exclude_unset=True)
    cache_invalidate_fields = {"base_url", "auth_config"}
    should_clear_cache = any(k in updates for k in cache_invalidate_fields)
    for k, v in updates.items():
        if v is None and k == "name":
            continue
        if k == "auth_config":
            v = merge_masked_auth_config(v, getattr(env, "auth_config", None))
        setattr(env, k, v)
    if should_clear_cache:
        env.auth_cache_encrypted = None
        env.auth_cache_updated_at = None
    await db.commit()
    await db.refresh(env)
    return _serialize_environment(env)


@router.post("/environments/{env_id}/auth/refresh", response_model=EnvAuthRefreshOut)
async def refresh_environment_auth(
    env_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    await assert_project_access(db, user, env.project_id, ProjectRole.editor)
    cfg = getattr(env, "auth_config", None) or {}
    if not cfg.get("enabled"):
        raise HTTPException(status_code=400, detail="请先开启并保存环境自动登录配置")

    global_vars = await load_global_variables_map(db, env.project_id)
    env_vars = await load_environment_variables_map(db, env.id)
    try:
        ctx = await resolve_environment_auth_context(
            db,
            env,
            {**global_vars, **env_vars},
            force_refresh=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"环境自动登录执行失败: {exc}") from exc

    status_dict = get_auth_cache_status(env)
    return EnvAuthRefreshOut(**status_dict, status_code=ctx.status_code, refreshed=True)


@router.delete("/environments/{env_id}/auth/cache", status_code=status.HTTP_204_NO_CONTENT)
async def delete_environment_auth_cache(
    env_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    await assert_project_access(db, user, env.project_id, ProjectRole.editor)
    await clear_environment_auth_cache(db, env)


@router.delete("/environments/{env_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_environment(
    env_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    await assert_project_access(db, user, env.project_id, ProjectRole.editor)
    await db.delete(env)
    await db.commit()


@router.get("/environments/{env_id}/variables", response_model=list[EnvVariableOut])
async def get_variables(
    env_id: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    await assert_project_access(db, user, env.project_id, ProjectRole.viewer)
    result = await db.execute(select(EnvVariable).where(EnvVariable.env_id == env_id))
    variables = result.scalars().all()
    return [_mask_variable(v) for v in variables]


@router.put("/environments/{env_id}/variables", response_model=list[EnvVariableOut])
async def save_variables(
    env_id: int,
    body: EnvVariableBatchSave,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    env = await db.get(Environment, env_id)
    if not env:
        raise HTTPException(status_code=404, detail="环境不存在")
    await assert_project_access(db, user, env.project_id, ProjectRole.editor)

    # Bulk delete existing variables
    await db.execute(delete(EnvVariable).where(EnvVariable.env_id == env_id))

    # Insert new variables
    new_vars = []
    for item in body.variables:
        data = item.model_dump()
        if data.get("is_secret") and data.get("value"):
            data["value"] = encrypt(data["value"])
        var = EnvVariable(env_id=env_id, **data)
        db.add(var)
        new_vars.append(var)

    await db.commit()
    for var in new_vars:
        await db.refresh(var)

    return [_mask_variable(v) for v in new_vars]


def _mask_variable(var: EnvVariable) -> EnvVariableOut:
    return EnvVariableOut(
        id=var.id,
        key=var.key,
        value="******" if var.is_secret else var.value,
        is_secret=var.is_secret,
    )
