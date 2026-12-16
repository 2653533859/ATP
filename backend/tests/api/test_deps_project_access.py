"""P3.C 依赖单测：get_project_role / require_project_access / assert_project_access。

覆盖：
- admin → 始终 owner
- editor 用户访问 editor min 通过
- viewer 用户访问 editor min 失败 + 写审计
- 无关用户访问失败 + 写审计
- assert_project_access 非路径参数路径同样工作
"""

import asyncio
import sys
import types


# stub redis / minio 以防 deps 链触发
sys.modules.setdefault(
    "app.core.redis_client",
    types.SimpleNamespace(
        get_json_cache=lambda *a, **kw: None,
        set_json_cache=lambda *a, **kw: None,
        delete_json_cache=lambda *a, **kw: None,
        publish_run_event=lambda *a, **kw: None,
        get_async_redis=lambda *a, **kw: None,
    ),
)

# 本地无 PyJWT / passlib 时兜底 stub
sys.modules.setdefault(
    "jwt",
    types.SimpleNamespace(
        InvalidTokenError=type("InvalidTokenError", (Exception,), {}),
        encode=lambda *a, **kw: "",
        decode=lambda *a, **kw: {},
    ),
)
sys.modules.setdefault(
    "passlib",
    types.SimpleNamespace(),
)
sys.modules.setdefault(
    "passlib.context",
    types.SimpleNamespace(
        CryptContext=lambda *a, **kw: types.SimpleNamespace(hash=lambda x: x, verify=lambda *a, **kw: True)
    ),
)

import importlib

from fastapi import HTTPException
import pytest

# 其他 api 测试在模块加载期把 app.api.deps stub 成 SimpleNamespace，
# 这里强制清理后再导入真实模块
sys.modules.pop("app.api.deps", None)

import app.api as api_package

if hasattr(api_package, "deps"):
    delattr(api_package, "deps")
deps = importlib.import_module("app.api.deps")
_real_get_current_user = deps.get_current_user
from app.models.bootstrap import load_all_models
from app.models.user import User, UserRole
from app.models.user_project import ProjectRole, role_satisfies

load_all_models()


class _FakeDB:
    """模拟 select(UserProject.role).where(user_id, project_id) 返回 scalar_one_or_none。"""

    def __init__(self, mapping: dict[tuple[int, int], ProjectRole] | None = None):
        self.mapping = mapping or {}
        self.audit_records: list[dict] = []
        self.projects: dict[int, object] = {}

    async def execute(self, stmt):
        # stmt = select(UserProject.role).where(user_id == X, project_id == Y)
        # 提取 where 中的常量比较值
        compiled = stmt.compile(compile_kwargs={"literal_binds": True})
        sql = str(compiled).lower()
        user_id = None
        project_id = None
        # 找 "user_id = N" 和 "project_id = N"
        import re

        m = re.search(r"user_projects\.user_id\s*=\s*(\d+)", sql)
        if m:
            user_id = int(m.group(1))
        m = re.search(r"user_projects\.project_id\s*=\s*(\d+)", sql)
        if m:
            project_id = int(m.group(1))
        role = self.mapping.get((user_id, project_id)) if user_id and project_id else None

        class _R:
            def scalar_one_or_none(self_inner):
                return role

        return _R()

    def add(self, obj):
        # 捕获写审计
        from app.models.audit import AuditLog

        if isinstance(obj, AuditLog):
            self.audit_records.append(
                {
                    "action": obj.action,
                    "resource_type": obj.resource_type,
                    "project_id": obj.project_id,
                    "user_id": obj.user_id,
                    "detail": obj.detail,
                }
            )

    async def flush(self):
        return None

    async def get(self, _model, project_id):
        return self.projects.get(project_id)


class _AuthDB:
    def __init__(self, user):
        self.user = user

    async def execute(self, _stmt):
        class _R:
            def scalar_one_or_none(self_inner):
                return self.user

        return _R()


def _user(role=UserRole.engineer, uid=10) -> User:
    return User(id=uid, username=f"u{uid}", email=f"u{uid}@x", hashed_password="x", role=role, is_active=True)


@pytest.fixture
def denied_audits(monkeypatch):
    records = []

    async def record_denial(**fields):
        records.append(fields)

    monkeypatch.setattr(deps, "write_access_denied_audit", record_denial)
    return records


def test_get_current_user_accepts_http_only_cookie(monkeypatch):
    user = _user(uid=11)
    monkeypatch.setattr(deps, "decode_token", lambda token: {"type": "access", "sub": user.username})
    request = types.SimpleNamespace(cookies={"atp_access_token": "cookie-token"}, headers={})

    result = asyncio.run(_real_get_current_user(request, None, _AuthDB(user)))

    assert result is user


def test_get_current_user_rejects_missing_credentials():
    request = types.SimpleNamespace(cookies={}, headers={})

    try:
        asyncio.run(_real_get_current_user(request, None, _AuthDB(_user())))
    except HTTPException as exc:
        assert exc.status_code == 401
    else:
        raise AssertionError("missing credentials should be rejected")


def test_role_rank_and_satisfies():
    assert role_satisfies(ProjectRole.owner, ProjectRole.viewer)
    assert role_satisfies(ProjectRole.editor, ProjectRole.viewer)
    assert role_satisfies(ProjectRole.editor, ProjectRole.editor)
    assert not role_satisfies(ProjectRole.viewer, ProjectRole.editor)
    assert not role_satisfies(ProjectRole.editor, ProjectRole.owner)


def test_get_project_role_admin_returns_owner_without_lookup():
    db = _FakeDB()  # 即便无 UserProject 记录
    user = _user(role=UserRole.admin, uid=1)
    role = asyncio.run(deps.get_project_role(db, user, project_id=99))
    assert role == ProjectRole.owner


def test_get_project_role_returns_assigned_role():
    db = _FakeDB({(10, 5): ProjectRole.editor})
    user = _user(uid=10)
    assert asyncio.run(deps.get_project_role(db, user, project_id=5)) == ProjectRole.editor


def test_get_project_role_returns_none_when_not_member():
    db = _FakeDB({(10, 5): ProjectRole.editor})
    user = _user(uid=10)
    assert asyncio.run(deps.get_project_role(db, user, project_id=999)) is None


def test_get_project_role_caps_readonly_api_key_at_viewer():
    db = _FakeDB({(10, 5): ProjectRole.owner})
    readonly_principal = _user(role=UserRole.viewer, uid=10)
    assert asyncio.run(deps.get_project_role(db, readonly_principal, project_id=5)) == ProjectRole.viewer


def test_require_project_access_passes_for_admin():
    db = _FakeDB()
    admin = _user(role=UserRole.admin, uid=1)
    checker = deps.require_project_access(ProjectRole.owner)
    result = asyncio.run(checker(project_id=99, current_user=admin, db=db))
    assert result is admin
    assert db.audit_records == []


def test_require_project_access_passes_when_role_sufficient():
    db = _FakeDB({(10, 5): ProjectRole.editor})
    user = _user(uid=10)
    checker = deps.require_project_access(ProjectRole.editor)
    result = asyncio.run(checker(project_id=5, current_user=user, db=db))
    assert result is user
    assert db.audit_records == []


def test_require_project_access_denies_lower_role_and_writes_audit(denied_audits):
    db = _FakeDB({(10, 5): ProjectRole.viewer})
    user = _user(uid=10)
    checker = deps.require_project_access(ProjectRole.editor)
    raised = False
    try:
        asyncio.run(checker(project_id=5, current_user=user, db=db))
    except HTTPException as exc:
        raised = True
        assert exc.status_code == 403
    assert raised
    assert len(denied_audits) == 1
    record = denied_audits[0]
    assert record["project_id"] == 5
    assert record["user_id"] == 10
    assert "min_role=editor" in record["detail"]
    assert db.audit_records == []


def test_require_project_access_denies_non_member(denied_audits):
    db = _FakeDB()  # 无任何成员关系
    user = _user(uid=10)
    checker = deps.require_project_access(ProjectRole.viewer)
    raised = False
    try:
        asyncio.run(checker(project_id=5, current_user=user, db=db))
    except HTTPException as exc:
        raised = True
        assert exc.status_code == 403
    assert raised
    assert denied_audits[0]["detail"].endswith("actual=none")
    assert db.audit_records == []


def test_assert_project_access_works_outside_path_param():
    db = _FakeDB({(10, 5): ProjectRole.owner})
    user = _user(uid=10)
    asyncio.run(deps.assert_project_access(db, user, project_id=5, min_role=ProjectRole.editor))
    assert db.audit_records == []


def test_assert_project_access_denies_and_writes_audit(denied_audits):
    db = _FakeDB()
    user = _user(uid=10)
    raised = False
    try:
        asyncio.run(deps.assert_project_access(db, user, project_id=5, min_role=ProjectRole.viewer))
    except HTTPException as exc:
        raised = True
        assert exc.status_code == 403
    assert raised
    assert len(denied_audits) == 1
    assert db.audit_records == []


@pytest.mark.parametrize("via_path_dependency", [False, True])
def test_denied_audit_commits_separately_without_committing_request(monkeypatch, via_path_dependency):
    from app.services import audit

    class _AuditDB:
        def __init__(self):
            self.added = []
            self.commits = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def add(self, row):
            self.added.append(row)

        async def commit(self):
            self.commits += 1

    audit_db = _AuditDB()
    monkeypatch.setattr(audit, "AsyncSessionLocal", lambda: audit_db)
    request_db = _FakeDB()
    request_db.staged_business_write = object()
    user = _user(uid=10)

    with pytest.raises(HTTPException) as exc:
        if via_path_dependency:
            checker = deps.require_project_access(ProjectRole.viewer)
            asyncio.run(checker(project_id=5, current_user=user, db=request_db))
        else:
            asyncio.run(deps.assert_project_access(request_db, user, project_id=5))

    assert exc.value.status_code == 403
    assert audit_db.commits == 1
    assert len(audit_db.added) == 1
    assert audit_db.added[0].action == "access_denied"
    assert audit_db.added[0].project_id == 5
    assert audit_db.added[0].user_id == 10
    assert request_db.audit_records == []
    assert request_db.staged_business_write is not None


def test_assert_project_access_blocks_writes_to_archived_project():
    db = _FakeDB({(10, 5): ProjectRole.editor})
    db.projects[5] = types.SimpleNamespace(status="archived")
    user = _user(uid=10)

    try:
        asyncio.run(deps.assert_project_access(db, user, project_id=5, min_role=ProjectRole.editor))
    except HTTPException as exc:
        assert exc.status_code == 409
        assert "archived" in exc.detail
    else:
        raise AssertionError("archived project must reject editor writes")


def test_assert_project_access_keeps_archived_project_readable():
    db = _FakeDB({(10, 5): ProjectRole.viewer})
    db.projects[5] = types.SimpleNamespace(status="archived")
    asyncio.run(deps.assert_project_access(db, _user(uid=10), project_id=5, min_role=ProjectRole.viewer))


def test_require_project_writable_access_rejects_archived_project():
    db = _FakeDB({(10, 5): ProjectRole.editor})
    db.projects[5] = types.SimpleNamespace(status="archived")
    checker = deps.require_project_writable_access(ProjectRole.editor)

    try:
        asyncio.run(checker(project_id=5, current_user=_user(uid=10), db=db))
    except HTTPException as exc:
        assert exc.status_code == 409
    else:
        raise AssertionError("writable dependency must reject archived project")
