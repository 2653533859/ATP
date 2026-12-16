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


def _mod(module_id: int, name: str, *, project_id: int = 1, parent_id: int | None = None, sort_order: int = 0):
    return SimpleNamespace(
        id=module_id,
        name=name,
        module_code=f"M_{module_id}",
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

    async def commit(self):
        self.commits += 1

    async def refresh(self, obj):
        if getattr(obj, "created_at", None) is None:
            obj.created_at = _now()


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
