"""web_executor 单元缝测试。

传输边界（subprocess.run 跑 pytest+Playwright、MinIO 下载/上传/presign）全部 fake；
脚本缺失/超时/无测试函数/报告解析→StepResult 落库→事件推送全走真实现。
"""

import asyncio
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# 其它测试可能把 app.core.minio_client 换成缺字段的 stub；导入执行器前补齐所需符号
_minio = sys.modules.setdefault("app.core.minio_client", types.SimpleNamespace())
for _name in ("download_file", "upload_file", "presigned_url"):
    if not hasattr(_minio, _name):
        setattr(_minio, _name, lambda *a, **kw: None)

from app.models.bootstrap import load_all_models  # noqa: E402
from app.models.case import RunStatus  # noqa: E402
from app.worker.executors import web_executor  # noqa: E402

load_all_models()


class _Obj(types.SimpleNamespace):
    def __getattr__(self, name):
        return None


class _FakeDB:
    def __init__(self):
        self.added = []
        self.commits = 0
        self._next_id = 5000

    def add(self, obj):
        if not getattr(obj, "id", None):
            obj.id = self._next_id
            self._next_id += 1
        self.added.append(obj)

    async def commit(self):
        self.commits += 1


@pytest.fixture()
def events(monkeypatch):
    recorded = []

    async def publish(run_id, payload):
        recorded.append(payload)

    from app.worker.executors import events as executor_events

    monkeypatch.setattr(executor_events, "publish_run_event", publish)
    return recorded


@pytest.fixture()
def healing(monkeypatch):
    calls = {"diagnosis": [], "run_healing": []}

    async def run_healing(_db, run):
        calls["run_healing"].append(run.id)

    monkeypatch.setattr(web_executor, "apply_healing_hook", lambda _step: False)
    monkeypatch.setattr(web_executor, "enqueue_diagnosis", lambda sid: calls["diagnosis"].append(sid))
    monkeypatch.setattr(web_executor, "maybe_enqueue_run_healing", run_healing)
    return calls


@pytest.fixture()
def fake_minio(monkeypatch):
    monkeypatch.setattr(web_executor, "is_cancel_requested", lambda _run_id: False)
    monkeypatch.setattr(web_executor, "clear_cancel_request", lambda _run_id: None)
    monkeypatch.setattr(web_executor, "download_file", lambda src, dst: Path(dst).write_text("# script"))
    monkeypatch.setattr(web_executor, "upload_file", lambda *a, **kw: None)
    monkeypatch.setattr(web_executor, "presigned_url", lambda obj: f"https://minio/{obj}")


def _run_stub():
    return _Obj(id=1, status=RunStatus.pending, result_summary=None)


def _install_subprocess(monkeypatch, *, report=None, stdout="", stderr="", timeout=False, returncode=0):
    """fake subprocess.run：把 report 写入 --json-report-file，返回带 stdout/stderr 的 proc。"""

    def fake_run(cmd, **kwargs):
        if timeout:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 60))
        if report is not None:
            report_path = next(a.split("=", 1)[1] for a in cmd if a.startswith("--json-report-file="))
            Path(report_path).write_text(json.dumps(report), encoding="utf-8")
        return _Obj(returncode=returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(web_executor.subprocess, "run", fake_run)


def test_web_executor_errors_when_script_missing(events, fake_minio):
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={}), {}))

    assert run.status is RunStatus.error
    assert "未上传脚本" in run.error_message
    assert events[-1] == {"type": "completed", "run_id": 1, "status": "error"}


def test_web_executor_marks_timeout_as_error(monkeypatch, events, fake_minio, healing):
    _install_subprocess(monkeypatch, timeout=True)
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py", "timeout": 5}), {}))

    assert run.status is RunStatus.error
    assert "超时" in run.error_message
    assert db.added[0].status is RunStatus.error


@pytest.mark.parametrize(
    "key, value",
    [
        ("browser_matrix", [{"browser": "firefox"}]),
        ("use_storage_state", "login"),
        ("save_storage_state", True),
    ],
)
def test_web_executor_rejects_unsupported_lowcode_config(monkeypatch, events, fake_minio, key, value):
    monkeypatch.setattr(web_executor, "download_file", lambda *_: pytest.fail("unexpected script download"))
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py", key: value}), {}))

    assert run.status is RunStatus.error
    assert key in run.error_message and "低代码模式" in run.error_message
    assert events[-1]["status"] == "error"


def test_web_executor_errors_when_no_test_functions(monkeypatch, events, fake_minio, healing):
    _install_subprocess(monkeypatch, report={"tests": []}, stderr="collected 0 items")
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py"}), {}))

    assert run.status is RunStatus.error
    assert "collected 0 items" in run.error_message
    assert events[-1]["status"] == "error"


def test_web_executor_maps_tests_to_steps_and_completes(monkeypatch, events, fake_minio, healing):
    report = {
        "tests": [
            {"nodeid": "test_case.py::test_login", "outcome": "passed", "duration": 1.5},
            {
                "nodeid": "test_case.py::test_checkout",
                "outcome": "failed",
                "duration": 2.0,
                "call": {"longrepr": "AssertionError: price mismatch"},
            },
            {"nodeid": "test_case.py::test_skip", "outcome": "skipped", "duration": 0.0},
        ]
    }
    _install_subprocess(monkeypatch, report=report, stdout="run output")
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(
        web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py", "browser": "firefox"}), {"BASE": "x"})
    )

    # 有失败 → run 整体 failed
    assert run.status is RunStatus.failed
    statuses = [s.status for s in db.added]
    assert statuses == [RunStatus.passed, RunStatus.failed, RunStatus.skipped]
    assert db.added[1].error_message == "AssertionError: price mismatch"
    assert db.added[0].response_data["stdout"] == "run output"
    assert [e["type"] for e in events] == ["step_result", "step_result", "step_result", "completed"]
    assert healing["run_healing"] == [1]


def test_web_executor_all_passed_marks_run_passed(monkeypatch, events, fake_minio, healing):
    report = {"tests": [{"nodeid": "test_case.py::test_ok", "outcome": "passed", "duration": 0.5}]}
    _install_subprocess(monkeypatch, report=report)
    db = _FakeDB()
    run = _run_stub()

    config = {"script_path": "s.py", "browser_matrix": [], "use_storage_state": False, "save_storage_state": None}
    asyncio.run(web_executor.run_web_case(db, run, _Obj(config=config), {}))

    assert run.status is RunStatus.passed
    assert events[-1]["status"] == "passed"


@pytest.mark.parametrize("returncode", [1, 2, -9])
def test_web_executor_reports_nonzero_exit_even_with_passing_results(
    monkeypatch, events, fake_minio, healing, returncode
):
    report = {"tests": [{"nodeid": "test_case.py::test_ok", "outcome": "passed"}]}
    _install_subprocess(monkeypatch, report=report, returncode=returncode)
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py"}), {}))

    assert db.added[0].status is RunStatus.passed
    assert run.status is RunStatus.error
    assert str(returncode) in run.error_message
    assert events[-1]["status"] == "error"


@pytest.mark.parametrize("failed_phase", ["setup", "teardown"])
def test_web_executor_reads_pytest_json_report_phase_fields(monkeypatch, events, fake_minio, healing, failed_phase):
    item = {
        "nodeid": "test_case.py::test_fixture",
        "outcome": "error",
        "setup": {"duration": 0.25},
        "call": {"duration": 0.50},
        "teardown": {"duration": 0.125},
    }
    item[failed_phase]["longrepr"] = f"{failed_phase} fixture failed"
    _install_subprocess(monkeypatch, report={"tests": [item]}, returncode=1)
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py"}), {}))

    step = db.added[0]
    assert step.status is RunStatus.error
    assert step.duration_ms == 875
    assert step.error_message == f"{failed_phase} fixture failed"
    assert run.status is RunStatus.failed


def test_web_executor_enqueues_diagnosis_when_hook_requests(monkeypatch, events, fake_minio, healing):
    monkeypatch.setattr(web_executor, "apply_healing_hook", lambda _step: True)
    report = {"tests": [{"nodeid": "test_case.py::test_x", "outcome": "failed", "duration": 1.0}]}
    _install_subprocess(monkeypatch, report=report)
    db = _FakeDB()

    asyncio.run(web_executor.run_web_case(db, _run_stub(), _Obj(config={"script_path": "s.py"}), {}))

    assert healing["diagnosis"] == [db.added[0].id]


def test_web_executor_rejects_unsupported_browser(events, fake_minio, healing):
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py", "browser": "safari"}), {}))

    assert run.status is RunStatus.error
    assert "不支持的浏览器" in run.error_message
    assert events[-1]["status"] == "error"


def test_web_executor_safe_publish_swallows_redis_failure(monkeypatch):
    async def broken(_run_id, _payload):
        raise RuntimeError("redis down")

    from app.worker.executors import events as executor_events

    monkeypatch.setattr(executor_events, "publish_run_event", broken)
    asyncio.run(web_executor._safe_publish(1, {"type": "completed"}))


def test_web_executor_firefox_no_sandbox_and_nested_screenshots(monkeypatch, events, fake_minio, healing):
    captured_conftest: list[str] = []

    def fake_run(cmd, **kwargs):
        tmpdir = Path(kwargs["cwd"])
        captured_conftest.append((tmpdir / "conftest.py").read_text(encoding="utf-8"))
        out_dir = Path(next(a.split("=", 1)[1] for a in cmd if a.startswith("--output=")))
        nested = out_dir / "test-case-py-test-nested-firefox"
        nested.mkdir(parents=True, exist_ok=True)
        (nested / "test-finished-1.png").write_bytes(b"png")
        report_path = next(a.split("=", 1)[1] for a in cmd if a.startswith("--json-report-file="))
        Path(report_path).write_text(
            json.dumps({"tests": [{"nodeid": "test_case.py::test_nested", "outcome": "passed", "duration": 0.2}]}),
            encoding="utf-8",
        )
        return _Obj(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(web_executor.subprocess, "run", fake_run)
    db = _FakeDB()
    run = _run_stub()
    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py", "browser": "firefox"}), {}))

    assert run.status is RunStatus.passed
    assert "--no-sandbox" not in captured_conftest[0]
    assert db.added[0].screenshot_url == "https://minio/screenshots/runs/1/step_0.png"


def test_web_executor_cancels_when_cancel_requested(monkeypatch, events, fake_minio, healing):
    called: list[bool] = []
    monkeypatch.setattr(web_executor.subprocess, "run", lambda *a, **kw: called.append(True))
    monkeypatch.setattr(web_executor, "is_cancel_requested", lambda _rid: True)
    cleared: list[int] = []
    monkeypatch.setattr(web_executor, "clear_cancel_request", cleared.append)

    db = _FakeDB()
    run = _run_stub()
    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py"}), {}))

    assert not called
    assert run.status is RunStatus.cancelled
    assert cleared == [1]
    assert events[-1]["status"] == "cancelled"


def test_web_executor_popen_redirects_logs_to_files_and_kills_tree_on_cancel(monkeypatch, events, fake_minio, healing):
    cancel_checks = iter([False, True])
    monkeypatch.setattr(web_executor, "is_cancel_requested", lambda _rid: next(cancel_checks, True))
    monkeypatch.setattr(web_executor, "clear_cancel_request", lambda _rid: None)

    captured_popen_kwargs = {}

    class _FakePopen:
        def __init__(self, cmd, **kwargs):
            self.pid = 4242
            self.returncode = None
            captured_popen_kwargs.update(kwargs)
            self._polls = 0
            kwargs["stdout"].write("popen stdout ok\n")
            kwargs["stderr"].write("")

        def poll(self):
            self._polls += 1
            return self.returncode

        def terminate(self):
            self.returncode = -15

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            if self.returncode is None:
                self.returncode = 0
            return self.returncode

    monkeypatch.setattr(web_executor.subprocess, "run", web_executor._REAL_SUBPROCESS_RUN)
    monkeypatch.setattr(web_executor.subprocess, "Popen", _FakePopen)

    db = _FakeDB()
    run = _run_stub()
    asyncio.run(web_executor.run_web_case(db, run, _Obj(config={"script_path": "s.py", "timeout": 10}), {}))

    assert run.status is RunStatus.cancelled
    assert captured_popen_kwargs["stdout"] is not web_executor.subprocess.PIPE
    assert captured_popen_kwargs["stderr"] is not web_executor.subprocess.PIPE
    assert events[-1] == {"type": "completed", "run_id": 1, "status": "cancelled"}


def test_web_executor_conftest_stringifies_non_str_extra_vars(monkeypatch, events, fake_minio, healing):
    written_conftest: list[str] = []

    def capture_run(cmd, **kwargs):
        cwd = Path(kwargs["cwd"])
        written_conftest.append((cwd / "conftest.py").read_text(encoding="utf-8"))
        (cwd / "report.json").write_text('{"tests": []}', encoding="utf-8")
        return _Obj(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(web_executor.subprocess, "run", capture_run)
    db = _FakeDB()
    run = _run_stub()

    asyncio.run(
        web_executor.run_web_case(
            db,
            run,
            _Obj(config={"script_path": "s.py"}),
            {"STR_VAR": "ok", "PORT": 8080, "FLAG": True, "NONE_VAL": None, "META": {"nested": 1}},
        )
    )

    assert written_conftest
    content = written_conftest[0]
    assert "os.environ['STR_VAR'] = 'ok'" in content
    assert "os.environ['PORT'] = '8080'" in content
    assert "os.environ['FLAG'] = 'True'" in content
    assert "NONE_VAL" not in content
    assert "META" not in content
