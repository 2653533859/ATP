"""exports 路由与报告构建器的单元测试（JUnit XML / 聚合 HTML / PDF / 缓存）。

与 test_exports_e1.py（模板/封面/ZIP）互补；本文件聚焦三级 JUnit 导出、
suite/plan 聚合报告构建、HTML 缓存命中路径与 PDF 路由。
"""

import asyncio
from datetime import datetime, timezone
import sys
import types
import xml.etree.ElementTree as ET

import pytest


from fastapi import HTTPException  # noqa: E402

from app.api.v1 import exports as exports_mod  # noqa: E402
from app.models.bootstrap import load_all_models  # noqa: E402

load_all_models()

from app.models.case import RunStatus  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_report_rendering_from_access_checks(monkeypatch):
    async def allow(*_args, **_kwargs):
        return None

    monkeypatch.setattr(exports_mod, "_assert_test_run_access", allow)
    monkeypatch.setattr(exports_mod, "_assert_suite_run_access", allow)
    monkeypatch.setattr(exports_mod, "_assert_plan_run_access", allow)


class _Obj(types.SimpleNamespace):
    def __getattr__(self, name):
        return None


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


def _batch_pk_lookup(query):
    """识别 select(Model).where(Model.id.in_(ids)) 形态的批量主键查询，返回 (模型名, ids)；其它查询返回 None。"""
    where = getattr(query, "whereclause", None)
    if where is None or getattr(where.operator, "__name__", "") != "in_op" or where.left.name != "id":
        return None
    return query.column_descriptions[0]["entity"].__name__, list(where.right.value)


class _FakeDB:
    def __init__(self, objects=None, step_rows=None):
        self.objects = dict(objects or {})
        self.step_rows = list(step_rows or [])
        self.get_calls = []
        self.batch_queries = []

    async def get(self, model, pk):
        self.get_calls.append((model.__name__, pk))
        return self.objects.get((model.__name__, pk))

    async def execute(self, query):
        batch = _batch_pk_lookup(query)
        if batch is None:
            return _FakeResult(self.step_rows)
        model_name, ids = batch
        self.batch_queries.append((model_name, ids))
        # 与真实 IN 查询一致：只返回存在的行，且不保证按入参顺序返回。
        rows = [self.objects[(model_name, pk)] for pk in reversed(ids) if (model_name, pk) in self.objects]
        return _FakeResult(rows)


def _step(idx, status, name=None, error=None, duration=1500, run_id=1):
    return _Obj(
        run_id=run_id,
        step_index=idx,
        name=name or f"步骤{idx}",
        status=status,
        error_message=error,
        duration_ms=duration,
    )


# ── run 级 JUnit ────────────────────────────────────────────


def test_export_run_junit_404():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(exports_mod.export_run_junit(404, db=_FakeDB()))
    assert exc.value.status_code == 404


def test_export_run_junit_renders_step_outcomes():
    run = _Obj(id=1, status=RunStatus.failed, duration_ms=4000, error_message=None)
    steps = [
        _step(0, RunStatus.passed),
        _step(1, RunStatus.failed, error="断言失败"),
        _step(2, RunStatus.error, error="连接异常"),
        _step(3, RunStatus.skipped),
    ]
    db = _FakeDB({("TestRun", 1): run}, step_rows=steps)

    response = asyncio.run(exports_mod.export_run_junit(1, db=db))

    root = ET.fromstring(response.body)
    suite = root.find("testsuite")
    assert suite.get("tests") == "4" and suite.get("failures") == "1" and suite.get("errors") == "1"
    cases = suite.findall("testcase")
    assert cases[1].find("failure").get("message") == "断言失败"
    assert cases[2].find("error").get("message") == "连接异常"
    assert cases[3].find("skipped") is not None
    assert "run-1-junit.xml" in response.headers["Content-Disposition"]


def test_export_run_junit_renders_android_matrix_children():
    run = _Obj(
        id=3,
        status=RunStatus.failed,
        duration_ms=4000,
        error_message=None,
        result_summary={
            "device_matrix_results": [
                {"serial": "emu-1", "status": "passed", "duration_ms": 100},
                {"serial": "emu-2", "status": "failed", "duration_ms": 200, "error": "断言失败"},
            ]
        },
    )
    db = _FakeDB({("TestRun", 3): run}, step_rows=[])

    response = asyncio.run(exports_mod.export_run_junit(3, db=db))

    suite = ET.fromstring(response.body).find("testsuite")
    assert suite.get("tests") == "2"
    assert suite.get("failures") == "1"
    assert suite.get("errors") == "0"
    cases = suite.findall("testcase")
    assert [case.get("name") for case in cases] == ["emu-1", "emu-2"]
    assert cases[1].find("failure").get("message") == "断言失败"


def test_export_run_junit_sanitizes_control_chars_in_step_name_and_matrix_serial():
    step_run = _Obj(id=10, status=RunStatus.passed, duration_ms=100, error_message=None)
    db_step = _FakeDB(
        {("TestRun", 10): step_run}, step_rows=[_step(0, RunStatus.passed, name="登录\x07步骤\x1b", run_id=10)]
    )
    step_xml = asyncio.run(exports_mod.export_run_junit(10, db=db_step)).body
    step_root = ET.fromstring(step_xml)
    assert step_root.find("testsuite/testcase").get("name") == "登录步骤"

    matrix_run = _Obj(
        id=11,
        status=RunStatus.passed,
        duration_ms=100,
        error_message=None,
        result_summary={"device_matrix_results": [{"serial": "emu-\x071", "status": "passed", "duration_ms": 50}]},
    )
    db_matrix = _FakeDB({("TestRun", 11): matrix_run}, step_rows=[])
    matrix_xml = asyncio.run(exports_mod.export_run_junit(11, db=db_matrix)).body
    matrix_root = ET.fromstring(matrix_xml)
    assert matrix_root.find("testsuite/testcase").get("name") == "emu-1"


@pytest.mark.parametrize(
    ("run_status", "element"),
    [
        (RunStatus.failed, "failure"),
        (RunStatus.error, "error"),
        (RunStatus.skipped, "skipped"),
        (RunStatus.cancelled, "error"),
    ],
)
def test_export_run_junit_synthesizes_case_for_stepless_runs(run_status, element):
    run = _Obj(id=2, status=run_status, duration_ms=100, error_message="run 级失败")
    db = _FakeDB({("TestRun", 2): run}, step_rows=[])

    response = asyncio.run(exports_mod.export_run_junit(2, db=db))

    root = ET.fromstring(response.body)
    suite = root.find("testsuite")
    assert suite.get("tests") == "1"
    testcase = suite.find("testcase")
    assert testcase.find(element) is not None


# ── suite 级 JUnit ──────────────────────────────────────────


def test_export_suite_run_junit_404():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(exports_mod.export_suite_run_junit(404, db=_FakeDB()))
    assert exc.value.status_code == 404


@pytest.mark.parametrize(
    ("duration_ms", "html_duration", "junit_seconds"),
    [(None, "-", None), (0, "0.0s", "0.000"), (43, "43 ms", "0.043"), (1500, "1.5s", "1.500")],
)
def test_dataset_parent_duration_survives_individual_and_group_exports(duration_ms, html_duration, junit_seconds):
    parent = _Obj(id=11, status=RunStatus.passed, duration_ms=duration_ms, result_summary={"iteration_total": 2})
    suite = _Obj(
        id=5,
        status=RunStatus.passed,
        duration_ms=5000,
        case_run_ids=[{"case_id": 1, "status": "passed", "run_id": 11}],
    )
    db = _FakeDB({("TestRun", 11): parent, ("SuiteRun", 5): suite})
    single = asyncio.run(exports_mod._build_report_html(parent, [], "双行参数", case_type="api"))
    grouped = asyncio.run(exports_mod._build_suite_run_report_html(db, suite))
    assert f"<th>耗时</th><td>{html_duration}</td>" in single
    assert f"<td>{html_duration}</td>" in grouped
    actual = ET.fromstring(asyncio.run(exports_mod.export_run_junit(11, db=db)).body).find("testsuite")
    included = ET.fromstring(asyncio.run(exports_mod.export_suite_run_junit(5, db=db)).body).find("testsuite/testcase")
    assert actual.get("time") == included.get("time") == junit_seconds


def test_export_suite_run_junit_uses_summary_and_actual_durations():
    suite_run = _Obj(
        id=5,
        duration_ms=9000,
        result_summary={"total": 3, "failed": 1, "error": 1},
        case_run_ids=[
            {"case_id": 1, "case_name": "登录", "status": "passed", "run_id": 11},
            {"case_id": 2, "case_name": "下单", "status": "failed", "run_id": None, "error": "断言"},
            {"case_id": 3, "status": "skipped"},
        ],
    )
    actual_run = _Obj(id=11, duration_ms=2000)
    db = _FakeDB({("SuiteRun", 5): suite_run, ("TestRun", 11): actual_run})

    response = asyncio.run(exports_mod.export_suite_run_junit(5, db=db))

    # TestRun 走一次批量查询，不再逐条 db.get（N+1）。
    assert db.get_calls == [("SuiteRun", 5)]
    assert db.batch_queries == [("TestRun", [11])]
    suite = ET.fromstring(response.body).find("testsuite")
    assert suite.get("tests") == "3" and suite.get("failures") == "1"
    cases = suite.findall("testcase")
    assert cases[0].get("time") == "2.000"
    assert cases[1].find("failure").get("message") == "断言"
    assert cases[2].get("name") == "Case-3"
    assert cases[2].find("skipped") is not None


def test_export_suite_run_junit_batch_keeps_item_order_and_tolerates_missing_runs():
    suite_run = _Obj(
        id=5,
        case_run_ids=[
            {"case_id": 1, "status": "passed", "run_id": 13},
            {"case_id": 2, "status": "passed", "run_id": 404},  # TestRun 已被清理 → 耗时按 0
            {"case_id": 3, "status": "passed", "run_id": 11},
            {"case_id": 4, "status": "passed", "run_id": 13},  # 重复引用同一条 TestRun
        ],
    )
    db = _FakeDB(
        {
            ("SuiteRun", 5): suite_run,
            ("TestRun", 11): _Obj(id=11, duration_ms=1000),
            ("TestRun", 13): _Obj(id=13, duration_ms=3000),
        }
    )

    response = asyncio.run(exports_mod.export_suite_run_junit(5, db=db))

    assert db.batch_queries == [("TestRun", [13, 404, 11])]
    cases = ET.fromstring(response.body).find("testsuite").findall("testcase")
    assert [(c.get("name"), c.get("time")) for c in cases] == [
        ("Case-1", "3.000"),
        ("Case-2", "0.000"),
        ("Case-3", "1.000"),
        ("Case-4", "3.000"),
    ]


# ── plan 级 JUnit ───────────────────────────────────────────


def test_plan_junit_counts_rendered_cases_and_preserves_skip_reason():
    plan = _Obj(
        id=7,
        suite_run_ids=[{"suite_id": 1, "suite_run_id": 3}, {"suite_id": 2, "status": "skipped", "error": "策略早停"}],
    )
    sr = _Obj(
        id=3,
        case_run_ids=[{"case_id": 1, "status": "cancelled", "error": None}, {"case_id": 2, "status": "skipped"}],
        result_summary={"total": 99},
    )
    db = _FakeDB({("PlanRun", 7): plan, ("SuiteRun", 3): sr})
    root = ET.fromstring(asyncio.run(exports_mod.export_plan_run_junit(7, db=db)).body)
    first, second = root.findall("testsuite")
    for suite in [first, second]:
        assert int(suite.get("tests")) == len(suite.findall("testcase"))
        for key, tag in [("errors", "error"), ("failures", "failure"), ("skipped", "skipped")]:
            assert int(suite.get(key)) == len(suite.findall("testcase/" + tag))
    assert first.get("errors") == "1" and first.get("skipped") == "1"
    assert second.get("errors") == "0" and second.find("testcase/skipped").get("message") == "策略早停"


def test_group_cancellation_exports_skips_without_synthetic_errors_or_double_counting():
    suite = _Obj(
        id=44,
        status="cancelled",
        duration_ms=24000,
        error_message="用户取消了套件执行",
        case_run_ids=[
            {"case_id": 1, "status": "passed"},
            {"case_id": 2, "status": "passed"},
            {"case_id": 3, "status": "cancelled", "error": "套件已取消", "suite_cancel_requested": True},
            {"case_id": 4, "status": "skipped", "error": "用户请求取消"},
        ],
    )
    plan = _Obj(id=28, status="cancelled", suite_run_ids=[{"suite_id": 1, "suite_run_id": 44}])
    db = _FakeDB({("PlanRun", 28): plan, ("SuiteRun", 44): suite})
    for response in (
        asyncio.run(exports_mod.export_suite_run_junit(44, db=db)),
        asyncio.run(exports_mod.export_plan_run_junit(28, db=db)),
    ):
        root = ET.fromstring(response.body)
        assert len(root.findall(".//testcase")) == 4
        assert root.find("testsuite").get("skipped") == "2" and root.find("testsuite").get("errors") == "0"
    html = asyncio.run(exports_mod._build_suite_run_report_html(db, suite))
    assert '<div class="label">跳过</div><div class="value">2</div>' in html
    suite.case_run_ids = []
    empty = ET.fromstring(asyncio.run(exports_mod.export_suite_run_junit(44, db=db)).body)
    assert empty.find("testsuite").get("skipped") == "1" and empty.find(".//error") is None


def test_export_plan_run_junit_404():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(exports_mod.export_plan_run_junit(404, db=_FakeDB()))
    assert exc.value.status_code == 404


def test_export_plan_run_junit_covers_missing_and_real_suites():
    plan_run = _Obj(
        id=7,
        suite_run_ids=[
            {"suite_id": 1, "suite_name": "冒烟", "suite_run_id": None, "error": "套件不存在"},
            {"suite_id": 2, "suite_name": "回归", "suite_run_id": 21},
            {"suite_id": 3, "suite_name": "幽灵", "suite_run_id": 99},  # SuiteRun 查不到 → 跳过
        ],
    )
    suite_run = _Obj(
        id=21,
        duration_ms=5000,
        result_summary={"total": 2, "failed": 1, "error": 0},
        case_run_ids=[
            {"case_id": 1, "case_name": "登录", "status": "failed", "run_id": 31, "error": "超时"},
            {"case_id": 2, "case_name": "登出", "status": "passed"},
        ],
    )
    db = _FakeDB({("PlanRun", 7): plan_run, ("SuiteRun", 21): suite_run, ("TestRun", 31): _Obj(id=31, duration_ms=800)})

    response = asyncio.run(exports_mod.export_plan_run_junit(7, db=db))

    # SuiteRun / TestRun 各一次批量查询，不再逐条 db.get（N+1）。
    assert db.get_calls == [("PlanRun", 7)]
    assert db.batch_queries == [("SuiteRun", [21, 99]), ("TestRun", [31])]
    root = ET.fromstring(response.body)
    suites = root.findall("testsuite")
    assert len(suites) == 2  # 幽灵套件被跳过
    assert suites[0].get("name") == "冒烟" and suites[0].get("errors") == "1"
    assert suites[0].find("testcase").find("error").get("message") == "套件不存在"
    regression_cases = suites[1].findall("testcase")
    assert regression_cases[0].find("failure").get("message") == "超时"
    assert regression_cases[0].get("time") == "0.800"


# ── 纯 helper ───────────────────────────────────────────────


def test_normalize_status_format_duration_and_merge_summary():
    from app.services import group_reports

    assert group_reports.normalize_status(RunStatus.passed) == "passed"
    assert group_reports.normalize_status(None) == "pending"
    assert group_reports.format_duration(None) == "-"
    assert group_reports.format_duration(42) == "42 ms"
    assert group_reports.format_duration(2500) == "2.5s"
    assert group_reports.format_duration("oops") == "-"
    assert group_reports.merge_summary(None, 4) == {"total": 4, "passed": 0, "failed": 0, "error": 0, "skipped": 0}
    assert group_reports.merge_summary({"total": 0, "passed": 2, "skipped": 1}, 3) == {
        "total": 3,
        "skipped": 1,
        "passed": 2,
        "failed": 0,
        "error": 0,
    }


def test_report_cache_read_write_swallow_storage_errors(monkeypatch):
    def broken_read(_name):
        raise RuntimeError("minio down")

    monkeypatch.setattr(exports_mod, "read_bytes", broken_read)
    assert exports_mod._try_read_cached_report("reports/x.html") is None

    def broken_upload(*_a, **_kw):
        raise RuntimeError("minio down")

    monkeypatch.setattr(sys.modules["app.core.minio_client"], "upload_bytes", broken_upload, raising=False)
    exports_mod._try_write_cached_report("reports/x.html", "<html/>")  # 不抛异常即通过


# ── 聚合报告 HTML ───────────────────────────────────────────


def _dt():
    return datetime(2026, 7, 10, 8, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("scope", ["suite", "plan"])
@pytest.mark.parametrize(
    "created_at",
    [
        datetime.fromisoformat("2026-12-26T16:30:11+00:00"),
        datetime.fromisoformat("2026-12-27T00:30:11+08:00"),
        datetime.fromisoformat("2026-12-26T11:30:11-05:00"),
        datetime(2026, 12, 26, 16, 30, 11),
    ],
)
def test_group_report_labels_trigger_and_generation_in_utc8(scope, created_at):
    run = _Obj(id=24, plan_id=16, suite_id=14, status="passed", duration_ms=43, created_at=created_at)
    build = exports_mod._build_suite_run_report_html if scope == "suite" else exports_mod._build_plan_run_report_html
    html = asyncio.run(build(_FakeDB(), run))
    assert "2026-12-27 00:30:11 (UTC+8)" in html
    assert html.count("(UTC+8)") == 2
    assert "43 ms" in html


def test_build_suite_run_report_html_renders_case_rows():
    suite_run = _Obj(
        id=5,
        suite_id=2,
        status=RunStatus.failed,
        duration_ms=9000,
        created_at=_dt(),
        error_message=None,
        result_summary={"total": 2, "passed": 1, "failed": 1, "error": 0},
        case_run_ids=[
            {"case_id": 1, "case_name": "登录", "status": "passed", "run_id": 11},
            {"case_id": 2, "case_name": "下单", "status": "failed", "error": "价格断言不符"},
        ],
    )
    db = _FakeDB({("TestRun", 11): _Obj(id=11, duration_ms=1200, environment="staging")})

    html = asyncio.run(exports_mod._build_suite_run_report_html(db, suite_run))

    assert db.get_calls == []
    assert db.batch_queries == [("TestRun", [11])]
    assert "套件执行报告 #5" in html
    assert "登录" in html and "staging" in html
    assert "价格断言不符" in html


def test_build_plan_run_report_html_aggregates_suites():
    plan_run = _Obj(
        id=9,
        plan_id=3,
        status=RunStatus.failed,
        duration_ms=20000,
        created_at=_dt(),
        suite_run_ids=[
            {"suite_id": 2, "suite_name": "回归", "suite_run_id": 21},
            {"suite_id": 4, "suite_name": "缺失", "suite_run_id": None, "error": "套件不存在"},
        ],
    )
    suite_run = _Obj(
        id=21,
        status=RunStatus.failed,
        duration_ms=5000,
        error_message=None,
        result_summary={"total": 2, "passed": 1, "failed": 1, "error": 0},
        case_run_ids=[
            {"case_id": 1, "case_name": "登录", "status": "passed", "run_id": 31, "duration_ms": 700},
            {"case_id": 2, "case_name": "支付", "status": "failed", "error": "500"},
        ],
    )
    db = _FakeDB({("SuiteRun", 21): suite_run, ("TestRun", 31): _Obj(id=31, environment="prod-like")})

    html = asyncio.run(exports_mod._build_plan_run_report_html(db, plan_run))

    assert db.get_calls == []
    assert db.batch_queries == [("SuiteRun", [21]), ("TestRun", [31])]
    assert "计划执行报告 #9" in html
    assert "回归" in html and "缺失" in html
    assert "套件不存在" in html
    assert "prod-like" in html


# ── HTML/PDF 路由 ───────────────────────────────────────────


def _run_with_case_db(run_id=1):
    run = _Obj(id=run_id, case_id=10, status=RunStatus.passed, duration_ms=1000, updated_at=_dt(), created_at=_dt())
    case = _Obj(id=10, name="登录用例", case_type=types.SimpleNamespace(value="api"))
    return run, _FakeDB({("TestRun", run_id): run, ("TestCase", 10): case}, step_rows=[])


def test_export_run_html_cache_hit_short_circuits(monkeypatch):
    run, db = _run_with_case_db()
    monkeypatch.setattr(exports_mod, "_try_read_cached_report", lambda _name: b"<html>cached</html>")

    response = asyncio.run(exports_mod.export_run_html(1, db=db))

    assert response.headers["X-Atp-Cache"] == "hit"
    assert response.body == b"<html>cached</html>"


def test_export_run_html_cache_miss_builds_and_writes(monkeypatch):
    run, db = _run_with_case_db()
    written = {}
    monkeypatch.setattr(exports_mod, "_try_read_cached_report", lambda _name: None)
    monkeypatch.setattr(exports_mod, "_try_write_cached_report", lambda name, html: written.update({name: html}))

    response = asyncio.run(exports_mod.export_run_html(1, db=db))

    assert response.headers["X-Atp-Cache"] == "miss"
    assert "登录用例" in list(written.values())[0]


def test_export_run_html_404():
    with pytest.raises(HTTPException):
        asyncio.run(exports_mod.export_run_html(404, db=_FakeDB()))


def test_export_run_pdf_renders_via_playwright_boundary(monkeypatch):
    _run, db = _run_with_case_db(3)

    async def fake_render(html):
        assert "登录用例" in html
        return b"%PDF-fake"

    monkeypatch.setattr(exports_mod, "_render_pdf_from_html", fake_render)

    response = asyncio.run(exports_mod.export_run_pdf(3, db=db))

    assert response.body == b"%PDF-fake"
    assert response.media_type == "application/pdf"

    with pytest.raises(HTTPException):
        asyncio.run(exports_mod.export_run_pdf(404, db=_FakeDB()))


def test_suite_and_plan_html_pdf_routes(monkeypatch):
    suite_run = _Obj(id=5, suite_id=2, status=RunStatus.passed, duration_ms=100, created_at=_dt(), case_run_ids=[])
    plan_run = _Obj(id=9, plan_id=3, status=RunStatus.passed, duration_ms=100, created_at=_dt(), suite_run_ids=[])
    db = _FakeDB({("SuiteRun", 5): suite_run, ("PlanRun", 9): plan_run})

    async def fake_render(_html):
        return b"%PDF-agg"

    monkeypatch.setattr(exports_mod, "_render_pdf_from_html", fake_render)

    assert b"#5" in asyncio.run(exports_mod.export_suite_run_html(5, db=db)).body
    assert asyncio.run(exports_mod.export_suite_run_pdf(5, db=db)).body == b"%PDF-agg"
    assert b"#9" in asyncio.run(exports_mod.export_plan_run_html(9, db=db)).body
    assert asyncio.run(exports_mod.export_plan_run_pdf(9, db=db)).body == b"%PDF-agg"
    # 没有子运行 id 时不应发出批量查询。
    assert db.batch_queries == []

    for route in (
        exports_mod.export_suite_run_html,
        exports_mod.export_suite_run_pdf,
        exports_mod.export_plan_run_html,
        exports_mod.export_plan_run_pdf,
    ):
        with pytest.raises(HTTPException):
            asyncio.run(route(404, db=_FakeDB()))


def test_export_plan_run_junit_sanitizes_control_chars_and_handles_none_suite_name():
    from app.models.suite import SuiteRunStatus

    plan_run = _Obj(
        id=11,
        plan_id=4,
        suite_run_ids=[
            {"suite_id": 2, "suite_name": None, "suite_run_id": 22},
        ],
    )
    suite_run = _Obj(
        id=22,
        status=SuiteRunStatus.failed,
        duration_ms=100,
        error_message=None,
        case_run_ids=[
            {"case_id": 1, "case_name": "登录\x07", "status": "error", "error": "\x1b[31mboom\x1b[0m"},
        ],
    )
    db = _FakeDB({("PlanRun", 11): plan_run, ("SuiteRun", 22): suite_run})

    response = asyncio.run(exports_mod.export_plan_run_junit(11, db=db))
    root = ET.fromstring(response.body)
    ts = root.find("testsuite")
    assert ts.get("name") == "Suite-2"
    tc = ts.find("testcase")
    assert tc.get("name") == "登录"
    assert tc.find("error").get("message") == "[31mboom[0m"


def test_export_run_html_skips_cache_for_non_terminal_run(monkeypatch):
    run = _Obj(id=15, case_id=10, status=RunStatus.running, duration_ms=100, updated_at=_dt(), created_at=_dt())
    case = _Obj(id=10, name="执行中用例", case_type=types.SimpleNamespace(value="api"))
    db = _FakeDB({("TestRun", 15): run, ("TestCase", 10): case}, step_rows=[])
    reads = []
    writes = []
    monkeypatch.setattr(exports_mod, "_try_read_cached_report", lambda name: reads.append(name))
    monkeypatch.setattr(exports_mod, "_try_write_cached_report", lambda name, _html: writes.append(name))

    response = asyncio.run(exports_mod.export_run_html(15, db=db))
    assert response.headers["X-Atp-Cache"] == "miss"
    assert reads == [] and writes == []


def test_plan_junit_preserves_teardown_and_cancellation_after_passing_cases():
    plan = _Obj(id=8, status="failed", suite_run_ids=[{"suite_id": 1, "suite_run_id": 2}])
    suite = _Obj(
        id=2,
        status="failed",
        case_run_ids=[{"case_id": 1, "status": "passed"}],
        result_summary={"fixtures": {"status": "failed", "error": "teardown failed"}},
    )
    db = _FakeDB({("PlanRun", 8): plan, ("SuiteRun", 2): suite})
    root = ET.fromstring(asyncio.run(exports_mod.export_plan_run_junit(8, db=db)).body)
    assert len(root.findall("testsuite")) == 1
    assert root.find("testsuite").get("tests") == "2"
    assert root.find("testsuite").get("errors") == "1"
    assert root.find(".//error").get("message") == "teardown failed"

    suite.status = "passed"
    suite.result_summary = {}
    plan.status = "error"
    plan.error_message = "cancelled between batches"
    plan.suite_run_ids.append({"suite_id": 3, "status": "skipped"})
    root = ET.fromstring(asyncio.run(exports_mod.export_plan_run_junit(8, db=db)).body)
    assert [node.get("errors") for node in root] == ["0", "0", "1"]
    assert root[1].get("skipped") == "1"
    assert root[2].find("testcase/error").get("message") == plan.error_message


def _render_group_report(scope, summary, items):
    suite = _Obj(
        id=21,
        suite_id=2,
        status="failed",
        duration_ms=1000,
        created_at=_dt(),
        error_message=None,
        result_summary=summary,
        case_run_ids=items,
    )
    db = _FakeDB({("SuiteRun", 21): suite, ("TestRun", 31): _Obj(id=31, status="passed", duration_ms=9000)})
    if scope == "suite":
        return asyncio.run(exports_mod._build_suite_run_report_html(db, suite))
    plan = _Obj(
        id=9,
        plan_id=3,
        status="failed",
        duration_ms=2000,
        created_at=_dt(),
        suite_run_ids=[{"suite_id": 2, "suite_run_id": 21}],
    )
    return asyncio.run(exports_mod._build_plan_run_report_html(db, plan))


@pytest.mark.parametrize("scope", ["plan", "suite"])
@pytest.mark.parametrize("summary", [{}, {"total": 4, "passed": 1}])
def test_report_recovers_missing_summary_from_details(scope, summary):
    html = _render_group_report(
        scope,
        summary,
        [
            {"case_id": 1, "run_id": 31, "status": None},
            {"case_id": 2, "status": "failed"},
            {"case_id": 3, "status": "cancelled"},
            {"case_id": 4, "status": "skipped"},
        ],
    )
    for label in ("通过", "失败", "错误", "跳过"):
        assert f'{label}</div><div class="value">1</div>' in html
    assert "<td>passed</td>" in html


@pytest.mark.parametrize("scope", ["plan", "suite"])
def test_report_preserves_zero_duration_and_explicit_summary(scope):
    html = _render_group_report(
        scope,
        {"total": 1, "passed": 0},
        [
            {"case_id": 1, "run_id": 31, "status": "passed", "duration_ms": 0},
        ],
    )
    assert "<td>0.0s</td>" in html
    assert '通过</div><div class="value">0</div>' in html
