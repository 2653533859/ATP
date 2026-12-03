"""scripts API 路由单元测试（Q15-05：此前 0%）。

直接调用路由函数：FakeDB 承载用例对象，MinIO 边界（ensure_bucket / upload_bytes /
read_bytes）按测试注入，大小限制、类型限制与 `case.config` 的读写走
真实现。重点在两条容易写错的地方：脚本路径必须落进 `case.config` 才能被执行器找到；
历史回滚必须保留脚本与依赖对应的内容。
"""

from __future__ import annotations

import asyncio
import sys
import types
from hashlib import sha256

import pytest
from fastapi import HTTPException

# `backend/tests/api/conftest.py` 会把 MinIO stub 的字段补齐，但那只在收集本目录时
# 跑一次；此后有若干测试文件直接 `sys.modules["app.core.minio_client"] = ...` 换成
# 更窄的 stub，于是本文件（按字母序在它们之后）导入被测路由时会因为缺 delete_file
# 而 ImportError。这里按仓库既有做法只补缺失符号，不覆盖已有值。
_minio = sys.modules.get("app.core.minio_client")
if _minio is not None:
    for _name, _value in (
        ("ensure_bucket", lambda *_a, **_kw: None),
        ("upload_bytes", lambda *_a, **_kw: None),
        ("read_bytes", lambda *_a, **_kw: b""),
    ):
        if not hasattr(_minio, _name):
            setattr(_minio, _name, _value)

from app.api.v1 import scripts as scripts_module  # noqa: E402
from app.models.bootstrap import load_all_models  # noqa: E402
from app.models.case import CaseStatus, CaseType, TestCase as Case  # noqa: E402

load_all_models()
_USER = types.SimpleNamespace(id=7)


class _FakeDB:
    def __init__(self, case=None):
        self._case = case
        self.commits = 0
        self.snapshots = []

    async def execute(self, statement):
        assert statement.is_update

    async def get(self, _model, _pk, **_options):
        return self._case

    def add(self, snapshot):
        self.snapshots.append(snapshot)

    async def commit(self):
        self.commits += 1


class _FakeUpload:
    def __init__(self, content: bytes):
        self._content = content

    async def read(self, _size: int = -1):
        return self._content


def _case(case_type=CaseType.web, config=None):
    return Case(
        id=5,
        case_type=case_type,
        config=config,
        name="Web 用例",
        status=CaseStatus.active,
        module_id=3,
        creator_id=_USER.id,
    )


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def minio(monkeypatch):
    """记录 MinIO 调用，默认成功。"""
    calls: dict = {"ensure": 0, "uploaded": [], "read": {}}

    monkeypatch.setattr(scripts_module, "ensure_bucket", lambda: calls.__setitem__("ensure", calls["ensure"] + 1))

    def upload(name, content, content_type=None):
        calls["uploaded"].append((name, content, content_type))
        calls["read"][name] = content

    monkeypatch.setattr(scripts_module, "upload_bytes", upload)
    monkeypatch.setattr(scripts_module, "read_bytes", lambda name: calls["read"].get(name, b""))

    async def allow_access(*_args, **_kwargs):
        return None

    async def next_version(db, _case_id):
        return len(db.snapshots) + 1

    monkeypatch.setattr(scripts_module, "_assert_case_script_access", allow_access)
    monkeypatch.setattr(scripts_module, "_next_snapshot_version", next_version)
    return calls


def _version_path(case_id, filename, body):
    return f"scripts/cases/{case_id}/versions/{sha256(body).hexdigest()}/{filename}"


def test_save_requirements_requires_exact_pins_and_records_path(minio):
    case = _case(config={"script_path": "scripts/cases/5/script.py"})
    db = _FakeDB(case)

    result = _run(
        scripts_module.save_script_requirements(
            5,
            scripts_module.ScriptRequirementsIn(content="requests==2.32.3\n# keep locked\n"),
            db,
            _USER,
        )
    )

    assert result["content"] == "requests==2.32.3\n"
    assert case.config["requirements_path"] == _version_path(5, "requirements.txt", b"requests==2.32.3\n")
    assert minio["uploaded"][-1][2] == "text/plain"


def test_save_requirements_rejects_unlocked_or_remote_dependencies(minio):
    for content in ("requests>=2\n", "https://example.test/pkg.whl\n", "-i https://index.test/simple\n"):
        with pytest.raises(HTTPException) as excinfo:
            _run(
                scripts_module.save_script_requirements(
                    5,
                    scripts_module.ScriptRequirementsIn(content=content),
                    _FakeDB(_case()),
                    _USER,
                )
            )
        assert excinfo.value.status_code == 422


def test_upload_stores_the_object_and_records_the_path_in_the_case_config(minio):
    case = _case(config={"browser": "chromium"})
    db = _FakeDB(case)

    result = _run(scripts_module.upload_script(5, _FakeUpload(b"print('hi')"), db, _USER))

    path = _version_path(5, "script.py", b"print('hi')")
    assert result == {"script_path": path, "size": 11}
    assert minio["ensure"] == 1, "上传前必须确保 bucket 存在，否则首次部署会失败"
    assert minio["uploaded"] == [(path, b"print('hi')", "text/x-python")]
    assert case.config == {"browser": "chromium", "script_path": path}
    assert db.snapshots[0].config == {"browser": "chromium"}
    assert db.commits == 1


def test_saving_new_content_creates_distinct_script_and_requirements_objects(minio):
    case = _case()
    db = _FakeDB(case)

    first = _run(scripts_module.upload_script(5, _FakeUpload(b"print(1)"), db, _USER))
    second = _run(scripts_module.upload_script(5, _FakeUpload(b"print(2)"), db, _USER))
    requirements = [
        _run(
            scripts_module.save_script_requirements(
                5, scripts_module.ScriptRequirementsIn(content=f"requests=={version}"), db, _USER
            )
        )["requirements_path"]
        for version in ("2.32.3", "2.32.4")
    ]

    assert first["script_path"] != second["script_path"]
    assert len(set(requirements)) == 2
    assert db.snapshots[1].config["script_path"] == first["script_path"]
    assert db.snapshots[-1].config["requirements_path"] == requirements[0]

    # 回滚加载历史 config 后，读取 API 仍能访问对应版本。
    case.config = {
        **db.snapshots[1].config,
        "requirements_path": db.snapshots[-1].config["requirements_path"],
    }
    assert _run(scripts_module.get_script(5, db, _USER))["content"] == "print(1)"
    assert _run(scripts_module.get_script_requirements(5, db, _USER))["content"] == "requests==2.32.3\n"


def test_upload_initializes_a_missing_config(minio):
    case = _case(config=None)

    _run(scripts_module.upload_script(5, _FakeUpload(b"x"), _FakeDB(case), _USER))

    assert case.config == {"script_path": _version_path(5, "script.py", b"x")}


def test_upload_rejects_a_missing_case(minio):
    with pytest.raises(HTTPException) as excinfo:
        _run(scripts_module.upload_script(5, _FakeUpload(b"x"), _FakeDB(None), _USER))

    assert excinfo.value.status_code == 404
    assert minio["uploaded"] == []


@pytest.mark.parametrize("case_type", [CaseType.api, CaseType.graphql, CaseType.websocket, CaseType.grpc])
def test_upload_rejects_non_script_case_types(minio, case_type):
    with pytest.raises(HTTPException) as excinfo:
        _run(scripts_module.upload_script(5, _FakeUpload(b"x"), _FakeDB(_case(case_type)), _USER))

    assert excinfo.value.status_code == 400
    assert minio["uploaded"] == [], "类型不符时不应产生 MinIO 对象"


@pytest.mark.parametrize("case_type", [CaseType.web, CaseType.android])
def test_upload_accepts_both_script_case_types(minio, case_type):
    _run(scripts_module.upload_script(5, _FakeUpload(b"x"), _FakeDB(_case(case_type)), _USER))

    assert len(minio["uploaded"]) == 1


def test_upload_enforces_the_one_megabyte_limit(minio):
    oversized = b"a" * (1 * 1024 * 1024 + 1)

    with pytest.raises(HTTPException) as excinfo:
        _run(scripts_module.upload_script(5, _FakeUpload(oversized), _FakeDB(_case()), _USER))

    assert excinfo.value.status_code == 413
    assert minio["uploaded"] == [], "超限文件不得落盘"


def test_upload_accepts_a_file_exactly_at_the_limit(minio):
    at_limit = b"a" * (1 * 1024 * 1024)

    result = _run(scripts_module.upload_script(5, _FakeUpload(at_limit), _FakeDB(_case()), _USER))

    assert result["size"] == 1 * 1024 * 1024


def test_get_returns_the_decoded_script(minio):
    minio["read"]["scripts/cases/5/script.py"] = "print('héllo')".encode("utf-8")
    case = _case(config={"script_path": "scripts/cases/5/script.py"})

    result = _run(scripts_module.get_script(5, _FakeDB(case), _USER))

    assert result == {
        "content": "print('héllo')",
        "exists": True,
        "script_path": "scripts/cases/5/script.py",
    }


def test_get_replaces_undecodable_bytes_instead_of_failing(monkeypatch, minio):
    monkeypatch.setattr(scripts_module, "read_bytes", lambda _name: b"\xff\xfe")
    case = _case(config={"script_path": "scripts/cases/5/script.py"})

    result = _run(scripts_module.get_script(5, _FakeDB(case), _USER))

    assert result["exists"] is True
    assert "�" in result["content"]


def test_get_reports_absent_when_no_script_was_uploaded(minio):
    for config in (None, {}, {"script_path": ""}):
        result = _run(scripts_module.get_script(5, _FakeDB(_case(config=config)), _USER))

        assert result == {"content": "", "exists": False}


def test_get_degrades_gracefully_when_minio_is_unreachable(monkeypatch, minio):
    """对象丢失或 MinIO 挂掉时返回 exists=False，而不是 500 把编辑器打崩。"""

    def boom(_name):
        raise RuntimeError("minio down")

    monkeypatch.setattr(scripts_module, "read_bytes", boom)
    case = _case(config={"script_path": "scripts/cases/5/script.py"})

    assert _run(scripts_module.get_script(5, _FakeDB(case), _USER)) == {"content": "", "exists": False}


def test_get_rejects_a_missing_case(minio):
    with pytest.raises(HTTPException) as excinfo:
        _run(scripts_module.get_script(5, _FakeDB(None), _USER))

    assert excinfo.value.status_code == 404


def test_delete_clears_config_references_and_preserves_historical_objects(minio):
    script_path = "scripts/cases/5/script.py"
    requirements_path = "scripts/cases/5/requirements.txt"
    minio["read"].update({script_path: b"print(1)", requirements_path: b"requests==2.32.3\n"})
    case = _case(config={"script_path": script_path, "requirements_path": requirements_path, "browser": "chromium"})
    db = _FakeDB(case)

    _run(scripts_module.delete_script(5, db, _USER))

    assert case.config == {"browser": "chromium"}
    assert db.snapshots[0].config["script_path"] == script_path
    assert db.snapshots[0].config["requirements_path"] == requirements_path
    assert minio["read"][script_path] == b"print(1)"
    assert minio["read"][requirements_path] == b"requests==2.32.3\n"
    assert db.commits == 1


def test_failed_upload_preserves_script_reference_and_history(monkeypatch, minio):
    def fail(*args, **kwargs):
        raise RuntimeError("upload failed")

    monkeypatch.setattr(scripts_module, "upload_bytes", fail)
    case = _case(config={"script_path": "scripts/cases/5/script.py"})
    db = _FakeDB(case)

    with pytest.raises(RuntimeError, match="upload failed"):
        _run(scripts_module.upload_script(5, _FakeUpload(b"print(2)"), db, _USER))

    assert case.config == {"script_path": "scripts/cases/5/script.py"}
    assert db.snapshots == []
    assert db.commits == 0


def test_delete_is_a_noop_without_a_script(minio):
    case = _case(config={})
    db = _FakeDB(case)

    _run(scripts_module.delete_script(5, db, _USER))

    assert db.commits == 0


def test_delete_rejects_a_missing_case(minio):
    with pytest.raises(HTTPException) as excinfo:
        _run(scripts_module.delete_script(5, _FakeDB(None), _USER))

    assert excinfo.value.status_code == 404
