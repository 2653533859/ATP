"""套件和计划执行的状态、子任务核对与协作取消。"""

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user, get_project_role
from app.core.database import get_db
from app.models.plan import PlanRun, TestPlan
from app.models.project import Project
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User
from app.models.user_project import ProjectRole, role_satisfies
from app.schemas.group_execution import GroupCancelIn, GroupCancelResult, GroupExecutionState
from app.services.group_execution import GroupKind, execution_state, group_revision, request_cancel

router = APIRouter(tags=["执行状态与恢复"])


async def _load_group(
    db: AsyncSession, user: User, kind: GroupKind, run_id: int, role: ProjectRole
) -> tuple[SuiteRun | PlanRun, int]:
    if kind == "suite":
        run = await db.get(SuiteRun, run_id)
        owner = await db.get(TestSuite, run.suite_id) if run else None
    else:
        run = await db.get(PlanRun, run_id)
        owner = await db.get(TestPlan, run.plan_id) if run else None
    if run is None or owner is None:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    await assert_project_access(db, user, owner.project_id, role)
    return run, owner.project_id


@router.get("/execution-groups/{kind}/{run_id}", response_model=GroupExecutionState)
async def get_group_state(
    kind: GroupKind,
    run_id: int = Path(ge=1),
    limit: int = Query(200, ge=1, le=1000),
    cursor: int | None = Query(None, ge=0),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> GroupExecutionState:
    run, project_id = await _load_group(db, user, kind, run_id, ProjectRole.viewer)
    state = await execution_state(db, kind, run, limit=limit, cursor=cursor, offset=offset)
    if state.can_cancel:
        project = await db.get(Project, project_id)
        role = await get_project_role(db, user, project_id)
        state.can_cancel = (
            project is not None
            and project.status != "archived"
            and role is not None
            and role_satisfies(role, ProjectRole.editor)
        )
    return state


@router.post("/execution-groups/{kind}/{run_id}/cancel", response_model=GroupCancelResult)
async def cancel_execution_group(
    kind: GroupKind,
    data: GroupCancelIn,
    run_id: int = Path(ge=1),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> GroupCancelResult:
    run, _ = await _load_group(db, user, kind, run_id, ProjectRole.editor)
    if data.expected_revision != group_revision(kind, run):
        raise HTTPException(status_code=409, detail="运行身份已变化，请重新查看记录")
    try:
        pending = await request_cancel(db, kind, run)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    await db.commit()
    return GroupCancelResult(requested=True, pending=pending)
