"""P3.A Celery 任务包装层测试：成功路径 + 异常吞掉不抛。

任务在导入时绑定 celery_app。为了让本文件在整包运行和单独运行下都稳定，
每个用例先把 ``app.worker.celery_app`` 替换成假实现，再重新导入任务模块，
避免依赖其他测试文件的导入顺序。
"""

import importlib
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class _FakeCelery:
    def task(self, *a, **kw):
        def deco(fn):
            return fn

        return deco


@pytest.fixture
def tasks_healing(monkeypatch):
    fake_app = types.SimpleNamespace(celery_app=_FakeCelery())
    monkeypatch.setitem(sys.modules, "app.worker.celery_app", fake_app)
    sys.modules.pop("app.worker.tasks_healing", None)
    module = importlib.import_module("app.worker.tasks_healing")
    monkeypatch.setitem(sys.modules, "app.worker.tasks_healing", module)
    return module


def test_diagnose_step_failure_invokes_run_diagnosis(monkeypatch, tasks_healing):
    from app.services import ai_healing
    import app.core.database as db_mod

    called: list[int] = []

    async def fake_run_diagnosis(_db, sid):
        called.append(sid)

    monkeypatch.setattr(ai_healing, "run_diagnosis", fake_run_diagnosis)

    # 替换 AsyncSessionLocal
    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    monkeypatch.setattr(db_mod, "AsyncSessionLocal", lambda: FakeSession())

    # bind=True：自身 self 是任意值
    tasks_healing.diagnose_step_failure(None, 42)

    assert called == [42]


def test_diagnose_step_failure_swallows_exceptions(monkeypatch, tasks_healing):
    from app.services import ai_healing
    import app.core.database as db_mod

    async def boom(_db, _sid):
        raise RuntimeError("LLM down")

    monkeypatch.setattr(ai_healing, "run_diagnosis", boom)

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    monkeypatch.setattr(db_mod, "AsyncSessionLocal", lambda: FakeSession())

    # 不抛
    tasks_healing.diagnose_step_failure(None, 99)
