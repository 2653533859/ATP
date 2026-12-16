from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from fastapi import HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import selectinload

from app.api.v1 import cases, hermes, statistics
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseStep, TestCase as Case
from app.models.defect import Defect
from app.models.hermes import HermesSession
from app.models.project import Module, Project
from app.models.suite import TestSuite as Suite
from app.models.user import UserRole
from app.schemas.case import CaseBatchCopyIn
from app.schemas.hermes import HermesDraftConfirmIn, HermesDraftIn, HermesDraftUpdateIn
from app.services.date_bucket import date_bucket

pytestmark = pytest.mark.asyncio
USER = SimpleNamespace(id=1, username="author", role=UserRole.admin)


@pytest_asyncio.fixture
async def db(monkeypatch):
    load_all_models()
    engine = create_async_engine("sqlite+aiosqlite://")
    tables = [model.__table__ for model in (Project, Module, Case, CaseStep, Defect, Suite, HermesSession)]
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all, tables=tables)
    monkeypatch.setattr(cases, "invalidate_stats_cache", AsyncMock())
    monkeypatch.setattr(cases, "write_audit_log", AsyncMock())
    monkeypatch.setattr("app.api.v1.cases.crud._attach_flaky_stats", AsyncMock())
    monkeypatch.setattr(statistics, "invalidate_stats_cache", AsyncMock())
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add(HermesSession(id=1, project_id=1, user_id=1))
        for project in (1, 2):
            session.add(Project(id=project, name=f"P{project}", owner_id=1))
            session.add(Module(id=project, name=f"M{project}", project_id=project))
        for cid, tags in enumerate((["a"], ["a", "b"], ["b"], []), 1):
            session.add(
                Case(
                    id=cid,
                    name=f"C{cid}",
                    case_code=f"C{cid}",
                    creator_id=1,
                    summary="check",
                    case_type="api",
                    tags=tags,
                    module_id=2 if cid == 4 else 1,
                    config={"url": "/demo"},
                    steps=[CaseStep(step_no=1, action="check")],
                )
            )
        await session.commit()
        session.expunge_all()
        yield session
    await engine.dispose()


async def test_batch_copy_clones_steps_and_rejects_cross_project(db):
    with pytest.raises(HTTPException) as exc:
        await cases.batch_copy_cases(CaseBatchCopyIn(case_ids=[1, 4]), db, USER)
    assert exc.value.status_code == 400
    result = await cases.batch_copy_cases(CaseBatchCopyIn(case_ids=[2, 1, 2, 99]), db, USER)
    assert result.model_dump() == {"requested": 3, "processed": 2, "skipped_ids": [99]}
    db.expunge_all()
    copies = (
        await db.scalars(select(Case).where(Case.id > 4).options(selectinload(Case.steps)).order_by(Case.id))
    ).all()
    assert [item.name for item in copies] == ["C2 Copy", "C1 Copy"]
    assert all(item.review_status == "pending" and item.steps[0].action == "check" for item in copies)
    assert copies[0].case_code != copies[1].case_code and copies[0].tags == ["a", "b"]


async def test_tags_filter_before_pagination(db):
    response = Response()
    params = dict(project_id=1, response=response, db=db, user=USER, tags=["a", "b"])
    assert [c.id for c in await cases.list_cases(**params, tag_match="all")] == [2]
    assert response.headers["X-Total-Count"] == "1"
    assert len(await cases.list_cases(**params, tag_match="any", limit=1, offset=1)) == 1
    assert response.headers["X-Total-Count"] == "3"


async def test_module_defects_and_month_boundaries(db):
    for case_id in [1, 2, 4, None]:
        db.add(Defect(project_id=1, title="bug", case_id=case_id, occurrence_count=5))
    db.add(Defect(project_id=2, title="other", case_id=4))
    await db.commit()
    groups = await statistics.get_module_defects(1, 30, db, USER)
    assert {item.module_id: item.total for item in groups} == {1: 2, None: 2}
    for year, month, day in [(2025, 12, 31), (2026, 1, 1), (2026, 1, 31)]:
        db.add(Defect(project_id=1, title="old", created_at=datetime(year, month, day, tzinfo=timezone.utc)))
    await db.flush()
    bucket = date_bucket(Defect.created_at, "monthly")
    query = select(bucket, func.count(Defect.id)).where(Defect.title == "old").group_by(bucket).order_by(bucket)
    assert (await db.execute(query)).all() == [("2025-12-01", 1), ("2026-01-01", 2)]
    assert "date_trunc('month'" in str(query)


@pytest.mark.parametrize(
    ("kind", "payload", "resource"),
    [
        ("summary", {"content": "results"}, "summary"),
        ("api", {"name": "demo", "module_id": 1, "config": {"url": "/demo"}}, "case"),
        ("regression", {"name": "smoke", "case_ids": [2, 1]}, "suite"),
    ],
)
async def test_confirm_draft_is_persistent_and_idempotent(db, kind, payload, resource):
    new = HermesDraftIn(project_id=1, draft_type=kind, payload=payload)
    draft = await hermes.create_hermes_draft(1, new, db, USER)
    body = HermesDraftConfirmIn(project_id=1, draft_id=draft["id"], confirmation="CONFIRM")
    result = await hermes.confirm_hermes_draft(1, body, db, USER)
    db.expunge_all()
    retry = await hermes.confirm_hermes_draft(1, body, db, USER)
    assert retry["resource_type"] == resource and retry["resource_id"] == result["resource_id"]
    if resource == "suite":
        suite = await db.get(Suite, result["resource_id"])
        assert [item["case_id"] for item in suite.case_ids] == [2, 1]


@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        ("regression", {"name": "other", "case_ids": [4]}),
        ("android", {"case_id": 1}),
        ("api", {"name": "other", "module_id": 2, "config": {"url": "/api"}}),
    ],
)
async def test_draft_rejects_wrong_project_or_case_type(db, kind, payload):
    draft = await hermes.create_hermes_draft(1, HermesDraftIn(project_id=1, draft_type=kind, payload=payload), db, USER)
    body = HermesDraftConfirmIn(project_id=1, draft_id=draft["id"], confirmation="CONFIRM")
    with pytest.raises(HTTPException) as exc:
        await hermes.confirm_hermes_draft(1, body, db, USER)
    assert exc.value.status_code in (400, 404)
    assert (await db.get(HermesSession, 1)).drafts[0]["status"] == "pending_confirmation"


async def test_stale_summary_cannot_be_confirmed(db):
    new = HermesDraftIn(project_id=1, draft_type="summary", payload={"content": "initial"})
    draft = await hermes.create_hermes_draft(1, new, db, USER)
    update = HermesDraftUpdateIn(project_id=1, payload={"content": "revised"})
    await hermes.update_hermes_draft(1, draft["id"], update, db, USER)
    body = HermesDraftConfirmIn(
        project_id=1, draft_id=draft["id"], confirmation="CONFIRM", expected_revision=draft["created_at"]
    )
    with pytest.raises(HTTPException) as exc:
        await hermes.confirm_hermes_draft(1, body, db, USER)
    assert exc.value.status_code == 409
