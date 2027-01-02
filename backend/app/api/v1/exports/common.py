"""导出包 - 对象引用与运行记录鉴权辅助。

可被测试 monkeypatch 的符号通过 ``app.api.v1.exports`` 模块访问。
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.exports as _exp
from app.core.object_refs import extract_object_name
from app.models.case import TestCase, TestRun
from app.models.plan import PlanRun, TestPlan
from app.models.project import Module
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User
from app.models.user_project import ProjectRole

_extract_minio_object = extract_object_name


async def _assert_test_run_access(db: AsyncSession, user: User, run: TestRun) -> None:
    case = await db.get(TestCase, run.case_id)
    module = await db.get(Module, case.module_id) if case else None
    if not module:
        raise HTTPException(status_code=404, detail="用例所属模块不存在")
    await _exp.assert_project_access(db, user, module.project_id, ProjectRole.viewer)


async def _assert_suite_run_access(db: AsyncSession, user: User, run: SuiteRun) -> None:
    suite = await db.get(TestSuite, run.suite_id)
    if not suite:
        raise HTTPException(status_code=404, detail="套件不存在")
    await _exp.assert_project_access(db, user, suite.project_id, ProjectRole.viewer)


async def _assert_plan_run_access(db: AsyncSession, user: User, run: PlanRun) -> None:
    plan = await db.get(TestPlan, run.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await _exp.assert_project_access(db, user, plan.project_id, ProjectRole.viewer)
