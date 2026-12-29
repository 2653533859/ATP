"""单次导出按数据集子运行计数。使用实际数据库查询验证隔离、排序和渲染。"""

import importlib.util
import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import exports
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseType, RunStatus, StepResult, TestCase as Case, TestRun as Run
from app.models.project import Module
from app.models.user import UserRole
from app.models.user_project import ProjectRole, UserProject

VIEWER = SimpleNamespace(id=1, username="reader", role=UserRole.viewer)


def _iteration(run_id, index, status, ms, error=None, case_id=154):
    return Run(
        id=run_id,
        parent_run_id=452,
        case_id=case_id,
        triggered_by=1,
        iteration_index=index,
        iteration_data={"raw": "private-dataset-row"},
        status=status,
        duration_ms=ms,
        error_message=error,
    )


@pytest.fixture
def access_audit(monkeypatch):
    # 根 conftest 提供空权限桩，这里保留真实项目成员查询，仅替换审计写入。
    path = Path(__file__).resolve().parents[2] / "app" / "api" / "deps.py"
    spec = importlib.util.spec_from_file_location("_report_access_deps", path)
    assert spec and spec.loader
    deps = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(deps)
    audit = AsyncMock()
    monkeypatch.setattr(deps, "write_access_denied_audit", audit)
    monkeypatch.setattr(exports, "assert_project_access", deps.assert_project_access)
    return audit


@pytest_asyncio.fixture
async def report_db(access_audit):
    load_all_models()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                Base.metadata.create_all, tables=[m.__table__ for m in (Module, UserProject, Case, Run, StepResult)]
            )
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            db.add(Module(id=1, name="接口", project_id=124))
            db.add(UserProject(user_id=1, project_id=124, role=ProjectRole.viewer))
            db.add(
                Case(
                    id=154,
                    name="双行参数",
                    case_type=CaseType.api,
                    module_id=1,
                    creator_id=1,
                    case_code="A",
                    summary="",
                )
            )
            db.add(
                Run(
                    id=452,
                    case_id=154,
                    triggered_by=1,
                    status=RunStatus.passed,
                    result_summary={"iteration_total": 2, "iteration_passed": 2},
                    duration_ms=614,
                )
            )
            db.add(_iteration(453, 0, RunStatus.passed, 37))
            db.add(_iteration(454, 1, RunStatus.passed, 73))
            db.add(_iteration(455, 2, RunStatus.error, 99, "other-case", case_id=999))
            await db.commit()
            yield db
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_dataset_junit_one_case_per_iteration_preserves_parent_time(report_db):
    response = await exports.export_run_junit(452, db=report_db, user=VIEWER)
    suite = ET.fromstring(response.body).find("testsuite")
    assert suite.get("time") == "0.614"
    assert suite.get("tests") == "2"
    assert suite.get("errors") == suite.get("failures") == "0"
    assert [(tc.get("name"), tc.get("time")) for tc in suite.findall("testcase")] == [
        ("Iteration-1 (Run-453)", "0.037"),
        ("Iteration-2 (Run-454)", "0.073"),
    ]
    assert b"private-dataset-row" not in response.body


@pytest.mark.asyncio
async def test_dataset_junit_orders_counts_and_redacts_child_outcomes(report_db):
    parent = await report_db.get(Run, 452)
    parent.status = RunStatus.error
    parent.result_summary = {}  # 历史记录缺少摘要
    report_db.add(_iteration(451, 2, RunStatus.failed, 0, "bad\x01 <row> password=my-secret"))
    report_db.add(_iteration(450, 3, RunStatus.error, None, "timeout"))
    report_db.add(_iteration(449, 4, RunStatus.skipped, None, "disabled"))
    await report_db.commit()
    response = await exports.export_run_junit(452, db=report_db, user=VIEWER)
    suite = ET.fromstring(response.body).find("testsuite")
    assert suite.get("tests") == "5"
    assert suite.get("failures") == suite.get("errors") == suite.get("skipped") == "1"
    rows = suite.findall("testcase")
    assert rows[2].get("time") == "0.000" and "bad <row>" in rows[2].find("failure").text
    assert rows[3].get("time") is None and rows[3].find("error").text == "timeout"
    assert rows[4].find("skipped").text == "disabled"
    assert b"my-secret" not in response.body


@pytest.mark.asyncio
async def test_dataset_falls_back_to_first_failed_step_when_run_has_no_message(report_db, monkeypatch):
    (await report_db.get(Run, 452)).status = RunStatus.failed
    child = await report_db.get(Run, 454)
    child.status = RunStatus.failed
    for idx, status, message in [
        (3, RunStatus.failed, "后续失败"),
        (1, RunStatus.passed, "重试前的旧提示"),
        (2, RunStatus.failed, "断言失败 <row> password=secret-value"),
    ]:
        report_db.add(StepResult(run_id=454, step_index=idx, name="断言", status=status, error_message=message))
    await report_db.commit()
    xml = await exports.export_run_junit(452, db=report_db, user=VIEWER)
    failure = ET.fromstring(xml.body).find("testsuite/testcase/failure")
    assert failure.text.startswith("断言失败 <row>") and b"secret-value" not in xml.body
    monkeypatch.setattr(exports, "_try_write_cached_report", lambda *_: None)
    full = await exports.export_run_html(
        452, db=report_db, user=VIEWER, use_cache=False, template="full", cover_title=None
    )
    brief = await exports.export_run_html(
        452, db=report_db, user=VIEWER, use_cache=False, template="summary", cover_title=None
    )
    assert "断言失败 &lt;row&gt;" in full.body.decode() and b"secret-value" not in full.body
    assert "断言失败" not in brief.body.decode()
    child.error_message = "运行级原因"
    await report_db.commit()
    xml = await exports.export_run_junit(452, db=report_db, user=VIEWER)
    assert ET.fromstring(xml.body).find("testsuite/testcase/failure").text == "运行级原因"


@pytest.fixture
def render_parent(report_db, monkeypatch):
    cache = {}
    monkeypatch.setattr(exports, "_try_read_cached_report", cache.get)
    monkeypatch.setattr(exports, "_try_write_cached_report", lambda key, html: cache.update({key: html.encode()}))

    async def render():
        return await exports.export_run_html(
            452, db=report_db, user=VIEWER, use_cache=True, template="full", cover_title=None, cover_logo_url=None
        )

    return render


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
async def test_parent_cache_does_not_keep_deleted_iterations(report_db, render_parent, legacy):
    if legacy:
        (await report_db.get(Run, 452)).result_summary = {}
        await report_db.commit()

    assert "#454" in (await render_parent()).body.decode()
    if not legacy:
        assert (await render_parent()).headers["X-Atp-Cache"] == "hit"
    await report_db.delete(await report_db.get(Run, 454))
    await report_db.commit()
    updated = await render_parent()
    assert updated.headers["X-Atp-Cache"] == "miss"
    assert "#453" in updated.body.decode() and "#454" not in updated.body.decode()
    if legacy:
        assert "缺失" not in updated.body.decode()
        return
    assert "缺失 1 条" in updated.body.decode()
    assert "已通过 2 条" in updated.body.decode()
    assert (await render_parent()).headers["X-Atp-Cache"] == "hit"
    xml = ET.fromstring((await exports.export_run_junit(452, db=report_db, user=VIEWER)).body)
    suite = xml.find("testsuite")
    assert suite.get("tests") == "1"
    assert suite.find("testcase").get("name") == "Iteration-1 (Run-453)"
    assert suite.find("properties/property[@name='iteration_details_missing']").get("value") == "1"


@pytest.mark.asyncio
async def test_parent_cache_tracks_only_changes_to_its_own_iterations(report_db, render_parent):
    assert (await render_parent()).headers["X-Atp-Cache"] == "miss"
    (await report_db.get(Run, 455)).duration_ms = 1111  # 不同用例不属于这份报告
    await report_db.commit()
    assert (await render_parent()).headers["X-Atp-Cache"] == "hit"
    (await report_db.get(Run, 453)).duration_ms = 909
    await report_db.commit()
    changed = await render_parent()
    assert changed.headers["X-Atp-Cache"] == "miss"
    assert "0.9s" in changed.body.decode() and "37 ms" not in changed.body.decode()


@pytest.mark.asyncio
async def test_deleted_iteration_details_export_only_the_recorded_parent_outcome(report_db):
    for child_id in (453, 454):
        await report_db.delete(await report_db.get(Run, child_id))
    await report_db.commit()
    xml = ET.fromstring((await exports.export_run_junit(452, db=report_db, user=VIEWER)).body)
    suite = xml.find("testsuite")
    assert suite.get("tests") == "1" and suite.get("failures") == suite.get("errors") == "0"
    assert suite.find("testcase").get("name") == "Run-452"
    assert suite.find("properties/property[@name='iteration_details_missing']").get("value") == "2"
    zip_response = await exports.export_runs_zip({"run_ids": [452]}, db=report_db, user=VIEWER)
    with zipfile.ZipFile(io.BytesIO(zip_response.body)) as bundle:
        page = bundle.read("run-452-report.html").decode()
        assert "缺失 2 条" in page and "已通过 2 条" in page
        assert "#453" not in page and "#454" not in page


@pytest.mark.asyncio
async def test_dataset_junit_independent_parent_stop_only_once(report_db):
    parent = await report_db.get(Run, 452)
    parent.status = RunStatus.cancelled
    parent.error_message = "用户取消执行"
    parent.result_summary = {"iteration_total": 4, "iteration_not_started": 2}
    await report_db.commit()
    suite = ET.fromstring((await exports.export_run_junit(452, db=report_db, user=VIEWER)).body).find("testsuite")
    assert suite.get("tests") == "3" and suite.get("errors") == "1"
    assert suite.find("properties/property[@name='iteration_details_missing']") is None
    assert suite.find("testcase/error").text == "用户取消执行"
    (await report_db.get(Run, 454)).status = RunStatus.cancelled
    await report_db.commit()
    suite = ET.fromstring((await exports.export_run_junit(452, db=report_db, user=VIEWER)).body).find("testsuite")
    assert suite.get("tests") == "2" and suite.get("errors") == "1"


@pytest.mark.asyncio
async def test_zip_allows_a_parent_followed_by_its_children_in_one_session(report_db):
    report_db.expunge_all()
    archive = await exports.export_runs_zip({"run_ids": [452, 453, 454]}, db=report_db, user=VIEWER)
    with zipfile.ZipFile(io.BytesIO(archive.body)) as bundle:
        assert len(bundle.namelist()) == 3
        assert "数据集迭代明细" in bundle.read("run-452-report.html").decode()
        for child in (453, 454):
            page = bundle.read(f"run-{child}-report.html").decode()
            assert "数据集迭代明细" not in page and "步骤明细" in page


@pytest.mark.asyncio
async def test_zip_batches_50_reports_including_permissions_without_loading_payloads(report_db):
    ids = list(range(101, 151))
    for run_id in ids:
        report_db.add(Run(id=run_id, case_id=154, triggered_by=1, status=RunStatus.passed))
        for idx in (1, 0):
            child = _iteration(run_id * 10 + idx, idx, RunStatus.passed, 15)
            child.parent_run_id = run_id
            report_db.add(child)
    await report_db.commit()
    report_db.expunge_all()
    queries = []

    @event.listens_for(report_db.get_bind(), "before_cursor_execute")
    def collect_sql(_conn, _cursor, statement, *_):
        if statement.lstrip().upper().startswith("SELECT"):
            queries.append(statement)

    archive = await exports.export_runs_zip({"run_ids": ids}, db=report_db, user=VIEWER)
    with zipfile.ZipFile(io.BytesIO(archive.body)) as bundle:
        assert len(bundle.namelist()) == 50
        for run_id in ids:
            page = bundle.read(f"run-{run_id}-report.html").decode()
            assert page.index(f"#{run_id}0") < page.index(f"#{run_id}1")
            assert "private-dataset-row" not in page and "#453" not in page
    print(f"50 dataset reports: {len(queries)} SELECTs including viewer authorization")
    assert len(queries) <= 4  # 运行及归属、读权限、步骤和同用例子运行
    assert all(col not in sql for sql in queries for col in ("iteration_data", "request_data", "response_data"))


@pytest.mark.asyncio
async def test_zip_checks_all_projects_before_rendering_any_file(report_db, monkeypatch, access_audit):
    report_db.add(Module(id=2, name="后台", project_id=125))
    report_db.add(
        Case(id=999, name="其他项目", case_type=CaseType.api, module_id=2, creator_id=1, case_code="B", summary="")
    )
    await report_db.commit()
    render = AsyncMock(return_value="html")
    monkeypatch.setattr(exports, "_build_report_html", render)
    with pytest.raises(HTTPException) as exc:
        await exports.export_runs_zip({"run_ids": [452, 455]}, db=report_db, user=VIEWER)
    assert exc.value.status_code == 403
    assert access_audit.await_args.kwargs["project_id"] == 125
    render.assert_not_awaited()


@pytest.mark.asyncio
async def test_zip_preserves_order_deduplicates_and_does_not_coerce_invalid_ids(report_db):
    report_db.add(Run(id=1, case_id=154, triggered_by=1, status=RunStatus.passed))
    report_db.add(StepResult(run_id=453, step_index=1, name="专属步骤", status=RunStatus.passed))
    await report_db.commit()
    ids = [True, 454.9, "453", 452, "0453", 888, 888, 0, -1, None, 2**63]
    archive = await exports.export_runs_zip({"run_ids": ids}, db=report_db, user=VIEWER)
    with zipfile.ZipFile(io.BytesIO(archive.body)) as bundle:
        assert bundle.namelist() == ["run-453-report.html", "run-452-report.html", "_missing.txt"]
        assert "专属步骤" in bundle.read("run-453-report.html").decode()
        assert "专属步骤" not in bundle.read("run-452-report.html").decode()
        assert bundle.read("_missing.txt").decode().splitlines()[1:] == [
            "True",
            "454.9",
            "888",
            "0",
            "-1",
            "None",
            str(2**63),
        ]


@pytest.mark.asyncio
async def test_zip_does_not_treat_a_missing_module_as_a_missing_run(report_db):
    with pytest.raises(HTTPException) as exc:
        await exports.export_runs_zip({"run_ids": [455]}, db=report_db, user=VIEWER)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_dataset_html_pdf_and_zip_render_safe_iterations(report_db, monkeypatch):
    (await report_db.get(Run, 452)).status = RunStatus.failed
    child = await report_db.get(Run, 454)
    child.status = RunStatus.failed
    child.error_message = "failure <script> password=my-secret"
    await report_db.commit()
    monkeypatch.setattr(exports, "_try_write_cached_report", lambda *_: None)
    render = AsyncMock(return_value=b"%PDF")
    monkeypatch.setattr(exports, "_render_pdf_from_html", render)
    html = await exports.export_run_html(
        452, db=report_db, user=VIEWER, use_cache=False, template="full", cover_title=None
    )
    await exports.export_run_pdf(452, db=report_db, user=VIEWER, template="full", cover_title=None)
    archive = await exports.export_runs_zip({"run_ids": [452], "template": "summary"}, db=report_db, user=VIEWER)
    with zipfile.ZipFile(io.BytesIO(archive.body)) as bundle:
        brief = bundle.read("run-452-report.html").decode()
    for page in (html.body.decode(), render.await_args.args[0], brief):
        assert "数据集迭代明细" in page and "暂无步骤明细" not in page
        assert page.index("#453") < page.index("#454")
        assert "37 ms" in page and "73 ms" in page and "0.6s" in page
        assert not any(s in page for s in ("private-dataset-row", "other-case", "my-secret", "<script>"))
    assert "failure &lt;script&gt;" in html.body.decode() and "failure" not in brief
