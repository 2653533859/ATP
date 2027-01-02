"""导出接口包。

GET /runs/{id}/junit          单用例执行结果 JUnit XML
GET /suite-runs/{id}/junit    套件执行结果 JUnit XML
GET /plan-runs/{id}/junit     计划执行结果 JUnit XML
GET /runs/{id}/export/html    执行报告 HTML（内嵌截图）
GET /runs/{id}/export/pdf     执行报告 PDF
POST /runs/export/zip         批量导出多个 run 的 HTML 报告为 ZIP

import 顺序设计：先把所有可被 monkeypatch 的外部依赖与 logger 挂到包命名空间，
再 import 子模块；子模块通过 ``import app.api.v1.exports as _exp`` 引用它们，
确保原有 ``monkeypatch.setattr(exports, "X", fake)`` 100% 兼容。
"""

from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter

from app.api.deps import assert_project_access, get_current_user
from app.core.minio_client import read_bytes
from app.core.object_refs import extract_object_name
from app.core.url_security import resolve_public_http_url, validate_public_http_url
from app.services.case_reports import build_report_html as _build_report_html
from app.services.group_reports import (
    build_plan_run_report_html as _build_plan_run_report_html,
    build_suite_run_report_html as _build_suite_run_report_html,
)

logger = logging.getLogger("app.api.v1.exports")
_DEFAULT_VALIDATE_PUBLIC_HTTP_URL = validate_public_http_url

from .common import (  # noqa: E402
    _assert_plan_run_access,
    _assert_suite_run_access,
    _assert_test_run_access,
    _extract_minio_object,
)
from .rendering import (  # noqa: E402
    _ALLOWED_LOGO_CONTENT_TYPES,
    _MAX_COVER_LOGO_BYTES,
    _PDF_RENDER_SEMAPHORES,
    _get_pdf_render_semaphore,
    _inline_cover_logo_for_pdf,
    _is_ip_literal,
    _render_pdf_from_html,
    _report_cache_object_name,
    _resolve_cover_logo_target,
    _try_read_cached_report,
    _try_write_cached_report,
    _validate_cover_logo_url,
)
from . import junit, reports  # noqa: E402
from .junit import (  # noqa: E402
    export_plan_run_junit,
    export_run_junit,
    export_suite_run_junit,
)
from .reports import (  # noqa: E402
    _load_zip_runs,
    _parse_zip_run_id,
    export_plan_run_html,
    export_plan_run_pdf,
    export_run_html,
    export_run_pdf,
    export_runs_zip,
    export_suite_run_html,
    export_suite_run_pdf,
)

router = APIRouter(tags=["导出"])
for _sub in (junit, reports):
    router.routes.extend(_sub.router.routes)

__all__ = [
    "router",
    "logger",
    "httpx",
    "assert_project_access",
    "get_current_user",
    "read_bytes",
    "extract_object_name",
    "resolve_public_http_url",
    "validate_public_http_url",
    "_DEFAULT_VALIDATE_PUBLIC_HTTP_URL",
    "_build_report_html",
    "_build_suite_run_report_html",
    "_build_plan_run_report_html",
    "_extract_minio_object",
    "_assert_test_run_access",
    "_assert_suite_run_access",
    "_assert_plan_run_access",
    "_ALLOWED_LOGO_CONTENT_TYPES",
    "_MAX_COVER_LOGO_BYTES",
    "_PDF_RENDER_SEMAPHORES",
    "_get_pdf_render_semaphore",
    "_inline_cover_logo_for_pdf",
    "_is_ip_literal",
    "_render_pdf_from_html",
    "_report_cache_object_name",
    "_resolve_cover_logo_target",
    "_try_read_cached_report",
    "_try_write_cached_report",
    "_validate_cover_logo_url",
    "export_run_junit",
    "export_suite_run_junit",
    "export_plan_run_junit",
    "_parse_zip_run_id",
    "_load_zip_runs",
    "export_run_html",
    "export_run_pdf",
    "export_runs_zip",
    "export_suite_run_html",
    "export_suite_run_pdf",
    "export_plan_run_html",
    "export_plan_run_pdf",
    "junit",
    "reports",
]
