import asyncio
from unittest.mock import AsyncMock

from app.api.v1 import cases
from app.models.bootstrap import load_all_models


class _FakeResult:
    def __init__(self, items):
        self.items = items

    def scalars(self):
        return self

    def all(self):
        return self.items

    def scalar_one(self):
        return len(self.items)


class _FakeDB:
    def __init__(self, items):
        self.items = items
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return _FakeResult(self.items)


def test_list_cases_supports_project_filter():
    load_all_models()
    db = _FakeDB(items=[])

    result = asyncio.run(cases.list_cases(project_id=8, module_id=None, case_type=None, tag=None, db=db, user=None))

    assert result == []
    sql = str(db.statements[0])
    assert "JOIN modules" in sql
    assert "modules.project_id" in sql


def test_list_cases_tag_filter_slices_limit_and_offset(monkeypatch):
    from fastapi import Response
    from app.models.case import TestCase

    load_all_models()
    monkeypatch.setattr("app.api.v1.cases.crud._attach_flaky_stats", AsyncMock())
    items = [TestCase(id=i, name=f"case-{i}", case_type="api", module_id=1, tags=["smoke"]) for i in range(1, 6)]
    items.append(TestCase(id=6, name="other", case_type="api", module_id=1, tags=["regression"]))

    db = _FakeDB(items=items)
    resp = Response()
    result = asyncio.run(
        cases.list_cases(
            response=resp,
            project_id=8,
            module_id=None,
            case_type=None,
            tag="smoke",
            limit=2,
            offset=1,
            db=db,
            user=None,
        )
    )

    assert resp.headers["X-Total-Count"] == "5"
    assert [c.id for c in result] == [2, 3]
