import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import projects as prj
from app.models.bootstrap import load_all_models
from app.models.user import UserRole
from app.models.user_project import ProjectRole
from app.schemas.project import ModuleCreate, ModuleReorderItem, ModuleReorderRequest

load_all_models()


def _now() -> datetime:
    return datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def _mod(
    module_id: int,
    name: str,
    *,
    project_id: int = 1,
    parent_id: int | None = None,
    sort_order: int = 0,
    module_type: str = "general",
):
    return SimpleNamespace(
        id=module_id,
        name=name,
        module_code=f"M_{module_id}",
        module_type=module_type,
        project_id=project_id,
        parent_id=parent_id,
        sort_order=sort_order,
        created_at=_now(),
    )


class _ScalarResult:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        return self._scalar


class _FakeDB:
    def __init__(self, modules=None, scalar=None):
        self.modules = {m.id: m for m in (modules or [])}
        self._scalar = scalar
        self.added = []
        self.commits = 0
        self._next_id = 100

    async def get(self, model, pk):
        if model.__name__ == "Module":
            return self.modules.get(pk)
        return None

    async def execute(self, _query):
        return _ScalarResult(rows=list(self.modules.values()), scalar=self._scalar)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = self._next_id
            self._next_id += 1
        self.added.append(obj)

    async def flush(self):
        return None

    async def commit(self):
        self.commits += 1

    async def refresh(self, obj):
        if getattr(obj, "created_at", None) is None:
            obj.created_at = _now()
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = _now()


def _user(uid: int = 1):
    return SimpleNamespace(id=uid, role=UserRole.admin)


def test_build_tree_sorts_roots_and_children_by_sort_order_then_id():
    modules = [
        _mod(10, "Root B", sort_order=1),
        _mod(5, "Root A", sort_order=1),
        _mod(20, "Child 2", parent_id=5, sort_order=2),
        _mod(15, "Child 1-b", parent_id=5, sort_order=0),
        _mod(12, "Child 1-a", parent_id=5, sort_order=0),
    ]

    tree = prj._build_tree(modules)

    assert [root.id for root in tree] == [5, 10]
    assert [child.id for child in tree[0].children] == [12, 15, 20]


def test_create_module_auto_assigns_sort_order_and_preserves_explicit(monkeypatch):
    async def noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(prj, "assert_project_access", noop_async)
    monkeypatch.setattr(prj, "invalidate_stats_cache", noop_async)

    db_empty = _FakeDB(scalar=None)
    created_first = asyncio.run(
        prj.create_module(body=ModuleCreate(name="首页", project_id=1), db=db_empty, current_user=_user())
    )
    assert created_first.sort_order == 0

    db_next = _FakeDB(scalar=3)
    created_next = asyncio.run(
        prj.create_module(body=ModuleCreate(name="订单", project_id=1), db=db_next, current_user=_user())
    )
    assert created_next.sort_order == 4

    db_explicit = _FakeDB(scalar=3)
    created_explicit = asyncio.run(
        prj.create_module(
            body=ModuleCreate(name="置顶", project_id=1, sort_order=0), db=db_explicit, current_user=_user()
        )
    )
    assert created_explicit.sort_order == 0


def test_create_module_rejects_cross_project_parent(monkeypatch):
    async def noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(prj, "assert_project_access", noop_async)
    db = _FakeDB(modules=[_mod(99, "Other project", project_id=2)])

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            prj.create_module(
                body=ModuleCreate(name="子模块", project_id=1, parent_id=99),
                db=db,
                current_user=_user(),
            )
        )
    assert exc.value.status_code == 400


def test_reorder_modules_reparents_sorts_and_invalidates_cache(monkeypatch):
    access_calls = []
    invalidated = []

    async def fake_access(_db, _user_obj, project_id, role):
        access_calls.append((project_id, role))

    async def fake_invalidate():
        invalidated.append(True)

    monkeypatch.setattr(prj, "assert_project_access", fake_access)
    monkeypatch.setattr(prj, "invalidate_stats_cache", fake_invalidate)

    m1 = _mod(1, "订单", sort_order=0)
    m2 = _mod(2, "支付", sort_order=1)
    m3 = _mod(3, "退款", sort_order=2)
    db = _FakeDB(modules=[m1, m2, m3])

    tree = asyncio.run(
        prj.reorder_modules(
            project_id=1,
            body=ModuleReorderRequest(
                items=[
                    ModuleReorderItem(id=2, parent_id=None, sort_order=0),
                    ModuleReorderItem(id=1, parent_id=None, sort_order=1),
                    ModuleReorderItem(id=3, parent_id=2, sort_order=0),
                ]
            ),
            db=db,
            current_user=_user(),
        )
    )

    assert access_calls == [(1, ProjectRole.editor)]
    assert invalidated == [True]
    assert db.commits == 1
    assert [root.id for root in tree] == [2, 1]
    assert [child.id for child in tree[0].children] == [3]


def test_reorder_modules_rejects_duplicates_unknown_and_cycles(monkeypatch):
    async def noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(prj, "assert_project_access", noop_async)
    parent = _mod(1, "父模块", sort_order=0)
    child = _mod(2, "子模块", parent_id=1, sort_order=0)
    db = _FakeDB(modules=[parent, child])

    with pytest.raises(HTTPException) as dup_exc:
        asyncio.run(
            prj.reorder_modules(
                project_id=1,
                body=ModuleReorderRequest(
                    items=[
                        ModuleReorderItem(id=1, parent_id=None, sort_order=0),
                        ModuleReorderItem(id=1, parent_id=None, sort_order=1),
                    ]
                ),
                db=db,
                current_user=_user(),
            )
        )
    assert dup_exc.value.status_code == 400

    with pytest.raises(HTTPException) as unknown_exc:
        asyncio.run(
            prj.reorder_modules(
                project_id=1,
                body=ModuleReorderRequest(items=[ModuleReorderItem(id=999, parent_id=None, sort_order=0)]),
                db=db,
                current_user=_user(),
            )
        )
    assert unknown_exc.value.status_code == 400

    with pytest.raises(HTTPException) as self_exc:
        asyncio.run(
            prj.reorder_modules(
                project_id=1,
                body=ModuleReorderRequest(items=[ModuleReorderItem(id=1, parent_id=1, sort_order=0)]),
                db=db,
                current_user=_user(),
            )
        )
    assert self_exc.value.status_code == 400

    with pytest.raises(HTTPException) as cycle_exc:
        asyncio.run(
            prj.reorder_modules(
                project_id=1,
                body=ModuleReorderRequest(items=[ModuleReorderItem(id=1, parent_id=2, sort_order=0)]),
                db=db,
                current_user=_user(),
            )
        )
    assert cycle_exc.value.status_code == 400


def test_module_domain_isolation_and_cross_domain_guards(monkeypatch):
    async def noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(prj, "assert_project_access", noop_async)
    monkeypatch.setattr(prj, "invalidate_stats_cache", noop_async)

    web_parent = _mod(1, "页面功能", sort_order=0)
    web_parent.module_type = "web"
    api_mod = _mod(2, "登录接口", sort_order=0)
    api_mod.module_type = "api"
    db = _FakeDB(modules=[web_parent, api_mod], scalar=0)

    # Child inherits parent's module_type when omitted, and rejects mismatched domain
    child = asyncio.run(
        prj.create_module(
            body=ModuleCreate(name="首页子模块", project_id=1, parent_id=1),
            db=db,
            current_user=_user(),
        )
    )
    assert child.module_type == "web"

    with pytest.raises(HTTPException) as mismatch_create:
        asyncio.run(
            prj.create_module(
                body=ModuleCreate(name="跨域子模块", project_id=1, parent_id=1, module_type="api"),
                db=db,
                current_user=_user(),
            )
        )
    assert mismatch_create.value.status_code == 400

    with pytest.raises(HTTPException) as mismatch_reorder:
        asyncio.run(
            prj.reorder_modules(
                project_id=1,
                body=ModuleReorderRequest(
                    module_type="web",
                    items=[ModuleReorderItem(id=2, parent_id=1, sort_order=0)],
                ),
                db=db,
                current_user=_user(),
            )
        )
    assert mismatch_reorder.value.status_code == 400

    web_tree = asyncio.run(
        prj.reorder_modules(
            project_id=1,
            body=ModuleReorderRequest(
                module_type="web",
                items=[ModuleReorderItem(id=1, parent_id=None, sort_order=0)],
            ),
            db=db,
            current_user=_user(),
        )
    )
    assert [node.id for node in web_tree] == [1]
    assert web_tree[0].module_type == "web"

    # Reject reordering out-of-domain item even at root level when body.module_type is specified
    with pytest.raises(HTTPException) as out_of_domain_reorder:
        asyncio.run(
            prj.reorder_modules(
                project_id=1,
                body=ModuleReorderRequest(
                    module_type="web",
                    items=[ModuleReorderItem(id=2, parent_id=None, sort_order=0)],
                ),
                db=db,
                current_user=_user(),
            )
        )
    assert out_of_domain_reorder.value.status_code == 400


def test_update_module_blocks_parent_domain_change_with_children_and_historical_cycles(monkeypatch):
    from app.schemas.project import ModuleUpdate

    async def noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(prj, "assert_project_access", noop_async)
    monkeypatch.setattr(prj, "invalidate_stats_cache", noop_async)

    parent = _mod(1, "父模块", module_type="api")
    child = _mod(2, "子模块", parent_id=1, module_type="api")
    cyc_a = _mod(10, "环A", parent_id=11, module_type="api")
    cyc_b = _mod(11, "环B", parent_id=10, module_type="api")
    mover = _mod(12, "待移动", module_type="api")
    db = _FakeDB(modules=[parent, child, cyc_a, cyc_b, mover])

    with pytest.raises(HTTPException) as parent_change_exc:
        asyncio.run(
            prj.update_module(
                module_id=1,
                body=ModuleUpdate(module_type="web"),
                db=db,
                current_user=_user(),
            )
        )
    assert parent_change_exc.value.status_code == 400

    # Historical cycle X -> Y -> X must terminate cleanly instead of hanging
    updated = asyncio.run(
        prj.update_module(
            module_id=12,
            body=ModuleUpdate(parent_id=10),
            db=db,
            current_user=_user(),
        )
    )
    assert updated.parent_id == 10


def test_create_project_template_and_transfer_preserve_module_type(monkeypatch):
    from app.schemas.project import (
        ProjectCreate,
        ProjectExportPayload,
        ProjectImportIn,
        ProjectTransferModule,
        ProjectTransferProject,
    )
    from app.services.project_transfer import build_project_export

    async def noop_async(*_a, **_kw):
        return None

    monkeypatch.setattr(prj, "assert_project_access", noop_async)
    monkeypatch.setattr(prj, "invalidate_stats_cache", noop_async)

    db = _FakeDB()
    asyncio.run(
        prj.create_project(
            body=ProjectCreate(name="全链路项目", template="full"),
            db=db,
            current_user=_user(),
        )
    )
    created_modules = [obj for obj in db.added if obj.__class__.__name__ == "Module"]
    assert [(m.name, m.module_type) for m in created_modules] == [
        ("接口测试", "api"),
        ("Web UI 测试", "web"),
        ("Android 测试", "app"),
    ]

    export_payload = build_project_export(
        project=SimpleNamespace(
            id=1,
            name="P1",
            project_code="P1",
            description="",
            ai_llm_config_id=None,
            run_retention_days_override=None,
        ),
        modules=created_modules,
        environments=[],
        variables=[],
        datasets=[],
        ai_model=None,
    )
    assert [m.module_type for m in export_payload.modules] == ["api", "web", "app"]

    # Cross-domain parent-child in import payload is rejected
    bad_import = ProjectImportIn(
        payload=ProjectExportPayload(
            format_version="1",
            exported_at="2026-12-17T00:00:00Z",
            project=ProjectTransferProject(name="BadImport"),
            modules=[
                ProjectTransferModule(id=1, name="Root", module_type="api", parent_id=None),
                ProjectTransferModule(id=2, name="Child", module_type="web", parent_id=1),
            ],
        )
    )
    with pytest.raises(HTTPException) as bad_imp_exc:
        asyncio.run(prj.import_project(body=bad_import, db=_FakeDB(), current_user=_user()))
    assert bad_imp_exc.value.status_code == 400


def test_build_tree_clears_dangling_parent_id_when_filtered():
    orphan = _mod(5, "Web子目录", parent_id=999, module_type="web")
    tree = prj._build_tree([orphan])
    assert len(tree) == 1
    assert tree[0].id == 5
    assert tree[0].parent_id is None
