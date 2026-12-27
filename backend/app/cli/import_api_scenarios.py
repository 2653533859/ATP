"""在切换所有副本前清点并导入旧版 api_scenarios.json。默认只读。"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_scenario import ApiScenario, ApiScenarioRun
from app.models.bootstrap import load_all_models
from app.models.environment import Environment
from app.models.project import Module, Project
from app.services.api_scenario_store import read_project_scenarios_snapshot, serialize

Identifier = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]


class LegacyScenarioError(ValueError):
    """只包含行号、标识与错误类型，避免打印步骤中的请求内容。"""


class _LegacyScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Identifier
    project_id: Identifier
    module_id: Identifier | None = None
    env_id: Identifier | None = None
    scenario_code: str | None = None
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    version: Identifier = 1
    steps: list[dict[str, Any]]
    step_count: int | None = Field(default=None, strict=True, ge=0)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    last_run_status: str | None = Field(default=None, min_length=1, max_length=32)
    last_run_duration_ms: int | None = Field(default=None, strict=True, ge=0, le=2_147_483_647)
    last_run_at: AwareDatetime | None = None

    def rows(self) -> tuple[ApiScenario, ApiScenarioRun | None]:
        if self.scenario_code not in (None, f"SCN-{self.id:04d}") or self.step_count not in (None, len(self.steps)):
            raise LegacyScenarioError(f"场景 {self.id} 编号或步骤数异常")
        scenario = ApiScenario(
            **self.model_dump(
                exclude={
                    "scenario_code",
                    "step_count",
                    "last_run_status",
                    "last_run_duration_ms",
                    "last_run_at",
                }
            )
        )
        run = None
        if any(value is not None for value in (self.last_run_status, self.last_run_duration_ms, self.last_run_at)):
            if self.last_run_status is None or self.last_run_duration_ms is None or self.last_run_at is None:
                raise LegacyScenarioError(f"场景 {self.id} 运行记录不完整")
            run = ApiScenarioRun(
                scenario_id=self.id,
                scenario_version=self.version,
                status=self.last_run_status,
                duration_ms=self.last_run_duration_ms,
                recorded_at=self.last_run_at,
            )
        return scenario, run


def _canonical(record: dict[str, Any]) -> str:
    # 不能用 Python 字典直接比较，JSON 中的 true 和 1 不等价。
    return json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _read_sources(paths: Sequence[Path]) -> tuple[dict[int, _LegacyScenario], int]:
    records: dict[int, _LegacyScenario] = {}
    origins: dict[int, str] = {}
    duplicates = 0
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise LegacyScenarioError(f"无法读取场景文件 {path.name}，请核对路径、编码和 JSON 格式") from exc
        if not isinstance(payload, list):
            raise LegacyScenarioError(f"{path.name} 的根节点必须是数组")
        for number, raw in enumerate(payload, 1):
            position = f"{path.name} 第 {number} 条"
            try:
                item = _LegacyScenario.model_validate(raw)
                content = _canonical(serialize(*item.rows()))
            except (ValidationError, ValueError) as exc:
                raise LegacyScenarioError(f"{position} 格式或字段不合法") from exc
            if item.id in records:
                if _canonical(serialize(*records[item.id].rows())) != content:
                    raise LegacyScenarioError(f"场景 {item.id} 在 {origins[item.id]} 和 {position} 内容冲突")
                duplicates += 1
                continue
            records[item.id] = item
            origins[item.id] = position
    return records, duplicates


async def _check_projects(db: AsyncSession, rows: Sequence[_LegacyScenario]) -> None:
    project_ids = {row.project_id for row in rows}
    projects = set(await db.scalars(select(Project.id).where(Project.id.in_(project_ids))))
    module_query = select(Module.id, Module.project_id).where(Module.project_id.in_(project_ids))
    environment_query = select(Environment.id, Environment.project_id).where(Environment.project_id.in_(project_ids))
    modules = {key: owner for key, owner in await db.execute(module_query)}
    envs = {key: owner for key, owner in await db.execute(environment_query)}
    for row in rows:
        if row.project_id not in projects:
            raise LegacyScenarioError(f"场景 {row.id} 对应的项目 {row.project_id} 不存在")
        if row.module_id is not None and modules.get(row.module_id) != row.project_id:
            raise LegacyScenarioError(f"场景 {row.id} 的模块不存在或不属于当前项目")
        if row.env_id is not None and envs.get(row.env_id) != row.project_id:
            raise LegacyScenarioError(f"场景 {row.id} 的环境不存在或不属于当前项目")


async def import_scenarios(db: AsyncSession, paths: Sequence[Path], *, apply: bool = False) -> dict[str, int]:
    """先完整验证所有副本，再在调用方事务中一次性写入。"""
    records, duplicates = _read_sources(paths)
    postgres = db.get_bind().dialect.name == "postgresql"
    if records and apply and postgres:
        await db.execute(text("LOCK TABLE api_scenarios IN SHARE ROW EXCLUSIVE MODE"))
    existing = 0
    if records:
        await _check_projects(db, list(records.values()))
        for stored in await read_project_scenarios_snapshot(db, None, scenario_ids=set(records)):
            sid = stored["id"]
            if _canonical(serialize(*records[sid].rows())) != _canonical(stored):
                raise LegacyScenarioError(f"场景 {sid} 与数据库内容冲突，未覆盖")
            existing += 1
            del records[sid]
    if records and apply:
        rows = [item.rows() for item in records.values()]
        db.add_all(scenario for scenario, _ in rows)
        await db.flush()
        db.add_all(run for _, run in rows if run is not None)
        await db.flush()
        if postgres:
            # 显式导入的主键不会自动推进 PostgreSQL 序列；已分配过但被删除的高位编号也不能回退。
            await db.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('api_scenarios','id'), "
                    "GREATEST((SELECT max(id) FROM api_scenarios), "
                    "nextval(pg_get_serial_sequence('api_scenarios','id'))), true)"
                )
            )
    return {"unique": existing + len(records), "duplicates": duplicates, "existing": existing, "pending": len(records)}


async def _execute(paths: list[Path], apply: bool) -> dict[str, int]:
    from app.core.database import AsyncSessionLocal, engine

    load_all_models()
    engine.echo = False
    engine.sync_engine.hide_parameters = True
    try:
        async with AsyncSessionLocal.begin() as db:
            if not apply and db.get_bind().dialect.name == "postgresql":
                await db.execute(text("SET TRANSACTION READ ONLY"))
            return await import_scenarios(db, paths, apply=apply)
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, action="append", required=True, help="各实例的场景文件，可重复提供")
    parser.add_argument("--apply", action="store_true", help="校验通过后提交到数据库")
    args = parser.parse_args()
    try:
        counts = asyncio.run(_execute(args.source, args.apply))
    except LegacyScenarioError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"场景导入未完成（{type(exc).__name__}），请检查迁移版本、数据库连接和权限", file=sys.stderr)
        return 1
    if args.apply:
        counts["inserted"] = counts.pop("pending")
    print(json.dumps({"mode": "apply" if args.apply else "preview", **counts}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
