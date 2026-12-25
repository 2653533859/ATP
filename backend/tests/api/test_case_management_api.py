import asyncio
import types
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from app.api.v1 import cases
from app.models.bootstrap import load_all_models
from app.models.case import CaseStatus, CaseStep, CaseType, TestCase
from app.models.dataset import TestDataset, TestDatasetVersion
from app.schemas.case import TestCaseCreate, TestCaseUpdate


def _now():
    return datetime.now(timezone.utc)


def _make_case() -> TestCase:
    case = TestCase(
        id=7,
        name="Login API",
        description="legacy",
        case_code="ATP-LOGIN-API-0001",
        summary="login summary",
        case_type=CaseType.api,
        status=CaseStatus.active,
        priority="P1",
        case_level="core",
        review_status="approved",
        automation_status="auto",
        tags=["smoke"],
        module_id=2,
        creator_id=9,
        owner_id=9,
        preconditions=["service up"],
        postconditions=["session created"],
        config={"steps": [{"action": "request", "params": {"url": "/login"}}]},
    )
    case.created_at = _now()
    case.updated_at = _now()
    case.steps = [
        CaseStep(
            id=1,
            case_id=7,
            step_no=1,
            action="Open login API",
            test_data="POST /login",
            expected_result="200 OK",
            is_key_step=True,
        )
    ]
    for step in case.steps:
        step.created_at = _now()
        step.updated_at = _now()
    return case


class _CreateDB:
    def __init__(self):
        self.case = None
        self.dataset = None
        self.dataset_version = None
        self.added = []
        self.commit_calls = 0

    def add(self, obj):
        self.added.append(obj)
        if isinstance(obj, TestCase):
            self.case = obj

    async def commit(self):
        self.commit_calls += 1
        if self.case and self.case.id is None:
            self.case.id = 101
            self.case.created_at = _now()
            self.case.updated_at = _now()
            for index, step in enumerate(self.case.steps, start=1):
                step.id = index
                step.case_id = self.case.id
                step.created_at = _now()
                step.updated_at = _now()

    async def refresh(self, _obj):
        return None

    async def get(self, model, pk):
        if model is TestDataset and self.dataset is not None and pk == self.dataset.id:
            return self.dataset
        return None

    async def execute(self, _statement):
        return types.SimpleNamespace(scalar_one_or_none=lambda: self.dataset_version)


class _StatementDB:
    def __init__(self):
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return types.SimpleNamespace(scalars=lambda: types.SimpleNamespace(all=lambda: []))


class _DetailQueryResult:
    def __init__(self, case_obj: TestCase):
        self.case_obj = case_obj

    def scalar_one_or_none(self):
        return self.case_obj


class _DetailDB:
    def __init__(self, case_obj: TestCase | None):
        self.case_obj = case_obj

    async def execute(self, _stmt):
        return _DetailQueryResult(self.case_obj)


class _DeleteDB:
    def __init__(self, case_obj: TestCase | None):
        self.case_obj = case_obj
        self.deleted = []
        self.commit_calls = 0

    async def get(self, model, case_id):
        if model is not TestCase:
            return None
        assert case_id == 7
        return self.case_obj

    async def delete(self, obj):
        self.deleted.append(obj)

    async def commit(self):
        self.commit_calls += 1


class _UpdateDB:
    def __init__(self, case_obj: TestCase):
        self.case_obj = case_obj
        self.added = []
        self.commit_calls = 0

    def add(self, obj):
        self.added.append(obj)

    async def get(self, _model, _pk):
        return None

    async def flush(self):
        return None

    async def commit(self):
        self.commit_calls += 1
        self.case_obj.updated_at = _now()


def test_create_case_persists_standardized_fields_and_ordered_steps(monkeypatch):
    load_all_models()
    db = _CreateDB()
    current_user = types.SimpleNamespace(id=9, username="tester")
    module = types.SimpleNamespace(
        id=2,
        name="Login",
        module_code="LOGIN",
        project=types.SimpleNamespace(id=1, name="ATP", project_code="ATP"),
        project_id=1,
    )

    async def fake_module_loader(_db, module_id):
        assert module_id == 2
        return module

    async def fake_case_code(_db, _module, case_type):
        assert case_type == CaseType.api
        return "ATP-LOGIN-API-0008"

    async def fake_detail_loader(_db, case_id):
        assert case_id == 101
        return db.case

    monkeypatch.setattr(cases, "_get_module_for_case_code", fake_module_loader)
    monkeypatch.setattr(cases, "_generate_case_code", fake_case_code)
    monkeypatch.setattr(cases, "_get_case_detail_or_404", fake_detail_loader)
    monkeypatch.setattr(cases, "write_audit_log", lambda *_args, **_kwargs: asyncio.sleep(0))

    result = asyncio.run(
        cases.create_case(
            body=TestCaseCreate(
                name="Login API",
                description="Verify login",
                summary="User logs in successfully",
                case_type=CaseType.api,
                module_id=2,
                priority="P0",
                case_level="smoke",
                preconditions=["User exists"],
                postconditions=["Session issued"],
                tags=["smoke"],
                config={"steps": [{"action": "request", "params": {"url": "/login"}}]},
                steps=[
                    {"step_no": 2, "action": "Assert token", "expected_result": "token exists"},
                    {"step_no": 1, "action": "Send request", "test_data": "POST /login"},
                ],
            ),
            db=db,
            current_user=current_user,
        )
    )

    assert result.case_code == "ATP-LOGIN-API-0008"
    assert result.status == CaseStatus.draft
    assert result.review_status == "pending"
    assert result.summary == "User logs in successfully"
    assert [step.step_no for step in result.steps] == [1, 2]
    assert result.steps[0].action == "Send request"


def test_create_case_invalidates_stats_cache(monkeypatch):
    load_all_models()
    db = _CreateDB()
    current_user = types.SimpleNamespace(id=9, username="tester")
    module = types.SimpleNamespace(
        id=2,
        name="Login",
        module_code="LOGIN",
        project=types.SimpleNamespace(id=1, name="ATP", project_code="ATP"),
        project_id=1,
    )
    invalidated = []

    async def fake_module_loader(_db, module_id):
        assert module_id == 2
        return module

    async def fake_case_code(_db, _module, case_type):
        assert case_type == CaseType.api
        return "ATP-LOGIN-API-0009"

    async def fake_detail_loader(_db, case_id):
        assert case_id == 101
        return db.case

    async def fake_invalidate_stats_cache():
        invalidated.append(True)

    monkeypatch.setattr(cases, "_get_module_for_case_code", fake_module_loader)
    monkeypatch.setattr(cases, "_generate_case_code", fake_case_code)
    monkeypatch.setattr(cases, "_get_case_detail_or_404", fake_detail_loader)
    monkeypatch.setattr(cases, "invalidate_stats_cache", fake_invalidate_stats_cache)
    monkeypatch.setattr(cases, "write_audit_log", lambda *_args, **_kwargs: asyncio.sleep(0))

    asyncio.run(
        cases.create_case(
            body=TestCaseCreate(
                name="Login API",
                description="Verify login",
                summary="User logs in successfully",
                case_type=CaseType.api,
                module_id=2,
                priority="P0",
                case_level="smoke",
                preconditions=["User exists"],
                postconditions=["Session issued"],
                tags=["smoke"],
                config={"steps": [{"action": "request", "params": {"url": "/login"}}]},
                steps=[{"step_no": 1, "action": "Send request", "test_data": "POST /login"}],
            ),
            db=db,
            current_user=current_user,
        )
    )

    assert invalidated == [True]
    assert db.commit_calls == 2


@pytest.mark.parametrize(
    ("case_type", "config", "expected_detail"),
    [
        (CaseType.graphql, {}, "协议用例至少需要一个可执行步骤"),
        (CaseType.websocket, {"steps": [{"url": "ws://example"}]}, "WebSocket 用例第 1 步至少需要一条消息"),
        (CaseType.grpc, {"steps": [{"target": "localhost:50051"}]}, "协议用例第 1 步缺少 proto_content"),
    ],
)
def test_create_protocol_case_rejects_incomplete_config(monkeypatch, case_type, config, expected_detail):
    load_all_models()
    db = _CreateDB()
    module = types.SimpleNamespace(
        id=2,
        name="Protocol",
        module_code="PROTO",
        project=types.SimpleNamespace(id=1, name="ATP", project_code="ATP"),
        project_id=1,
    )

    async def fake_module_loader(*_args):
        return module

    monkeypatch.setattr(cases, "_get_module_for_case_code", fake_module_loader)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            cases.create_case(
                body=TestCaseCreate(name="Invalid protocol", case_type=case_type, module_id=2, config=config),
                db=db,
                current_user=types.SimpleNamespace(id=9, username="tester"),
            )
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == expected_detail
    assert db.added == []


def test_create_case_persists_dataset_and_immutable_version(monkeypatch):
    load_all_models()
    db = _CreateDB()
    db.dataset = TestDataset(
        id=10,
        name="accounts",
        project_id=1,
        format="json",
        rows=[{"username": "alice"}],
        schema_fields=[],
        validation_policy="soft",
        creator_id=9,
    )
    db.dataset_version = TestDatasetVersion(
        id=101,
        dataset_id=10,
        version=3,
        format="json",
        rows=[{"username": "alice"}],
        schema_fields=[],
        validation_policy="soft",
        change_type="manual",
        created_by=9,
    )
    current_user = types.SimpleNamespace(id=9, username="tester")
    module = types.SimpleNamespace(
        id=2,
        name="Login",
        module_code="LOGIN",
        project=types.SimpleNamespace(id=1, name="ATP", project_code="ATP"),
        project_id=1,
    )

    async def fake_module_loader(_db, module_id):
        assert module_id == 2
        return module

    async def fake_case_code(_db, _module, case_type):
        assert case_type == CaseType.api
        return "ATP-LOGIN-API-0010"

    async def fake_detail_loader(_db, case_id):
        assert case_id == 101
        return db.case

    monkeypatch.setattr(cases, "_get_module_for_case_code", fake_module_loader)
    monkeypatch.setattr(cases, "_generate_case_code", fake_case_code)
    monkeypatch.setattr(cases, "_get_case_detail_or_404", fake_detail_loader)
    monkeypatch.setattr(cases, "write_audit_log", lambda *_args, **_kwargs: asyncio.sleep(0))

    result = asyncio.run(
        cases.create_case(
            body=TestCaseCreate(
                name="AI Login API",
                case_type=CaseType.api,
                module_id=2,
                dataset_id=10,
                dataset_version=3,
                config={"_ai_generated": True},
            ),
            db=db,
            current_user=current_user,
        )
    )

    assert result.dataset_id == 10
    assert result.dataset_version == 3
    assert db.case.dataset_id == 10
    assert db.case.dataset_version == 3


def test_list_cases_supports_management_filters():
    load_all_models()
    db = _StatementDB()

    result = asyncio.run(
        cases.list_cases(
            project_id=8,
            module_id=3,
            case_type="api",
            priority="P1",
            status="active",
            review_status="approved",
            owner_id=9,
            automation_status="auto",
            tag="smoke",
            keyword="login",
            db=db,
            user=None,
        )
    )

    assert result == []
    sql = str(db.statements[0])
    assert "JOIN modules" in sql
    assert "modules.project_id" in sql
    assert "test_cases.priority" in sql
    assert "test_cases.review_status" in sql
    assert "test_cases.automation_status" in sql


def test_update_case_resets_review_cycle_and_replaces_steps(monkeypatch):
    load_all_models()
    case_obj = _make_case()
    db = _UpdateDB(case_obj)

    async def fake_detail_loader(_db, case_id):
        assert case_id == 7
        return case_obj

    async def fake_next_snapshot_version(_db, case_id):
        assert case_id == 7
        return 4

    monkeypatch.setattr(cases, "_get_case_detail_or_404", fake_detail_loader)
    monkeypatch.setattr(cases, "_next_snapshot_version", fake_next_snapshot_version)

    result = asyncio.run(
        cases.update_case(
            case_id=7,
            body=TestCaseUpdate(
                summary="updated summary",
                priority="P0",
                config={"steps": [{"action": "request", "params": {"url": "/v2/login"}}]},
                steps=[{"action": "Send new request", "expected_result": "200 OK"}],
            ),
            db=db,
            current_user=types.SimpleNamespace(id=9),
        )
    )

    snapshot = db.added[0]
    assert snapshot.version == 4
    assert snapshot.snapshot_data["steps"][0]["action"] == "Open login API"
    assert result.review_status == "pending"
    assert result.status == CaseStatus.draft
    assert [step.step_no for step in result.steps] == [1]
    assert result.steps[0].action == "Send new request"


def test_delete_case_invalidates_stats_cache(monkeypatch):
    load_all_models()
    case_obj = _make_case()
    db = _DeleteDB(case_obj)
    invalidated = []
    audit_calls = []

    async def fake_invalidate_stats_cache():
        invalidated.append(True)

    async def fake_write_audit_log(*args, **kwargs):
        audit_calls.append({"args": args, "kwargs": kwargs})

    monkeypatch.setattr(cases, "invalidate_stats_cache", fake_invalidate_stats_cache)
    monkeypatch.setattr(cases, "write_audit_log", fake_write_audit_log)

    asyncio.run(
        cases.delete_case(
            case_id=7,
            db=db,
            current_user=types.SimpleNamespace(id=9, username="tester"),
        )
    )

    assert db.deleted == [case_obj]
    assert db.commit_calls == 1
    assert len(audit_calls) == 1
    assert invalidated == [True]


def test_get_case_detail_normalizes_legacy_json_lists():
    load_all_models()
    case_obj = _make_case()
    case_obj.preconditions = {}
    case_obj.postconditions = {}
    case_obj.tags = {"legacy": True}
    db = _DetailDB(case_obj)

    result = asyncio.run(cases._get_case_detail_or_404(db, 7))

    assert result.preconditions == []
    assert result.postconditions == []
    assert result.tags == []
    payload = cases.TestCaseDetailOut.model_validate(result)
    assert payload.preconditions == []
    assert payload.postconditions == []


def test_update_case_changes_module_within_project_and_rejects_cross_project(monkeypatch):
    from fastapi import HTTPException
    from app.models.project import Module

    load_all_models()
    case_obj = _make_case()
    case_obj.module_id = 10

    class _ModuleUpdateDB(_UpdateDB):
        def __init__(self, c):
            super().__init__(c)
            self.modules = {
                10: types.SimpleNamespace(id=10, project_id=1),
                20: types.SimpleNamespace(id=20, project_id=1),
                99: types.SimpleNamespace(id=99, project_id=2),
            }

        async def get(self, model, pk):
            if model is Module:
                return self.modules.get(pk)
            return await super().get(model, pk)

    db = _ModuleUpdateDB(case_obj)

    async def fake_detail_loader(_db, case_id):
        return case_obj

    async def fake_next_snapshot_version(_db, case_id):
        return 5

    monkeypatch.setattr(cases, "_get_case_detail_or_404", fake_detail_loader)
    monkeypatch.setattr(cases, "_next_snapshot_version", fake_next_snapshot_version)

    res = asyncio.run(
        cases.update_case(
            case_id=7,
            body=TestCaseUpdate(module_id=20),
            db=db,
            current_user=types.SimpleNamespace(id=9),
        )
    )
    assert res.module_id == 20

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            cases.update_case(
                case_id=7,
                body=TestCaseUpdate(module_id=99),
                db=db,
                current_user=types.SimpleNamespace(id=9),
            )
        )
    assert exc.value.status_code == 400


def test_update_case_enforces_module_domain_compatibility(monkeypatch):
    from app.models.project import Module

    load_all_models()
    case_obj = _make_case()
    case_obj.case_type = CaseType.web
    case_obj.module_id = 10

    class _DomainUpdateDB(_UpdateDB):
        def __init__(self, c):
            super().__init__(c)
            self.modules = {
                10: types.SimpleNamespace(id=10, project_id=1, module_type="web"),
                20: types.SimpleNamespace(id=20, project_id=1, module_type="web"),
                21: types.SimpleNamespace(id=21, project_id=1, module_type="general"),
                22: types.SimpleNamespace(id=22, project_id=1, module_type="api"),
            }

        async def get(self, model, pk):
            if model is Module:
                return self.modules.get(pk)
            return await super().get(model, pk)

    db = _DomainUpdateDB(case_obj)

    async def fake_detail_loader(_db, case_id):
        return case_obj

    async def fake_next_snapshot_version(_db, case_id):
        return 6

    monkeypatch.setattr(cases, "_get_case_detail_or_404", fake_detail_loader)
    monkeypatch.setattr(cases, "_next_snapshot_version", fake_next_snapshot_version)

    res_web = asyncio.run(
        cases.update_case(
            case_id=7,
            body=TestCaseUpdate(module_id=20),
            db=db,
            current_user=types.SimpleNamespace(id=9),
        )
    )
    assert res_web.module_id == 20

    res_general = asyncio.run(
        cases.update_case(
            case_id=7,
            body=TestCaseUpdate(module_id=21),
            db=db,
            current_user=types.SimpleNamespace(id=9),
        )
    )
    assert res_general.module_id == 21

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            cases.update_case(
                case_id=7,
                body=TestCaseUpdate(module_id=22),
                db=db,
                current_user=types.SimpleNamespace(id=9),
            )
        )
    assert exc.value.status_code == 400
    assert "不兼容" in exc.value.detail


def test_batch_move_cases_enforces_module_domain_compatibility(monkeypatch):
    from app.models.project import Module
    from app.schemas.case import CaseBatchMoveIn

    load_all_models()
    web_case = _make_case()
    web_case.id = 7
    web_case.case_type = CaseType.web
    web_case.module_id = 10
    web_case.module = Module(id=10, project_id=1, name="Web", module_type="web")

    modules = {
        10: web_case.module,
        20: Module(id=20, project_id=1, name="Web2", module_type="web"),
        21: Module(id=21, project_id=1, name="General", module_type="general"),
        22: Module(id=22, project_id=1, name="Api", module_type="api"),
    }

    class _BatchMoveDB:
        def __init__(self, rows):
            self.rows = rows
            self.commit_calls = 0

        async def get(self, model, pk):
            if model is Module:
                return modules.get(pk)
            return None

        async def execute(self, _stmt):
            return types.SimpleNamespace(scalars=lambda: types.SimpleNamespace(all=lambda: self.rows))

        async def commit(self):
            self.commit_calls += 1

    async def fake_access(*_args, **_kwargs):
        return None

    async def fake_audit(*_args, **_kwargs):
        return None

    async def fake_invalidate():
        return None

    import app.api.v1.cases.batch as batch_mod

    monkeypatch.setattr(batch_mod, "assert_project_access", fake_access)
    monkeypatch.setattr(cases, "write_audit_log", fake_audit)
    monkeypatch.setattr(cases, "invalidate_stats_cache", fake_invalidate)

    db = _BatchMoveDB([web_case])

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            cases.batch_move_cases(
                body=CaseBatchMoveIn(case_ids=[7], target_module_id=22),
                db=db,
                current_user=types.SimpleNamespace(id=9, username="tester"),
            )
        )
    assert exc.value.status_code == 400
    assert web_case.module_id == 10
    assert db.commit_calls == 0

    ok_web = asyncio.run(
        cases.batch_move_cases(
            body=CaseBatchMoveIn(case_ids=[7], target_module_id=20),
            db=db,
            current_user=types.SimpleNamespace(id=9, username="tester"),
        )
    )
    assert ok_web.processed == 1
    assert web_case.module_id == 20

    ok_general = asyncio.run(
        cases.batch_move_cases(
            body=CaseBatchMoveIn(case_ids=[7], target_module_id=21),
            db=db,
            current_user=types.SimpleNamespace(id=9, username="tester"),
        )
    )
    assert ok_general.processed == 1
    assert web_case.module_id == 21


@pytest.mark.parametrize("case_type,domain", [(CaseType.api, "app"), (CaseType.web, "api"), (CaseType.ios, "web")])
def test_create_case_rejects_incompatible_module_before_writing(monkeypatch, case_type, domain):
    from unittest.mock import AsyncMock

    module = types.SimpleNamespace(id=2, project_id=1, module_type=domain)
    generate = AsyncMock(return_value="TEST-001")
    monkeypatch.setattr(cases, "_generate_case_code", generate)
    monkeypatch.setattr(cases, "_get_module_for_case_code", AsyncMock(return_value=module))
    db = _CreateDB()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            cases.create_case(
                TestCaseCreate(name="Login", case_type=case_type, module_id=2), db, types.SimpleNamespace(id=9)
            )
        )
    assert exc.value.status_code == 400
    assert "不兼容" in exc.value.detail
    generate.assert_not_awaited()
    assert db.case is None and db.commit_calls == 0
