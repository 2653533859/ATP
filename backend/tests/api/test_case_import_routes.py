import asyncio
from types import SimpleNamespace

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

import app.api.v1.cases as cases
from app.api.v1.cases import importing
from app.models.case import CaseSnapshot, CaseStatus, CaseType, TestCase
from app.models.project import Module, Project
from app.schemas.case import TestCaseCreate
from app.schemas.case_import import CaseImportRequest


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class _DB:
    def __init__(self, module, existing=None, fail_commit=False):
        self.module = module
        self.existing = list(existing or [])
        self.fail_commit = fail_commit
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    async def get(self, model, key):
        if model is Module and key == self.module.id:
            return self.module
        return None

    async def execute(self, query):
        entity = query.column_descriptions[0].get("entity")
        return _Result([self.module] if entity is Module else self.existing)

    def add(self, item):
        self.added.append(item)

    async def flush(self):
        if self.added and self.added[-1].id is None:
            self.added[-1].id = 101

    async def commit(self):
        self.commits += 1
        if self.fail_commit:
            raise RuntimeError("commit failed")

    async def rollback(self):
        self.rollbacks += 1


def _body(*, name="login", module_id=10, policy="fail"):
    return CaseImportRequest(
        cases=[
            TestCaseCreate(
                name=name,
                case_type="api",
                module_id=module_id,
                steps=[],
            )
        ],
        conflict_policy=policy,
    )


def test_preview_reports_existing_and_duplicate_names(monkeypatch):
    async def allow_access(*_args, **_kwargs):
        return None

    monkeypatch.setattr(importing, "assert_project_access", allow_access)
    module = Module(id=10, project_id=1, name="API")
    existing = TestCase(id=7, module_id=10, name="login")
    db = _DB(module, existing=[existing])
    body = CaseImportRequest(cases=[_body().cases[0], _body(name="new").cases[0], _body().cases[0]])

    result = asyncio.run(importing.preview_case_import(1, body, db, SimpleNamespace(id=8)))

    assert result.total == 3
    assert result.valid_count == 1
    assert result.invalid_count == 2
    assert {item.reason for item in result.conflicts} == {"项目中已存在同名用例", "导入内容重复"}


def test_import_rolls_back_when_commit_fails(monkeypatch):
    async def allow_access(*_args, **_kwargs):
        return None

    async def no_dataset(*_args, **_kwargs):
        return None, None

    async def fake_replace(*_args, **_kwargs):
        return None

    async def fake_invalidate(*_args, **_kwargs):
        return None

    monkeypatch.setattr(importing, "assert_project_access", allow_access)
    monkeypatch.setattr(cases, "_resolve_dataset_binding", no_dataset)

    async def fake_generate_code(*_args, **_kwargs):
        return "API-001"

    monkeypatch.setattr(cases, "_generate_case_code", fake_generate_code)
    monkeypatch.setattr(cases, "_replace_case_steps", fake_replace)
    monkeypatch.setattr(cases, "invalidate_stats_cache", fake_invalidate)
    module = Module(id=10, project_id=1, name="API")
    db = _DB(module, fail_commit=True)

    with pytest.raises(RuntimeError, match="commit failed"):
        asyncio.run(importing.import_cases(1, _body(), db, SimpleNamespace(id=8)))

    assert len(db.added) == 1
    assert db.commits == 1
    assert db.rollbacks == 1


def test_import_preloads_module_project_for_case_code(monkeypatch):
    async def allow_access(*_args, **_kwargs):
        return None

    async def no_dataset(*_args, **_kwargs):
        return None, None

    async def fake_replace(*_args, **_kwargs):
        return None

    async def fake_invalidate(*_args, **_kwargs):
        return None

    seen: dict[str, str] = {}

    async def read_project_code(_db, module, _case_type):
        seen["project_code"] = module.project.project_code
        return "API-001"

    monkeypatch.setattr(importing, "assert_project_access", allow_access)
    monkeypatch.setattr(cases, "_resolve_dataset_binding", no_dataset)
    monkeypatch.setattr(cases, "_generate_case_code", read_project_code)
    monkeypatch.setattr(cases, "_replace_case_steps", fake_replace)
    monkeypatch.setattr(cases, "invalidate_stats_cache", fake_invalidate)
    module = Module(id=10, project_id=1, name="API", project=Project(id=1, project_code="ATP"))
    db = _DB(module)

    result = asyncio.run(importing.import_cases(1, _body(), db, SimpleNamespace(id=8)))

    assert result.imported == 1
    assert seen["project_code"] == "ATP"


@pytest.mark.parametrize("mode", ["wrong_domain", "wrong_type"])
def test_import_preview_and_commit_reject_incompatible_writes(monkeypatch, mode):
    monkeypatch.setattr(importing, "assert_project_access", AsyncMock())
    replace_steps = AsyncMock()
    monkeypatch.setattr(cases, "_replace_case_steps", replace_steps)
    module = Module(id=10, project_id=1, module_type="app" if mode == "wrong_domain" else "general")
    old = TestCase(id=7, module_id=10, name="login", case_type="web", config={"browser": "chromium"})
    db = _DB(module, existing=[old] if mode == "wrong_type" else [])
    body = _body(policy="replace")
    user = SimpleNamespace(id=8)
    preview = asyncio.run(importing.preview_case_import(1, body, db, user))
    assert preview.valid_count == 0 and preview.invalid_count == 1
    assert len(preview.errors) == 1 and "第 1 项" in preview.errors[0]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(importing.import_cases(1, body, db, user))
    assert exc.value.status_code == 400 and exc.value.detail == preview.errors
    assert db.commits == 0 and db.rollbacks == 1 and not db.added
    assert old.config == {"browser": "chromium"}
    replace_steps.assert_not_awaited()


@pytest.mark.parametrize("policy,existing_type", [("replace", "api"), ("skip", "web")])
def test_import_preserves_same_type_replace_and_skip(monkeypatch, policy, existing_type):
    monkeypatch.setattr(importing, "assert_project_access", AsyncMock())
    monkeypatch.setattr(cases, "invalidate_stats_cache", AsyncMock())
    monkeypatch.setattr(cases, "_next_snapshot_version", AsyncMock(return_value=1))
    replace_steps = AsyncMock()
    monkeypatch.setattr(cases, "_replace_case_steps", replace_steps)
    old = TestCase(
        id=7,
        module_id=10,
        name="login",
        case_type=CaseType(existing_type),
        config={"old": True},
        status=CaseStatus.draft,
        review_status="rejected",
    )
    db = _DB(Module(id=10, project_id=1, module_type="general"), existing=[old])
    body = _body(policy=policy)
    result = asyncio.run(importing.import_cases(1, body, db, SimpleNamespace(id=8)))
    assert db.commits == 1
    if policy == "replace":
        assert len(db.added) == 1 and isinstance(db.added[0], CaseSnapshot)
        assert old.review_status == "rejected" and old.status == CaseStatus.draft
        assert result.case_ids == [7] and old.config == body.cases[0].config
        replace_steps.assert_awaited_once()
    else:
        assert not db.added and result.skipped_count == 1 and old.config == {"old": True}
        replace_steps.assert_not_awaited()
