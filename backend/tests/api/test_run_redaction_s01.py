"""S01 (P0) 全链路敏感信息脱敏回归测试（Run 详情、报告接口、HTML/PDF/JUnit 导出、权限校验）。"""

from __future__ import annotations

import asyncio
import io
from datetime import datetime, timezone
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import zipfile

from fastapi import HTTPException
import pytest

from app.api.v1 import exports as exports_mod
from app.api.v1 import reports as reports_mod
from app.api.v1.cases import runs as runs_mod
from app.models.bootstrap import load_all_models
from app.models.case import CaseType, RunStatus
from app.schemas.case import FailureDiagnosisOut, TestRunOut

load_all_models()


def _markers() -> dict[str, str]:
    return {
        "authorization": "S01_SYNTH_AUTH_01",
        "proxy_authorization": "S01_SYNTH_PROXY_02",
        "cookie": "S01_SYNTH_COOKIE_03",
        "set_cookie": "S01_SYNTH_SETCOOKIE_04",
        "x_api_key": "S01_SYNTH_XAPIKEY_05",
        "x_auth_token": "S01_SYNTH_XAUTHTOK_06",
        "password": "S01_SYNTH_PASSWORD_07",
        "passwd": "S01_SYNTH_PASSWD_08",
        "pwd": "S01_SYNTH_PWD_09",
        "secret": "S01_SYNTH_SECRET_10",
        "token": "S01_SYNTH_TOKEN_11",
        "access_token": "S01_SYNTH_ACCESSTOK_12",
        "refresh_token": "S01_SYNTH_REFRESHTOK_13",
        "id_token": "S01_SYNTH_IDTOK_14",
        "api_key": "S01_SYNTH_APIKEY_15",
        "apikey": "S01_SYNTH_APIKEY_16",
        "credential": "S01_SYNTH_CREDENTIAL_17",
        "private_key": "S01_SYNTH_PRIVKEY_18",
        "session_id": "S01_SYNTH_SESSID_19",
        "bearer": "S01_SYNTH_BEARER_20",
        "basic": "S01_SYNTH_BASIC_21",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJTMDFfU1lOVEhfSldUXzIyIn0.S01_SYNTH_SIG_22",
        "json_body": "S01_SYNTH_JSONBODY_23",
        "summary_err": "S01_SYNTH_SUMMARYERR_24",
        "step_err": "S01_SYNTH_STEPERR_25",
        "run_err": "S01_SYNTH_RUNERR_26",
    }


def _persisted_run_with_markers(markers: dict[str, str]):
    now = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    step = SimpleNamespace(
        id=501,
        run_id=101,
        step_index=0,
        name="POST /api/v1/auth/login",
        status=RunStatus.passed,
        duration_ms=138,
        screenshot_url="/api/v1/storage/media/screenshots/runs/101/step_0.png",
        error_message=(
            f"Proxy-Authorization: Basic {markers['proxy_authorization']} "
            f"Set-Cookie: sid={markers['set_cookie']}; HttpOnly "
            f"pwd={markers['step_err']}"
        ),
        healing_suggestion=f"检查 Authorization: Bearer {markers['bearer']} 和 {markers['jwt']}",
        healing_status="done",
        healing_at=now,
        healing_feedback=None,
        healing_feedback_at=None,
        request_data={
            "url": "https://example.com/api/v1/auth/login",
            "method": "POST",
            "locator": "//input[@type='password']",
            "headers": {
                "Authorization": f"Bearer {markers['authorization']}",
                "Proxy-Authorization": f"Basic {markers['proxy_authorization']}",
                "Cookie": f"session={markers['cookie']}",
                "X-Api-Key": markers["x_api_key"],
                "X-Auth-Token": markers["x_auth_token"],
            },
            "payload": {
                "password": markers["password"],
                "passwd": markers["passwd"],
                "pwd": markers["pwd"],
                "secret": markers["secret"],
                "credential": markers["credential"],
                "private_key": markers["private_key"],
                "api_key": markers["api_key"],
                "apikey": markers["apikey"],
            },
            "body": f'{{"access_token": "{markers["json_body"]}", "nested": [{{"token": "{markers["token"]}"}}]}}',
        },
        response_data={
            "status_code": 200,
            "headers": [
                ["Set-Cookie", f"sid={markers['set_cookie']}; Path=/"],
                {"name": "X-Auth-Token", "value": markers["x_auth_token"]},
                ["Content-Type", "application/json"],
            ],
            "assertions": [{"expression": "$.status_code", "expected": 200, "actual": 200, "passed": True}],
            "body": {
                "token": markers["token"],
                "access_token": markers["access_token"],
                "refresh_token": markers["refresh_token"],
                "id_token": markers["id_token"],
                "session_id": markers["session_id"],
                "trace": f"Bearer {markers['bearer']} Basic {markers['basic']} {markers['jwt']}",
            },
        },
    )
    run = SimpleNamespace(
        id=101,
        case_id=202,
        triggered_by=1,
        trace_id="trace-s01-diag-999",
        status=RunStatus.failed,
        environment="staging",
        duration_ms=345,
        error_message=f"Authorization: Bearer {markers['run_err']} password={markers['password']}",
        result_summary={
            "device_matrix_total": 1,
            "device_matrix_passed": 0,
            "device_matrix_failed": 1,
            "device_matrix_error": 0,
            "device_matrix_results": [
                {
                    "run_id": 102,
                    "serial": "emu-1",
                    "status": "failed",
                    "duration_ms": 120,
                    "error": f"token={markers['summary_err']}",
                }
            ],
            "healing": {
                "status": "done",
                "suggestion": f"refresh_token={markers['refresh_token']}",
            },
        },
        iteration_index=1,
        iteration_data={"username": "qa_user", "password": markers["password"]},
        parent_run_id=None,
        created_at=now,
        updated_at=now,
        project_id=7,
        case_type="api",
        steps=[step],
    )
    return run


class _ExecRows:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return SimpleNamespace(all=lambda: self._rows)

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalar_one(self):
        return self._rows[0]


def test_run_detail_orders_redacted_steps_by_index_then_id_without_mutating_source():
    markers = _markers()
    run = _persisted_run_with_markers(markers)
    source = run.steps[0]
    run.steps = [
        SimpleNamespace(**{**vars(source), "step_index": index, "id": step_id})
        for index, step_id in [(2, 503), (0, 502), (1, 504), (0, 501)]
    ]
    detail = runs_mod._serialize_redacted_run_out(run)
    assert [step.id for step in detail.steps] == [501, 502, 504, 503]
    assert [step.id for step in run.steps] == [503, 502, 504, 501]
    assert markers["password"] not in detail.model_dump_json()


def test_get_run_and_list_runs_redact_historical_records_without_mutating_source(monkeypatch):
    markers = _markers()
    run = _persisted_run_with_markers(markers)

    async def fake_get_run(*_args, **_kwargs):
        return run

    monkeypatch.setattr(runs_mod, "_get_run_with_access", fake_get_run)

    detail = asyncio.run(runs_mod.get_run(101, db=SimpleNamespace(), _=SimpleNamespace(id=1)))
    assert isinstance(detail, TestRunOut)
    dumped = detail.model_dump_json()
    for marker in markers.values():
        assert marker not in dumped, f"Leaked in get_run: {marker}"

    # Normal diagnostic fields stay readable
    assert detail.trace_id == "trace-s01-diag-999"
    assert detail.duration_ms == 345
    assert detail.steps[0].name == "POST /api/v1/auth/login"
    assert detail.steps[0].duration_ms == 138
    assert detail.steps[0].response_data["status_code"] == 200
    assert detail.steps[0].response_data["assertions"][0]["passed"] is True
    assert detail.steps[0].request_data["locator"] == "//input[@type='password']"

    # Historical ORM-like source was NOT mutated in place
    assert run.steps[0].request_data["payload"]["password"] == markers["password"]

    # list_runs also redacts error_message and result_summary
    class _ListDB:
        async def scalar(self, _stmt):
            return 1

        async def execute(self, _stmt):
            return _ExecRows([run])

    page = asyncio.run(
        runs_mod.list_runs(
            case_id=None,
            project_id=None,
            page=1,
            page_size=20,
            cursor=None,
            limit=20,
            db=_ListDB(),
            _=SimpleNamespace(id=1, role="admin"),
        )
    )
    list_json = page.model_dump_json()
    for marker in markers.values():
        assert marker not in list_json, f"Leaked in list_runs: {marker}"


def test_diagnose_run_failure_redacts_output(monkeypatch):
    markers = _markers()

    async def allow(*_args, **_kwargs):
        return None

    async def fake_diag(_db, _run_id):
        return FailureDiagnosisOut(
            status="done",
            source="rule",
            summary=f"Authorization: Bearer {markers['bearer']}",
            at="2026-12-01T10:00:00Z",
            failed_step_count=1,
            screenshot_count=0,
            repair_suggestions=[
                {
                    "step_index": 0,
                    "step_name": "login",
                    "suggestion_type": "update_request",
                    "target": "test_data",
                    "suggested_change": f"check password={markers['password']}",
                    "evidence": f"Set-Cookie: sid={markers['set_cookie']}",
                    "confidence": 0.8,
                }
            ],
            error_samples=[{"error": f"jwt={markers['jwt']}"}],
        )

    monkeypatch.setattr(runs_mod, "_get_run_with_access", allow)
    monkeypatch.setattr(runs_mod, "generate_failure_diagnosis", fake_diag)

    res = asyncio.run(runs_mod.diagnose_run_failure(101, db=SimpleNamespace(), current_user=SimpleNamespace(id=1)))
    dumped = res.model_dump_json()
    for marker in (markers["bearer"], markers["password"], markers["set_cookie"], markers["jwt"]):
        assert marker not in dumped


def test_get_run_preserves_permission_denial(monkeypatch):
    async def deny(*_args, **_kwargs):
        raise HTTPException(status_code=403, detail="无权限访问该项目")

    monkeypatch.setattr(runs_mod, "assert_project_access", deny)

    class _PermDB:
        async def execute(self, _stmt):
            return _ExecRows([_persisted_run_with_markers(_markers())])

        async def get(self, model, _pk):
            name = getattr(model, "__name__", "")
            if name == "TestCase":
                return SimpleNamespace(id=202, module_id=10, case_type=CaseType.api)
            if name == "Module":
                return SimpleNamespace(id=10, project_id=7)
            return None

    with pytest.raises(HTTPException) as exc:
        asyncio.run(runs_mod.get_run(101, db=_PermDB(), _=SimpleNamespace(id=99)))
    assert exc.value.status_code == 403


def test_exports_html_pdf_zip_and_junit_redact_all_markers(monkeypatch):
    markers = _markers()
    run = _persisted_run_with_markers(markers)
    case = SimpleNamespace(id=202, name="登录用例", case_type=SimpleNamespace(value="api"))

    async def allow(*_args, **_kwargs):
        return None

    monkeypatch.setattr(exports_mod, "_assert_test_run_access", allow)
    monkeypatch.setattr(exports_mod, "assert_project_access", allow)
    monkeypatch.setattr(exports_mod, "_assert_suite_run_access", allow)
    monkeypatch.setattr(exports_mod, "_assert_plan_run_access", allow)
    monkeypatch.setattr(exports_mod, "_try_read_cached_report", lambda _name: None)
    monkeypatch.setattr(exports_mod, "_try_write_cached_report", lambda *_a, **_kw: None)

    class _ExportDB:
        async def get(self, model, pk):
            name = getattr(model, "__name__", "")
            if name == "TestRun":
                return run if pk == 101 else None
            if name == "TestCase":
                return case
            if name == "SuiteRun":
                return SimpleNamespace(
                    id=55,
                    suite_id=3,
                    status=RunStatus.failed,
                    duration_ms=500,
                    created_at=run.created_at,
                    error_message=run.error_message,
                    result_summary={"total": 1, "failed": 1},
                    case_run_ids=[
                        {
                            "case_id": 202,
                            "case_name": "登录用例",
                            "status": "failed",
                            "run_id": 101,
                            "error": run.error_message,
                        }
                    ],
                )
            if name == "PlanRun":
                return SimpleNamespace(
                    id=66,
                    plan_id=4,
                    status=RunStatus.failed,
                    duration_ms=500,
                    created_at=run.created_at,
                    error_message=run.error_message,
                    suite_run_ids=[
                        {"suite_id": 3, "suite_name": "冒烟", "suite_run_id": 55, "error": run.steps[0].error_message}
                    ],
                )
            return None

        async def execute(self, query):
            where = getattr(query, "whereclause", None)
            if where is not None and getattr(getattr(where, "operator", None), "__name__", "") == "in_op":
                entity = query.column_descriptions[0]["entity"].__name__
                if entity == "TestRun":
                    if len(query.column_descriptions) > 1:
                        return _ExecRows([(run, case.name, case.case_type, 1)])
                    return _ExecRows([run])
                if entity == "SuiteRun":
                    sr = asyncio.get_event_loop().run_until_complete if False else None
                    _ = sr
                    return _ExecRows(
                        [
                            SimpleNamespace(
                                id=55,
                                suite_id=3,
                                status=RunStatus.failed,
                                duration_ms=500,
                                created_at=run.created_at,
                                error_message=run.error_message,
                                result_summary={"total": 1, "failed": 1},
                                case_run_ids=[
                                    {
                                        "case_id": 202,
                                        "case_name": "登录用例",
                                        "status": "failed",
                                        "run_id": 101,
                                        "error": run.error_message,
                                    }
                                ],
                            )
                        ]
                    )
            return _ExecRows(run.steps)

    db = _ExportDB()
    user = SimpleNamespace(id=1)

    # 1. HTML export
    html_resp = asyncio.run(exports_mod.export_run_html(101, db=db, user=user))
    html_text = html_resp.body.decode("utf-8")
    for marker in markers.values():
        assert marker not in html_text, f"Leaked in HTML export: {marker}"
    assert "登录用例" in html_text
    assert "POST /api/v1/auth/login" in html_text

    # 2. PDF export (inspect HTML fed into Playwright renderer)
    captured_pdf_html: list[str] = []

    async def fake_pdf_render(html: str) -> bytes:
        captured_pdf_html.append(html)
        return b"%PDF-redacted"

    monkeypatch.setattr(exports_mod, "_render_pdf_from_html", fake_pdf_render)
    pdf_resp = asyncio.run(exports_mod.export_run_pdf(101, db=db, user=user))
    assert pdf_resp.body == b"%PDF-redacted"
    for marker in markers.values():
        assert marker not in captured_pdf_html[0], f"Leaked in PDF HTML: {marker}"

    # 3. ZIP export
    zip_resp = asyncio.run(exports_mod.export_runs_zip({"run_ids": [101], "template": "full"}, db=db, user=user))
    with zipfile.ZipFile(io.BytesIO(zip_resp.body)) as zf:
        zipped_html = zf.read("run-101-report.html").decode("utf-8")
    for marker in markers.values():
        assert marker not in zipped_html, f"Leaked in ZIP HTML: {marker}"

    # 4. Run / Suite / Plan JUnit XML (both matrix and step-level)
    junit_matrix_resp = asyncio.run(exports_mod.export_run_junit(101, db=db, user=user))
    junit_matrix_text = junit_matrix_resp.body.decode("utf-8")
    ET.fromstring(junit_matrix_text)
    for marker in markers.values():
        assert marker not in junit_matrix_text, f"Leaked in Matrix Run JUnit: {marker}"
    assert "emu-1" in junit_matrix_text

    # Step-level JUnit (without device_matrix_results)
    run.result_summary = {}
    run.steps[0].status = RunStatus.failed
    junit_resp = asyncio.run(exports_mod.export_run_junit(101, db=db, user=user))
    junit_text = junit_resp.body.decode("utf-8")
    ET.fromstring(junit_text)
    for marker in markers.values():
        assert marker not in junit_text, f"Leaked in Run JUnit: {marker}"
    assert "POST /api/v1/auth/login" in junit_text

    suite_junit = asyncio.run(exports_mod.export_suite_run_junit(55, db=db, user=user)).body.decode("utf-8")
    plan_junit = asyncio.run(exports_mod.export_plan_run_junit(66, db=db, user=user)).body.decode("utf-8")
    suite_html = asyncio.run(exports_mod.export_suite_run_html(55, db=db, user=user)).body.decode("utf-8")
    plan_html = asyncio.run(exports_mod.export_plan_run_html(66, db=db, user=user)).body.decode("utf-8")
    for body_text in (suite_junit, plan_junit, suite_html, plan_html):
        for marker in markers.values():
            assert marker not in body_text, f"Leaked in aggregate export: {marker}"


def test_reports_safe_error_redacts_s01_markers():
    markers = _markers()
    combined = (
        f"Proxy-Authorization: Basic {markers['proxy_authorization']} "
        f"X-Api-Key: {markers['x_api_key']} "
        f"Set-Cookie: sid={markers['set_cookie']}; HttpOnly "
        f"refresh_token={markers['refresh_token']} "
        f"Bearer {markers['bearer']} "
        f"{markers['jwt']}"
    )
    redacted = reports_mod._safe_error(combined, limit=1000)
    assert redacted is not None
    for key in ("proxy_authorization", "x_api_key", "set_cookie", "refresh_token", "bearer", "jwt"):
        assert markers[key] not in redacted

    cookie_err = reports_mod._safe_error("Cookie: a=1; session=S01_REAL_COOKIE_SECRET")
    assert cookie_err is not None
    assert "S01_REAL_COOKIE_SECRET" not in cookie_err


def test_media_urls_strip_url_credentials_without_corrupting_numeric_paths(monkeypatch):
    from app.services import case_reports

    markers = _markers()
    run = _persisted_run_with_markers(markers)
    run.steps[0].screenshot_url = (
        "https://minio_user:minio_pass@minio.local/atp/screenshots/runs/13812345678/step_0.png"
        "?X-Amz-Credential=minio&secret=S01_MEDIA_SECRET"
    )
    run.result_summary["video_url"] = (
        "https://minio_user:minio_pass@minio.local/atp/videos/runs/13812345678/rec.mp4"
        "?X-Amz-Credential=minio&access_token=S01_VIDEO_TOK"
    )

    async def fake_get_run(*_args, **_kwargs):
        return run

    monkeypatch.setattr(runs_mod, "_get_run_with_access", fake_get_run)
    detail = asyncio.run(runs_mod.get_run(101, db=SimpleNamespace(), _=SimpleNamespace(id=1)))
    shot_url = detail.steps[0].screenshot_url or ""
    assert "/13812345678/" in shot_url
    assert "X-Amz-Credential=minio" in shot_url
    assert "minio_pass" not in shot_url
    assert "S01_MEDIA_SECRET" not in shot_url

    html = asyncio.run(case_reports.build_report_html(run, [], "录像用例", "android", template_mode="summary"))
    assert "/13812345678/rec.mp4" in html
    assert "X-Amz-Credential=minio" in html
    assert "minio_pass" not in html
    assert "S01_VIDEO_TOK" not in html


def test_redact_run_response_copies_and_redacts_steps_on_non_orm_run():
    markers = _markers()
    run = _persisted_run_with_markers(markers)

    redacted = runs_mod._redact_run_response(run)

    assert isinstance(redacted, TestRunOut)
    assert redacted is not run
    dumped = redacted.model_dump_json()
    for marker in markers.values():
        assert marker not in dumped, f"Leaked in non-ORM _redact_run_response: {marker}"
    assert run.error_message is not None and markers["run_err"] in run.error_message
    assert run.steps[0].request_data["payload"]["password"] == markers["password"]
