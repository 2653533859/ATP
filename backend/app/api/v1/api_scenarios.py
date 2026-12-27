"""独立接口自动化场景编排存储与管理 API。

与普通单接口「用例管理库」(/api/v1/cases) 完全解耦，独立存储于自动化场景库中。
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user
from app.core.database import get_db
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, UserProject
from app.models.case import CaseType, TestCase
from app.models.project import Module
from app.services import api_scenario_store as store
from app.services.spec_sync import case_request_fingerprint

from app.services.workflow_dag_engine import (
    WorkflowDagError,
    execute_workflow_dag,
    validate_and_toposort_workflow,
)
from app.services.workflow_dataflow_validator import (
    WorkflowDataflowError,
    validate_workflow_dataflow_topology,
)
from app.services.workflow_debugger import (
    WorkflowDebuggerError,
    create_debug_session,
    get_debug_session,
    resume_debug_session,
    step_debug_session,
    stop_debug_session,
)
from app.services.api_debug_session import (
    ApiDebugSessionError,
    DebugExecuteMode,
    PrecheckMode,
    create_api_debug_session,
    delete_api_debug_session,
    execute_api_debug_session,
    get_api_debug_session,
    precheck_api_scenario_steps,
    recheck_api_debug_assertions,
)
from app.services.api_scenario_sync import (
    SyncChoice,
    apply_step_sync,
    build_case_sync_metadata,
    compute_overridden_fields,
    compute_step_sync_diff,
    extract_case_request_snapshot,
)
from app.services.variable_loader import load_environment_variables_map, load_global_variables_map
from app.models.environment import Environment

router = APIRouter(
    prefix="/api-scenarios",
    tags=["接口自动化场景"],
    dependencies=[Depends(get_current_user)],
)


class ApiScenarioSaveIn(BaseModel):
    project_id: int
    module_id: int | None = None
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    env_id: int | None = None
    version: int | None = Field(default=None, ge=1)
    steps: list[dict[str, Any]] = Field(default_factory=list)


class ApiScenarioRunRecordIn(BaseModel):
    status: str = Field(default="passed", min_length=1, max_length=32)
    duration_ms: int = Field(default=0, ge=0, le=2_147_483_647)
    version: int | None = Field(default=None, ge=1)


def _source_case_id(step: dict[str, Any]) -> int | None:
    value = step.get("sourceCaseId")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


async def _bind_source_cases(
    db: AsyncSession, project_id: int, steps: list[dict[str, Any]], *, preserve_existing: bool = False
) -> list[dict[str, Any]]:
    source_ids = {sid for step in steps if (sid := _source_case_id(step)) is not None}
    if not source_ids:
        return steps
    result = await db.execute(
        select(TestCase)
        .join(Module, TestCase.module_id == Module.id)
        .where(Module.project_id == project_id, TestCase.case_type == CaseType.api, TestCase.id.in_(source_ids))
    )
    sources = {case.id: case for case in result.scalars().all()}
    bound_steps = []
    for step in steps:
        bound = dict(step)
        source_id = _source_case_id(step)
        source = sources.get(source_id) if source_id is not None else None
        fingerprint = step.get("sourceCaseFingerprint")
        if source is None:
            bound.pop("sourceCaseFingerprint", None)
            bound.pop("sourceSnapshot", None)
            bound.pop("overriddenFields", None)
        elif not preserve_existing or not (isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint)):
            snap = extract_case_request_snapshot(source)
            bound["sourceCaseFingerprint"] = case_request_fingerprint(source)
            bound["sourceSnapshot"] = snap
            bound["overriddenFields"] = compute_overridden_fields(bound, snap)
        elif isinstance(step.get("sourceSnapshot"), dict):
            bound["overriddenFields"] = compute_overridden_fields(bound, step.get("sourceSnapshot"))
        bound_steps.append(bound)
    return bound_steps


@router.get("")
async def list_api_scenarios(
    project_id: int | None = Query(default=None),
    module_id: int | None = Query(default=None),
    keyword: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if project_id is not None:
        await assert_project_access(db, current_user, project_id, ProjectRole.viewer)
    elif current_user.role != UserRole.admin:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="project_id is required")

    items = await store.read_project_scenarios_snapshot(db, project_id, module_id)
    if keyword and keyword.strip():
        kw = keyword.strip().lower()
        items = [
            s for s in items if kw in str(s.get("name", "")).lower() or kw in str(s.get("scenario_code", "")).lower()
        ]
    # Batch-compute stale_step_count for all referenced source cases (no N+1)
    source_ids = {sid for item in items for step in item["steps"] if (sid := _source_case_id(step)) is not None}
    latest_by_id: dict[tuple[int, int], tuple[dict[str, Any], str]] = {}
    if source_ids:
        res = await db.execute(
            select(TestCase, Module.project_id)
            .join(Module, TestCase.module_id == Module.id)
            .where(TestCase.id.in_(source_ids), TestCase.case_type == CaseType.api)
        )
        for c, owner in res:
            latest_by_id[(owner, c.id)] = build_case_sync_metadata(c)
    enriched: list[dict[str, Any]] = []
    for s in items:
        stale_count = 0
        conflict_count = 0
        for step in s.get("steps") or []:
            if not isinstance(step, dict):
                continue
            sid = _source_case_id(step)
            if sid is not None and (s["project_id"], sid) in latest_by_id:
                snap, fp = latest_by_id[(s["project_id"], sid)]
                diff = compute_step_sync_diff(step, snap, fp)
                if diff["sync_status"] == "stale_auto_syncable":
                    stale_count += 1
                elif diff["sync_status"] == "conflict":
                    stale_count += 1
                    conflict_count += 1
        enriched.append(
            {
                **s,
                "version": int(s.get("version") or 1),
                "stale_step_count": stale_count,
                "conflict_step_count": conflict_count,
            }
        )
    return enriched


@router.get("/{scenario_id}")
async def get_api_scenario(
    scenario_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    found = await store.get_scenario(db, scenario_id)
    await assert_project_access(db, current_user, found["project_id"], ProjectRole.viewer)
    return found


async def _definition_fields(db: AsyncSession, body: ApiScenarioSaveIn, *, updating: bool = False) -> dict[str, Any]:
    await store.validate_references(db, body.project_id, body.module_id, body.env_id)
    issues = precheck_api_scenario_steps(body.steps, mode="save")
    if issues:
        raise HTTPException(status_code=422, detail=issues[0]["message"])
    steps = await _bind_source_cases(db, body.project_id, body.steps, preserve_existing=updating)
    return {
        "project_id": body.project_id,
        "module_id": body.module_id,
        "env_id": body.env_id,
        "name": body.name.strip(),
        "description": body.description.strip(),
        "steps": steps,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_api_scenario(
    body: ApiScenarioSaveIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    record = await store.create_scenario(db, await _definition_fields(db, body))
    await db.commit()
    return record


@router.put("/{scenario_id}")
async def update_api_scenario(
    scenario_id: int,
    body: ApiScenarioSaveIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    old = await store.get_scenario(db, scenario_id)
    if old["project_id"] != body.project_id:
        await assert_project_access(db, current_user, old["project_id"], ProjectRole.editor)
    fields = await _definition_fields(db, body, updating=True)
    # 无版本号的历史草稿最多只能修改初始版本，不能以当前版本代替客户端的预期版本。
    updated = await store.update_definition(db, scenario_id, old["project_id"], body.version or 1, fields)
    await db.commit()
    return updated


@router.post("/{scenario_id}/record-run")
async def record_api_scenario_run(
    scenario_id: int,
    body: ApiScenarioRunRecordIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target = await store.get_scenario(db, scenario_id)
    await assert_project_access(db, current_user, target["project_id"], ProjectRole.editor)
    updated = await store.record_run(
        db, scenario_id, target["project_id"], body.version or 1, body.status, body.duration_ms
    )
    await db.commit()
    return updated


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_scenario(
    scenario_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    version: Annotated[int | None, Query(ge=1)] = None,
):
    target = await store.get_scenario(db, scenario_id)
    await assert_project_access(db, current_user, target["project_id"], ProjectRole.editor)
    await store.delete_scenario(db, scenario_id, target["project_id"], version or target["version"])
    await db.commit()
    return None


class WorkflowDagValidateIn(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)


class WorkflowDagExecuteIn(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    initial_context: dict[str, Any] = Field(default_factory=dict)
    failure_strategy: str = "stop"


async def _require_workflow_editor(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """工作流 DAG 执行与调试至少要求是系统管理员或任一项目的 editor（拦截全站只读 viewer）。"""
    if getattr(current_user, "role", None) == UserRole.admin:
        return current_user
    membership = (
        (
            await db.execute(
                select(UserProject).where(
                    UserProject.user_id == current_user.id,
                    UserProject.role.in_([ProjectRole.owner, ProjectRole.editor]),
                )
            )
        )
        .scalars()
        .first()
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要项目编辑者（editor）及以上权限才能执行或调试工作流",
        )
    return current_user


def _workflow_actor(user: User) -> tuple[int | None, bool]:
    return getattr(user, "id", None), getattr(user, "role", None) == UserRole.admin


@router.post("/validate-dag")
async def validate_workflow_dag_endpoint(
    body: WorkflowDagValidateIn,
    _user: User = Depends(get_current_user),
):
    """校验混合工作流流程图的依赖合法性与拓扑结构，检测环路依赖并输出执行顺序。"""
    try:
        sorted_nodes = validate_and_toposort_workflow(body.nodes)
        return {
            "valid": True,
            "total_nodes": len(sorted_nodes),
            "execution_order": [str(n.get("id")) for n in sorted_nodes],
            "sorted_nodes": sorted_nodes,
        }
    except WorkflowDagError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/execute-dag")
async def execute_workflow_dag_endpoint(
    body: WorkflowDagExecuteIn,
    _user: User = Depends(_require_workflow_editor),
):
    """执行多协议混合工作流有向无环图（DAG），支持 HTTP -> SQL -> Redis -> 移动端节点调度。"""
    try:
        return await execute_workflow_dag(
            {"nodes": body.nodes},
            initial_context=body.initial_context,
            failure_strategy=body.failure_strategy,
        )
    except (WorkflowDagError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class WorkflowDataflowValidateIn(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    initial_context: dict[str, Any] = Field(default_factory=dict)
    strict: bool = False


@router.post("/validate-dataflow")
async def validate_workflow_dataflow_endpoint(
    body: WorkflowDataflowValidateIn,
    _user: User = Depends(get_current_user),
):
    """静态校验工作流节点间上下文变量双向数据流拓扑，检测未声明变量与逆向引用。"""
    try:
        return validate_workflow_dataflow_topology(
            body.nodes,
            initial_context=body.initial_context,
            strict=body.strict,
        )
    except (WorkflowDataflowError, WorkflowDagError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class WorkflowDebugStartIn(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    breakpoints: list[str] = Field(default_factory=list)
    initial_context: dict[str, Any] = Field(default_factory=dict)
    watchers: list[str] = Field(default_factory=list)


@router.post("/debug/start")
async def start_workflow_debug_endpoint(
    body: WorkflowDebugStartIn,
    _user: User = Depends(_require_workflow_editor),
):
    """启动工作流画布断点调试会话，在入口处暂停并初始化变量观察器。"""
    owner_id, _ = _workflow_actor(_user)
    try:
        kwargs: dict[str, Any] = {
            "breakpoints": body.breakpoints,
            "initial_context": body.initial_context,
            "watchers": body.watchers,
        }
        if owner_id is not None:
            kwargs["owner_id"] = owner_id
        return create_debug_session({"nodes": body.nodes}, **kwargs)
    except (WorkflowDebuggerError, WorkflowDagError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/debug/{session_id}/step")
async def step_workflow_debug_endpoint(
    session_id: str,
    _user: User = Depends(_require_workflow_editor),
):
    """单步步过（Step Over）执行当前节点，并在下一个节点前暂停，返回最新的变量差分快照。"""
    actor_id, is_admin = _workflow_actor(_user)
    try:
        kwargs: dict[str, Any] = {}
        if actor_id is not None or is_admin:
            kwargs = {"actor_id": actor_id, "is_admin": is_admin}
        return await step_debug_session(session_id, **kwargs)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except WorkflowDebuggerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/debug/{session_id}/resume")
async def resume_workflow_debug_endpoint(
    session_id: str,
    _user: User = Depends(_require_workflow_editor),
):
    """继续执行（Resume）调试会话，直到命中下一个断点或执行完毕。"""
    actor_id, is_admin = _workflow_actor(_user)
    try:
        kwargs: dict[str, Any] = {}
        if actor_id is not None or is_admin:
            kwargs = {"actor_id": actor_id, "is_admin": is_admin}
        return await resume_debug_session(session_id, **kwargs)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except WorkflowDebuggerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/debug/{session_id}")
async def get_workflow_debug_endpoint(
    session_id: str,
    _user: User = Depends(_require_workflow_editor),
):
    """获取指定调试会话当前运行状态、上下文变量快照与变量观察器数据。"""
    actor_id, is_admin = _workflow_actor(_user)
    try:
        kwargs: dict[str, Any] = {}
        if actor_id is not None or is_admin:
            kwargs = {"actor_id": actor_id, "is_admin": is_admin}
        return get_debug_session(session_id, **kwargs)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except WorkflowDebuggerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/debug/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def stop_workflow_debug_endpoint(
    session_id: str,
    _user: User = Depends(_require_workflow_editor),
):
    """终止并释放工作流调试会话。"""
    actor_id, is_admin = _workflow_actor(_user)
    try:
        kwargs: dict[str, Any] = {}
        if actor_id is not None or is_admin:
            kwargs = {"actor_id": actor_id, "is_admin": is_admin}
        stopped = stop_debug_session(session_id, **kwargs)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not stopped:
        raise HTTPException(status_code=404, detail="调试会话不存在或已释放")
    return None


class ApiScenarioPrecheckIn(BaseModel):
    project_id: int
    env_id: int | None = None
    mode: PrecheckMode = "run"
    target_step_uid: str | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    extra_vars: dict[str, Any] = Field(default_factory=dict)


class ApiDebugSessionCreateIn(BaseModel):
    project_id: int
    editor_id: str = "default"
    env_id: int | None = None


class ApiDebugSessionExecuteIn(BaseModel):
    steps: list[dict[str, Any]] = Field(default_factory=list)
    target_step_uid: str | None = None
    mode: DebugExecuteMode = "single"
    extra_vars: dict[str, Any] = Field(default_factory=dict)


class ApiDebugSessionRecheckIn(BaseModel):
    steps: list[dict[str, Any]] = Field(default_factory=list)
    target_step_uid: str
    extra_vars: dict[str, Any] = Field(default_factory=dict)


async def _load_scenario_env_vars(
    db: AsyncSession,
    project_id: int,
    env_id: int | None,
    extra_vars: dict[str, Any] | None = None,
    *,
    include_auth: bool = False,
) -> dict[str, Any]:
    merged: dict[str, Any] = await load_global_variables_map(db, project_id)
    if env_id is not None:
        env = await db.get(Environment, env_id)
        if env is not None and env.project_id == project_id:
            if getattr(env, "base_url", None):
                merged.setdefault("base_url", env.base_url)
            env_vars = await load_environment_variables_map(db, env_id)
            merged.update(env_vars)
            if include_auth:
                from app.services.env_auth import resolve_environment_auth_context

                auth_ctx = await resolve_environment_auth_context(
                    db,
                    env,
                    {str(k): str(v) for k, v in merged.items()},
                )
                if auth_ctx.variables:
                    merged.update(auth_ctx.variables)
                if auth_ctx.headers:
                    merged["_env_auth_headers"] = dict(auth_ctx.headers)
                if auth_ctx.cookies:
                    merged["_env_auth_cookies"] = dict(auth_ctx.cookies)
    if extra_vars:
        merged.update(extra_vars)
    return merged


@router.post("/precheck")
async def precheck_api_scenario_endpoint(
    body: ApiScenarioPrecheckIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """三层预检（save / debug / run），返回带步骤与面板定位的结构化问题清单。"""
    await assert_project_access(db, current_user, body.project_id, ProjectRole.viewer)
    env_vars = await _load_scenario_env_vars(db, body.project_id, body.env_id, body.extra_vars)
    issues = precheck_api_scenario_steps(
        body.steps,
        env_vars=env_vars,
        mode=body.mode,
        target_step_uid=body.target_step_uid,
    )
    return {"valid": len(issues) == 0, "mode": body.mode, "issues": issues}


@router.post("/debug-sessions", status_code=status.HTTP_201_CREATED)
async def create_api_debug_session_endpoint(
    body: ApiDebugSessionCreateIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """创建按用户/编辑器/环境隔离的接口调试会话。"""
    await assert_project_access(db, current_user, body.project_id, ProjectRole.editor)
    try:
        sess = create_api_debug_session(
            user_id=current_user.id,
            project_id=body.project_id,
            editor_id=body.editor_id,
            env_id=body.env_id,
        )
    except ApiDebugSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {
        "session_id": sess.session_id,
        "project_id": sess.project_id,
        "editor_id": sess.editor_id,
        "env_id": sess.env_id,
    }


@router.post("/debug-sessions/{session_id}/execute")
async def execute_api_debug_session_endpoint(
    session_id: str,
    body: ApiDebugSessionExecuteIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """在隔离调试会话中执行单步（single）、从头到此步（through）或收集模式（collect）。"""
    try:
        sess = get_api_debug_session(
            session_id,
            user_id=current_user.id,
            is_admin=current_user.role == UserRole.admin,
        )
        await assert_project_access(db, current_user, sess.project_id, ProjectRole.editor)
        env_vars = await _load_scenario_env_vars(db, sess.project_id, sess.env_id, body.extra_vars, include_auth=True)
        return await execute_api_debug_session(
            sess,
            steps=body.steps,
            target_step_uid=body.target_step_uid,
            mode=body.mode,
            env_vars=env_vars,
            db=db,
        )
    except ApiDebugSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/debug-sessions/{session_id}/recheck-assertions")
async def recheck_api_debug_assertions_endpoint(
    session_id: str,
    body: ApiDebugSessionRecheckIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """不发送 HTTP 请求，基于当前会话缓存的真实响应离线重算修改后的断言。"""
    try:
        sess = get_api_debug_session(
            session_id,
            user_id=current_user.id,
            is_admin=current_user.role == UserRole.admin,
        )
        await assert_project_access(db, current_user, sess.project_id, ProjectRole.editor)
        env_vars = await _load_scenario_env_vars(db, sess.project_id, sess.env_id, body.extra_vars, include_auth=True)
        return await recheck_api_debug_assertions(
            sess,
            steps=body.steps,
            target_step_uid=body.target_step_uid,
            env_vars=env_vars,
            db=db,
        )
    except ApiDebugSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.delete("/debug-sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_debug_session_endpoint(
    session_id: str,
    current_user: User = Depends(get_current_user),
):
    """释放接口调试会话缓存。"""
    try:
        delete_api_debug_session(
            session_id,
            user_id=current_user.id,
            is_admin=current_user.role == UserRole.admin,
        )
    except ApiDebugSessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return None


class ScenarioSyncPreviewIn(BaseModel):
    scenario_id: int | None = None
    step_uid: str | None = None
    step: dict[str, Any] | None = None


class ScenarioSyncApplyItemIn(BaseModel):
    scenario_id: int
    scenario_version: int = Field(ge=1)
    step_uid: str
    choices: dict[str, SyncChoice] = Field(default_factory=dict)


class ScenarioSyncApplyIn(BaseModel):
    items: list[ScenarioSyncApplyItemIn] = Field(default_factory=list, max_length=200)


async def _load_source_api_case(
    db: AsyncSession,
    case_id: int,
    user: User,
    min_role: ProjectRole,
) -> tuple[TestCase, int]:
    result = await db.execute(
        select(TestCase, Module.project_id)
        .join(Module, TestCase.module_id == Module.id)
        .where(TestCase.id == case_id, TestCase.case_type == CaseType.api)
    )
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="源 API 用例不存在")
    case_obj, proj_id = row[0], int(row[1])
    await assert_project_access(db, user, proj_id, min_role)
    return case_obj, proj_id


@router.get("/source-cases/{case_id}/usages")
async def get_source_case_scenario_usages(
    case_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查询某条公共 API 用例被哪些场景的哪些步骤引用，以及每步的同步状态与冲突字段。"""
    source_case, proj_id = await _load_source_api_case(db, case_id, current_user, ProjectRole.viewer)
    latest_snapshot, latest_fp = build_case_sync_metadata(source_case)

    scenarios = await store.read_project_scenarios_snapshot(db, proj_id)

    usages: list[dict[str, Any]] = []
    total_steps = 0
    stale_steps = 0
    conflict_steps = 0

    for sc in scenarios:
        matched_steps: list[dict[str, Any]] = []
        for idx, step in enumerate(sc.get("steps") or []):
            if not isinstance(step, dict) or _source_case_id(step) != case_id:
                continue
            total_steps += 1
            diff = compute_step_sync_diff(step, latest_snapshot, latest_fp)
            if diff["sync_status"] == "stale_auto_syncable":
                stale_steps += 1
            elif diff["sync_status"] == "conflict":
                stale_steps += 1
                conflict_steps += 1
            matched_steps.append(
                {
                    "step_uid": str(step.get("uid") or f"step_{idx + 1}"),
                    "step_index": idx,
                    "step_name": str(step.get("name") or f"步骤 {idx + 1}"),
                    "sync_status": diff["sync_status"],
                    "auto_update_fields": [item["field"] for item in diff["auto_updates"]],
                    "conflict_fields": [item["field"] for item in diff["conflicts"]],
                    "overridden_fields": diff["overridden_fields"],
                }
            )
        if matched_steps:
            usages.append(
                {
                    "scenario_id": sc.get("id"),
                    "scenario_code": sc.get("scenario_code"),
                    "scenario_name": sc.get("name"),
                    "scenario_version": int(sc.get("version") or 1),
                    "steps": matched_steps,
                }
            )

    return {
        "case_id": case_id,
        "case_name": source_case.name,
        "latest_fingerprint": latest_fp,
        "total_scenarios": len(usages),
        "total_steps": total_steps,
        "stale_steps": stale_steps,
        "conflict_steps": conflict_steps,
        "scenarios": usages,
    }


@router.post("/source-cases/{case_id}/sync-preview")
async def preview_source_case_sync(
    case_id: int,
    body: ScenarioSyncPreviewIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """预览指定场景步骤与源用例最新模板之间的逐字段差异与冲突，不自动落库。"""
    source_case, proj_id = await _load_source_api_case(db, case_id, current_user, ProjectRole.viewer)
    latest_snapshot, latest_fp = build_case_sync_metadata(source_case)

    target_step = body.step
    if target_step is None:
        if body.scenario_id is None or not body.step_uid:
            raise HTTPException(status_code=422, detail="必须提供 step 或 (scenario_id + step_uid)")
        sc = await store.get_scenario(db, body.scenario_id, proj_id)
        for idx, st in enumerate(sc.get("steps") or []):
            if isinstance(st, dict) and str(st.get("uid") or f"step_{idx + 1}") == body.step_uid:
                target_step = st
                break
        if target_step is None:
            raise HTTPException(status_code=404, detail="目标步骤不存在")

    diff = compute_step_sync_diff(target_step, latest_snapshot, latest_fp)
    return {
        "case_id": case_id,
        "latest_fingerprint": latest_fp,
        **diff,
    }


@router.post("/source-cases/{case_id}/sync-apply")
async def apply_source_case_sync_batch(
    case_id: int,
    body: ScenarioSyncApplyIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """冲突感知批量同步：无冲突步骤一键同步；冲突步骤必须提供逐字段选择；按乐观锁 version 保护。"""
    source_case, proj_id = await _load_source_api_case(db, case_id, current_user, ProjectRole.editor)
    latest_snapshot, latest_fp = build_case_sync_metadata(source_case)

    results: list[dict[str, Any]] = []
    applied = 0
    failed = 0

    scenarios = await store.load_for_sync(db, proj_id, {entry.scenario_id for entry in body.items})
    changes: dict[int, list[dict[str, Any]]] = {}
    for req_item in body.items:
        sc = scenarios.get(req_item.scenario_id)
        if sc is None:
            failed += 1
            results.append(
                {
                    "scenario_id": req_item.scenario_id,
                    "step_uid": req_item.step_uid,
                    "ok": False,
                    "changed": False,
                    "reason": "场景不存在或不属于当前项目",
                }
            )
            continue

        base_ver = sc.version
        if base_ver != req_item.scenario_version:
            failed += 1
            results.append(
                {
                    "scenario_id": req_item.scenario_id,
                    "step_uid": req_item.step_uid,
                    "ok": False,
                    "changed": False,
                    "version": base_ver,
                    "reason": f"场景版本已变更为 v{base_ver}，请刷新后重试",
                }
            )
            continue

        steps_list = list(changes.get(sc.id, sc.steps))
        target_idx = next(
            (
                i
                for i, st in enumerate(steps_list)
                if isinstance(st, dict)
                and _source_case_id(st) == case_id
                and str(st.get("uid") or f"step_{i + 1}") == req_item.step_uid
            ),
            None,
        )
        if target_idx is None:
            failed += 1
            results.append(
                {
                    "scenario_id": req_item.scenario_id,
                    "step_uid": req_item.step_uid,
                    "ok": False,
                    "changed": False,
                    "reason": "步骤不存在或未引用该源用例",
                }
            )
            continue

        updated_step, unresolved = apply_step_sync(
            steps_list[target_idx],
            latest_snapshot,
            latest_fp,
            req_item.choices,
        )
        if unresolved:
            failed += 1
            results.append(
                {
                    "scenario_id": req_item.scenario_id,
                    "step_uid": req_item.step_uid,
                    "ok": False,
                    "changed": False,
                    "reason": "存在需要逐项确认的冲突字段",
                    "conflicts": unresolved,
                }
            )
            continue

        steps_list[target_idx] = updated_step
        changes[sc.id] = steps_list
        applied += 1
        results.append(
            {
                "scenario_id": req_item.scenario_id,
                "step_uid": req_item.step_uid,
                "ok": True,
                "changed": True,
                "version": base_ver + 1,
            }
        )

    for sc_id, steps in changes.items():
        await store.update_definition(db, sc_id, proj_id, scenarios[sc_id].version, {"steps": steps})
    await db.commit()

    return {
        "case_id": case_id,
        "applied": applied,
        "failed": failed,
        "items": results,
    }
