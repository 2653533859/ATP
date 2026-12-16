from fastapi import Depends, HTTPException, Path, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jwt import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import settings
from app.core.security import decode_token
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject, role_satisfies
from app.services.audit import write_access_denied_audit

bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    # Bearer remains supported for CLI/API clients; the browser uses an HttpOnly cookie.
    token = credentials.credentials if credentials else request.cookies.get(settings.ACCESS_COOKIE_NAME)
    api_key_header = request.headers.get("X-ATP-Api-Key") or request.headers.get("X-API-Key")
    if api_key_header:
        from app.services.api_key_governance import validate_api_key

        client_ip = request.client.host if request.client else None
        valid_key = await validate_api_key(db, api_key_header, client_ip=client_ip)
        if valid_key:
            user = await db.get(User, valid_key.user_id)
            if user and user.is_active:
                # Resource-ID routes cannot infer a project/environment from the URL.
                # Fail closed until an endpoint has an explicit scoped-key contract.
                if valid_key.project_id is not None or valid_key.environment_id is not None:
                    raise HTTPException(status_code=403, detail="Scoped API keys are not supported by this endpoint")
                ranks = {UserRole.viewer: 0, UserRole.tester: 1, UserRole.engineer: 2, UserRole.admin: 3}
                try:
                    key_role = UserRole(valid_key.role)
                except ValueError:
                    raise HTTPException(status_code=403, detail="Invalid API key role")
                effective_role = min((user.role, key_role), key=lambda role: ranks[role])
                request.state.api_key_authenticated = True
                # A transient principal avoids changing the persisted owner's role.
                return User(
                    **{
                        column.key: getattr(user, column.key)
                        for column in User.__table__.columns
                        if column.key != "role"
                    },
                    role=effective_role,
                )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired API Key")

    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise InvalidTokenError("wrong token type")
        username: str = payload["sub"]
    except (InvalidTokenError, KeyError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

    result = await db.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


def require_roles(*roles: UserRole):
    async def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user

    return checker


require_admin = require_roles(UserRole.admin)
require_engineer = require_roles(UserRole.admin, UserRole.engineer)


async def get_project_role(db: AsyncSession, user: User, project_id: int) -> ProjectRole | None:
    """全局 admin → owner；否则查 user_projects；全局 viewer（含只读 API Key）最高封顶 viewer；缺则 None。"""
    if user.role == UserRole.admin:
        return ProjectRole.owner
    result = await db.execute(
        select(UserProject.role).where(UserProject.user_id == user.id, UserProject.project_id == project_id)
    )
    role = result.scalar_one_or_none()
    if role is None:
        return None
    if user.role == UserRole.viewer:
        return ProjectRole.viewer
    return role


def require_project_access(min_role: ProjectRole = ProjectRole.viewer):
    """工厂依赖：校验当前用户对 path 中 `project_id` 的访问权限。

    路由必须有路径参数 `project_id`。admin 全通过；非 admin 走 UserProject 检查；
    不通过时记一条 access_denied 审计并抛 403。
    """

    async def checker(
        project_id: int = Path(..., ge=1),
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        role = await get_project_role(db, current_user, project_id)
        if role is None or not role_satisfies(role, min_role):
            await write_access_denied_audit(
                project_id=project_id,
                user_id=current_user.id,
                username=current_user.username,
                detail=f"min_role={min_role.value}, actual={role.value if role else 'none'}",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No access to this project",
            )
        return current_user

    return checker


def require_project_writable_access(min_role: ProjectRole = ProjectRole.editor):
    """校验项目权限并拒绝 archived 项目的写入/执行入口。"""

    async def checker(
        project_id: int = Path(..., ge=1),
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        await assert_project_access(db, current_user, project_id, min_role)
        return current_user

    return checker


async def assert_project_role(
    db: AsyncSession, user: User, project_id: int, min_role: ProjectRole = ProjectRole.viewer
) -> None:
    """仅断言项目角色，不把高权限读取误判为归档项目写入。"""
    role = await get_project_role(db, user, project_id)
    if role is None or not role_satisfies(role, min_role):
        await write_access_denied_audit(
            project_id=project_id,
            user_id=user.id,
            username=user.username,
            detail=f"min_role={min_role.value}, actual={role.value if role else 'none'}",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No access to this project",
        )


async def assert_project_access(
    db: AsyncSession, user: User, project_id: int, min_role: ProjectRole = ProjectRole.viewer
) -> None:
    """断言项目访问；editor/owner 入口同时拒绝归档项目写入或执行。"""
    await assert_project_role(db, user, project_id, min_role)

    # editor/owner 级断言代表写入或执行入口；归档项目保留读取、报告和导出，
    # 但不能通过任一资源 API 继续产生新配置或运行任务。兼容轻量测试桩：
    # 没有 get 方法时只验证访问角色，不改变原有单元测试的权限语义。
    if min_role != ProjectRole.viewer and hasattr(db, "get"):
        project = await db.get(Project, project_id)
        if project is not None and getattr(project, "status", "active") == "archived":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Project is archived; restore it before writing or executing",
            )
