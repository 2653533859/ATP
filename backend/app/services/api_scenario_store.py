"""场景数据由项目数据库统一管理。调用方先鉴权并在一次业务操作结束后提交事务。"""

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_scenario import ApiScenario, ApiScenarioRun
from app.models.environment import Environment
from app.models.project import Module, Project


def _iso(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(UTC).isoformat()


def serialize(scenario: ApiScenario, run: ApiScenarioRun | None = None) -> dict[str, Any]:
    return {
        "id": scenario.id,
        "scenario_code": f"SCN-{scenario.id:04d}",
        "project_id": scenario.project_id,
        "module_id": scenario.module_id,
        "env_id": scenario.env_id,
        "name": scenario.name,
        "description": scenario.description,
        "version": scenario.version,
        "steps": scenario.steps,
        "step_count": len(scenario.steps),
        "last_run_status": run.status if run else None,
        "last_run_duration_ms": run.duration_ms if run else None,
        "last_run_at": _iso(run.recorded_at) if run else None,
        "created_at": _iso(scenario.created_at),
        "updated_at": _iso(scenario.updated_at),
    }


async def read_project_scenarios_snapshot(
    db: AsyncSession, project_id: int | None, module_id: int | None = None, *, scenario_ids: set[int] | None = None
) -> list[dict[str, Any]]:
    """单次查询返回场景和对应版本的最后一次执行，避免旧结果被误认为新版本的结果。"""
    latest = (
        select(ApiScenarioRun.id)
        .where(ApiScenarioRun.scenario_id == ApiScenario.id, ApiScenarioRun.scenario_version == ApiScenario.version)
        .order_by(ApiScenarioRun.id.desc())
        .limit(1)
        .correlate(ApiScenario)
        .scalar_subquery()
    )
    query = select(ApiScenario, ApiScenarioRun).outerjoin(ApiScenarioRun, ApiScenarioRun.id == latest)
    if project_id is not None:
        query = query.where(ApiScenario.project_id == project_id)
    if module_id is not None:
        query = query.where(ApiScenario.module_id == module_id)
    if scenario_ids is not None:
        query = query.where(ApiScenario.id.in_(scenario_ids))
    query = query.order_by(ApiScenario.updated_at.desc(), ApiScenario.id.desc()).execution_options(
        populate_existing=True
    )
    return [serialize(scenario, run) for scenario, run in (await db.execute(query)).all()]


async def get_scenario(db: AsyncSession, scenario_id: int, project_id: int | None = None) -> dict[str, Any]:
    records = await read_project_scenarios_snapshot(db, project_id, scenario_ids={scenario_id})
    if not records:
        raise HTTPException(status_code=404, detail="场景不存在")
    return records[0]


async def validate_references(db: AsyncSession, project_id: int, module_id: int | None, env_id: int | None) -> None:
    if await db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    if module_id is not None:
        module = await db.scalar(select(Module.id).where(Module.id == module_id, Module.project_id == project_id))
        if module is None:
            raise HTTPException(status_code=422, detail="模块不存在或不属于当前项目")
    if env_id is not None:
        env = await db.scalar(
            select(Environment.id).where(Environment.id == env_id, Environment.project_id == project_id)
        )
        if env is None:
            raise HTTPException(status_code=422, detail="环境不存在或不属于当前项目")


async def create_scenario(db: AsyncSession, fields: dict[str, Any]) -> dict[str, Any]:
    scenario = ApiScenario(**fields)
    db.add(scenario)
    await db.flush()
    return serialize(scenario)


def _version_conflict() -> HTTPException:
    return HTTPException(status_code=409, detail="场景已变更或被删除，请刷新后重试")


async def _conditional_update(
    db: AsyncSession, scenario_id: int, project_id: int, version: int, fields: dict[str, Any]
) -> ApiScenario:
    # 版本与原项目要进入同一条 UPDATE 的条件，不能仅在 Python 中先查后改。
    query = (
        update(ApiScenario)
        .where(ApiScenario.id == scenario_id, ApiScenario.project_id == project_id, ApiScenario.version == version)
        .values(**fields, updated_at=datetime.now(UTC))
        .returning(ApiScenario)
        .execution_options(synchronize_session=False, populate_existing=True)
    )
    scenario = (await db.execute(query)).scalar_one_or_none()
    if scenario is None:
        raise _version_conflict()
    return scenario


async def update_definition(
    db: AsyncSession, scenario_id: int, project_id: int, version: int, fields: dict[str, Any]
) -> dict[str, Any]:
    scenario = await _conditional_update(db, scenario_id, project_id, version, {**fields, "version": version + 1})
    return serialize(scenario)


async def record_run(
    db: AsyncSession, scenario_id: int, project_id: int, version: int, status: str, duration_ms: int
) -> dict[str, Any]:
    # 条件更新锁定本行直至提交，避免编辑夹在版本校验与写入运行记录之间。
    scenario = await _conditional_update(db, scenario_id, project_id, version, {})
    run = ApiScenarioRun(
        scenario_id=scenario_id,
        scenario_version=version,
        status=status,
        duration_ms=duration_ms,
        recorded_at=scenario.updated_at,
    )
    db.add(run)
    await db.flush()
    return serialize(scenario, run)


async def delete_scenario(db: AsyncSession, scenario_id: int, project_id: int, version: int) -> None:
    query = (
        delete(ApiScenario)
        .where(ApiScenario.id == scenario_id, ApiScenario.project_id == project_id, ApiScenario.version == version)
        .returning(ApiScenario.id)
    )
    if (await db.execute(query)).scalar_one_or_none() is None:
        raise _version_conflict()


async def load_for_sync(db: AsyncSession, project_id: int, scenario_ids: set[int]) -> dict[int, ApiScenario]:
    if not scenario_ids:
        return {}
    # 不同批次按固定顺序锁定同一批行，所有步骤合并后每个场景仅更新一次。
    query = (
        select(ApiScenario)
        .where(ApiScenario.project_id == project_id, ApiScenario.id.in_(scenario_ids))
        .order_by(ApiScenario.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {row.id: row for row in (await db.scalars(query)).all()}
