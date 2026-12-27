"""Project visibility filters shared by authenticated resource queries."""

from sqlalchemy import select
from sqlalchemy.sql import Select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject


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


def visible_project_ids(user: User) -> Select:
    if getattr(user, "role", None) == UserRole.admin:
        return select(Project.id)
    return select(UserProject.project_id).where(UserProject.user_id == getattr(user, "id", 0))


def scope_to_visible_projects(stmt: Select, project_column, user: User, project_id: int | None = None) -> Select:
    scoped = stmt.where(project_column.in_(visible_project_ids(user)))
    if project_id is not None:
        return scoped.where(project_column == project_id)
    return scoped
