"""E.1 报告导出增强测试：template / cover / MinIO 缓存 key / 批量 ZIP."""

import asyncio
import io
import sys
import types
import zipfile
from datetime import datetime, timezone

import pytest


sys.modules.setdefault("app.core.database", types.SimpleNamespace(get_db=lambda: None))
sys.modules.setdefault(
    "app.api.deps",
    types.SimpleNamespace(
        get_current_user=lambda: None,
        require_engineer=lambda: None,
        require_admin=lambda: None,
    ),
)
_minio_stub = sys.modules.setdefault(
    "app.core.minio_client",
    types.SimpleNamespace(
        read_bytes=lambda *_a, **_kw: b"",
        upload_bytes=lambda *_a, **_kw: None,
        list_objects=lambda *_a, **_kw: [],
        delete_file=lambda *_a, **_kw: None,
    ),
)
# 已存在但缺失字段时补齐
for _name, _fn in (
    ("read_bytes", lambda *_a, **_kw: b""),
    ("upload_bytes", lambda *_a, **_kw: None),
):
    if not hasattr(_minio_stub, _name):
        setattr(_minio_stub, _name, _fn)


from app.api.v1 import exports as exports_mod
from app.models.bootstrap import load_all_models

load_all_models()


@pytest.fixture(autouse=True)
def _isolate_report_rendering_from_access_checks(monkeypatch):
    async def allow(*_args, **_kwargs):
        return None

    monkeypatch.setattr(exports_mod, "_assert_test_run_access", allow)


from app.models.case import CaseType, RunStatus, StepResult, TestCase, TestRun


def _now():
    return datetime.now(timezone.utc)


def _make_run(run_id=1, updated_ts="20260521010203") -> TestRun:
    run = TestRun(
        id=run_id,
        case_id=10,
        triggered_by=1,
        status=RunStatus.passed,
        environment="dev",
        duration_ms=1500,
        error_message=None,
        result_summary={},
    )
    run.created_at = _now()
    run.updated_at = datetime.strptime(updated_ts, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    return run


def _make_step(idx=1) -> StepResult:
    step = StepResult(
        id=idx,
        run_id=1,
        step_index=idx,
        name=f"step-{idx}",
        status=RunStatus.passed,
        duration_ms=400,
        request_data={"url": "/api/x"},
        response_data={"ok": True},
        screenshot_url=None,
        error_message=None,
    )
    step.created_at = _now()
    step.updated_at = _now()
    return step


def test_build_report_html_summary_skips_request_response():
    run = _make_run()
    steps = [_make_step(1), _make_step(2)]
    html = asyncio.run(
        exports_mod._build_report_html(
            run,
            steps,
            "case-summary",
            case_type="api",
            template_mode="summary",
        )
    )
    # summary 模式下，表头不应有 "截图" 列
    assert "截图" not in html
    assert "step-1" in html
    assert "(简洁版)" in html


def test_build_report_html_full_includes_screenshot_column():
    run = _make_run()
    steps = [_make_step(1)]
    html = asyncio.run(exports_mod._build_report_html(run, steps, "case-full", case_type="api", template_mode="full"))
    assert "截图" in html


def test_build_report_html_includes_android_device_matrix_results():
    run = _make_run()
    run.result_summary = {
        "device_matrix_total": 2,
        "device_matrix_passed": 1,
        "device_matrix_failed": 1,
        "device_matrix_error": 0,
        "device_matrix_results": [
            {"run_id": 11, "serial": "emu-1", "status": "passed", "duration_ms": 100, "error": None},
            {"run_id": 12, "serial": "emu-2", "status": "failed", "duration_ms": 200, "error": "assertion failed"},
        ],
    }

    html = asyncio.run(exports_mod._build_report_html(run, [], "android-case", case_type="android"))

    assert "Android 设备矩阵结果" in html
    assert "emu-1" in html and "emu-2" in html
    assert "assertion failed" in html
    assert "<td>2</td>" in html


def test_build_report_html_renders_cover_block():
    run = _make_run()
    html = asyncio.run(
        exports_mod._build_report_html(
            run,
            [],
            "case-name",
            case_type="api",
            cover_title="ATP 自动化测试报告",
            cover_logo_url="https://example.com/logo.png",
        )
    )
    assert "ATP 自动化测试报告" in html
    assert "https://example.com/logo.png" in html


def test_build_report_html_embeds_video_when_url_present():
    """P1.1：当 run.result_summary.video_url 存在时，HTML 报告应嵌入 <video> 标签。"""
    run = _make_run()
    run.result_summary = {"video_url": "https://minio.local/videos/runs/1/recording.webm"}
    html = asyncio.run(exports_mod._build_report_html(run, [], "case-name", case_type="web"))
    assert "<video" in html
    assert "https://minio.local/videos/runs/1/recording.webm" in html
    assert "执行录像" in html


def test_build_report_html_embeds_android_screen_recording_artifact():
    run = _make_run()
    run.result_summary = {
        "android_artifacts": {"screen_recording": "https://minio.local/android-artifacts/runs/1/screen-recording.mp4"}
    }

    html = asyncio.run(exports_mod._build_report_html(run, [], "android-case", case_type="android"))

    assert "<video" in html
    assert "https://minio.local/android-artifacts/runs/1/screen-recording.mp4" in html


def test_build_report_html_omits_video_when_url_absent():
    run = _make_run()
    run.result_summary = {}
    html = asyncio.run(exports_mod._build_report_html(run, [], "case-name", case_type="web"))
    assert "<video" not in html
    assert "执行录像" not in html


def test_build_report_html_omits_video_when_include_video_false():
    """PDF 路径走 include_video=False，即使有 video_url 也不应嵌入。"""
    run = _make_run()
    run.result_summary = {"video_url": "https://x.com/v.webm"}
    html = asyncio.run(exports_mod._build_report_html(run, [], "case-name", case_type="web", include_video=False))
    assert "<video" not in html


def test_report_cache_object_name_varies_with_template_and_cover():
    run = _make_run()
    a = exports_mod._report_cache_object_name(run, "full", "")
    b = exports_mod._report_cache_object_name(run, "summary", "")
    c = exports_mod._report_cache_object_name(run, "full", "MyCover|")
    assert a != b
    assert a != c
    assert a.startswith("reports/run-1/")


def test_report_cache_object_name_changes_when_run_updated_at_changes():
    r1 = _make_run(updated_ts="20260521010203")
    r2 = _make_run(updated_ts="20260521010204")
    assert exports_mod._report_cache_object_name(r1, "full", "") != exports_mod._report_cache_object_name(
        r2, "full", ""
    )


class _BatchDB:
    """伪 db：按 run_id 返回 run，按 case_id 返回 case，steps 返回空列表。"""

    def __init__(self, runs):
        self._runs = runs

    async def get(self, model, pk):
        name = getattr(model, "__name__", "")
        if name == "TestRun":
            return self._runs.get(pk)
        if name == "TestCase":
            case = TestCase(
                id=pk,
                name=f"case-{pk}",
                case_code=f"ATP-X-API-{pk:04d}",
                summary=f"case-{pk}",
                case_type=CaseType.api,
                module_id=1,
                creator_id=1,
                config={},
            )
            case.created_at = _now()
            case.updated_at = _now()
            return case
        return None

    async def execute(self, _stmt):
        class _R:
            def scalars(self_inner):
                class _S:
                    def all(s):
                        return []

                return _S()

        return _R()


def test_export_runs_zip_packages_html_files_and_records_missing():
    runs = {1: _make_run(1), 2: _make_run(2)}  # run_id 99 不存在
    db = _BatchDB(runs)
    payload = {"run_ids": [1, 2, 99], "template": "summary"}
    response = asyncio.run(exports_mod.export_runs_zip(payload=payload, db=db))
    assert response.media_type == "application/zip"

    buf = io.BytesIO(response.body)
    with zipfile.ZipFile(buf) as zf:
        names = set(zf.namelist())
        assert "run-1-report.html" in names
        assert "run-2-report.html" in names
        assert "_missing.txt" in names
        missing_text = zf.read("_missing.txt").decode()
        assert "99" in missing_text


def test_export_runs_zip_rejects_empty_and_oversized():
    db = _BatchDB({})
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        asyncio.run(exports_mod.export_runs_zip(payload={"run_ids": []}, db=db))
    assert exc.value.status_code == 400

    too_many = {"run_ids": list(range(1, 60))}
    with pytest.raises(HTTPException) as exc:
        asyncio.run(exports_mod.export_runs_zip(payload=too_many, db=db))
    assert exc.value.status_code == 400


def test_export_runs_zip_rejects_invalid_template():
    db = _BatchDB({})
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        asyncio.run(exports_mod.export_runs_zip(payload={"run_ids": [1], "template": "weird"}, db=db))
    assert exc.value.status_code == 400


def test_shared_report_embeds_screenshots_only_for_full_report(monkeypatch):
    from app.services import case_reports

    calls = []

    def read(name):
        calls.append(name)
        return b"ATP"

    monkeypatch.setattr(case_reports, "read_bytes", read)
    run = types.SimpleNamespace(
        id=12, status="passed", duration_ms=10, created_at=None, error_message=None, result_summary={}
    )
    step = types.SimpleNamespace(
        name="UI",
        step_index=0,
        status="passed",
        duration_ms=10,
        error_message=None,
        screenshot_url="screenshots/item.png",
    )
    summary = asyncio.run(case_reports.build_report_html(run, [step], "case", template_mode="summary"))
    assert calls == [] and "QVRQ" not in summary
    full = asyncio.run(exports_mod._build_report_html(run, [step], "case"))
    assert calls == ["screenshots/item.png"] and "QVRQ" in full


def test_shared_report_blocks_arbitrary_minio_objects_and_javascript_urls(monkeypatch):
    from app.services import case_reports

    calls = []

    def read(name):
        calls.append(name)
        return b"SECRET"

    monkeypatch.setattr(case_reports, "read_bytes", read)
    run = types.SimpleNamespace(
        id=12,
        status="passed",
        duration_ms=10,
        created_at=None,
        error_message=None,
        result_summary={"video_url": "javascript:alert(1)"},
    )
    steps = [
        types.SimpleNamespace(
            name="Exfil",
            step_index=0,
            status="passed",
            duration_ms=10,
            error_message=None,
            screenshot_url="storage-states/projects/2/admin.json",
        ),
        types.SimpleNamespace(
            name="MediaStep",
            step_index=1,
            status="passed",
            duration_ms=10,
            error_message=None,
            screenshot_url="/api/v1/storage/media/screenshots/runs/12/step_1.png",
        ),
    ]
    html = asyncio.run(
        case_reports.build_report_html(
            run,
            steps,
            "case",
            cover_logo_url="javascript:alert(2)",
        )
    )
    assert calls == ["screenshots/runs/12/step_1.png"]
    assert "javascript:" not in html
    assert "U0VDUkVU" in html


def test_inline_cover_logo_for_pdf_rejects_redirect_and_inlines_png(monkeypatch):
    from fastapi import HTTPException
    import httpx

    monkeypatch.setattr(exports_mod, "validate_public_http_url", lambda url: url)
    monkeypatch.setattr(exports_mod, "resolve_public_http_url", lambda url: (url, "93.184.216.34"))

    class _MockStreamCtx:
        def __init__(self, response):
            self._response = response

        async def __aenter__(self):
            return self._response

        async def __aexit__(self, *_args):
            return False

    class _StreamResponse:
        def __init__(self, status_code, headers=None, chunks=None):
            self.status_code = status_code
            self.headers = httpx.Headers(headers or {})
            self._chunks = list(chunks or [])

        async def aiter_bytes(self):
            for chunk in self._chunks:
                yield chunk

    recorded_calls = []

    class _MockClient:
        def __init__(self, responses):
            self._responses = responses

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def stream(self, method, url, headers=None, extensions=None):
            recorded_calls.append((method, url, headers, extensions))
            return _MockStreamCtx(self._responses[url])

    responses = {
        "https://93.184.216.34/redirect.png": _StreamResponse(
            302, headers={"location": "http://169.254.169.254/latest/meta-data/"}
        ),
        "https://93.184.216.34/ok.png": _StreamResponse(
            200,
            headers={"content-type": "image/png; charset=binary"},
            chunks=[b"\x89PNG\r\n\x1a\n", b"fake"],
        ),
        "https://93.184.216.34/huge.png": _StreamResponse(
            200,
            headers={"content-type": "image/png"},
            chunks=[b"a" * (300 * 1024), b"b" * (300 * 1024)],
        ),
    }
    monkeypatch.setattr(exports_mod, "_DEFAULT_VALIDATE_PUBLIC_HTTP_URL", exports_mod.validate_public_http_url)
    monkeypatch.setattr(exports_mod.httpx, "AsyncClient", lambda **_kw: _MockClient(responses))

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(exports_mod._inline_cover_logo_for_pdf("https://cdn.example.com/redirect.png"))
    assert exc_info.value.status_code == 400
    assert "重定向" in exc_info.value.detail

    with pytest.raises(HTTPException) as oversized_exc:
        asyncio.run(exports_mod._inline_cover_logo_for_pdf("https://cdn.example.com/huge.png"))
    assert oversized_exc.value.status_code == 400
    assert "512KB" in oversized_exc.value.detail

    inlined = asyncio.run(exports_mod._inline_cover_logo_for_pdf("https://cdn.example.com/ok.png"))
    assert inlined is not None
    assert inlined.startswith("data:image/png;base64,")
    assert any(
        call[1] == "https://93.184.216.34/ok.png"
        and call[2] == {"Host": "cdn.example.com"}
        and call[3] == {"sni_hostname": "cdn.example.com"}
        for call in recorded_calls
    )


def test_render_pdf_from_html_blocks_external_http_routes(monkeypatch):
    aborted: list[str] = []
    continued: list[str] = []

    class _FakeRoute:
        def __init__(self, url: str):
            self.request = types.SimpleNamespace(url=url)

        async def abort(self):
            aborted.append(self.request.url)

        async def continue_(self):
            continued.append(self.request.url)

    class _FakePage:
        def __init__(self):
            self.route_handler = None
            self.wait_until = None

        async def route(self, pattern: str, handler):
            assert pattern == "**/*"
            self.route_handler = handler

        async def set_content(self, _html: str, *, wait_until: str):
            self.wait_until = wait_until
            await self.route_handler(_FakeRoute("http://169.254.169.254/latest/meta-data"))
            await self.route_handler(_FakeRoute("ws://127.0.0.1:8000/ws"))
            await self.route_handler(_FakeRoute("wss://evil.example/ws"))
            await self.route_handler(_FakeRoute("file:///etc/passwd"))
            await self.route_handler(_FakeRoute("about:blank"))
            await self.route_handler(_FakeRoute("data:image/png;base64,AAAA"))

        async def pdf(self, **_kwargs):
            return b"%PDF-mock"

    fake_page = _FakePage()

    class _FakeBrowser:
        def __init__(self):
            self.closed = False

        async def new_page(self):
            return fake_page

        async def close(self):
            self.closed = True

    fake_browser = _FakeBrowser()

    class _FakePlaywright:
        async def __aenter__(self):
            return types.SimpleNamespace(
                chromium=types.SimpleNamespace(launch=lambda **_kw: asyncio.sleep(0, result=fake_browser))
            )

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setitem(
        sys.modules,
        "playwright.async_api",
        types.SimpleNamespace(async_playwright=lambda: _FakePlaywright()),
    )

    pdf_bytes = asyncio.run(exports_mod._render_pdf_from_html("<html><body>ok</body></html>"))
    assert pdf_bytes == b"%PDF-mock"
    assert fake_page.wait_until == "load"
    assert aborted == [
        "http://169.254.169.254/latest/meta-data",
        "ws://127.0.0.1:8000/ws",
        "wss://evil.example/ws",
        "file:///etc/passwd",
    ]
    assert continued == ["about:blank", "data:image/png;base64,AAAA"]
    assert fake_browser.closed is True
