"""
导出接口

GET /runs/{id}/junit          单用例执行结果 JUnit XML
GET /suite-runs/{id}/junit    套件执行结果 JUnit XML
GET /plan-runs/{id}/junit     计划执行结果 JUnit XML
GET /runs/{id}/export/html    执行报告 HTML（内嵌截图）
GET /runs/{id}/export/pdf     执行报告 PDF
POST /runs/export/zip         批量导出多个 run 的 HTML 报告为 ZIP

E.1 模板可选：?template=summary|full（默认 full；summary 不渲染步骤请求/响应）
E.1 自定义封面：?cover_title=xxx&cover_logo_url=https://...
E.1 报告缓存：MinIO key reports/run-{id}/{template}-{updated_at}.html，命中直接返回
"""

import asyncio
import hashlib
import io
import logging
import xml.etree.ElementTree as ET
import zipfile

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import assert_project_access, get_current_user
from app.core.database import get_db
from app.core.minio_client import read_bytes
from app.core.object_refs import extract_object_name
from app.core.url_security import validate_public_http_url
from app.models.case import StepResult, TestCase, TestRun
from app.models.plan import PlanRun, TestPlan
from app.models.project import Module
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.case_reports import build_report_html as _build_report_html
from app.services.group_reports import (
    build_plan_run_report_html as _build_plan_run_report_html,
)
from app.services.group_reports import (
    build_suite_run_report_html as _build_suite_run_report_html,
)
from app.services.group_reports import (
    load_by_ids as _load_by_ids,
)
from app.services.junit import append_group_outcome, append_suite, count_cases, sanitize_xml_text, write_outcome

_extract_minio_object = extract_object_name
router = APIRouter(tags=["导出"])


async def _assert_test_run_access(db: AsyncSession, user: User, run: TestRun) -> None:
    case = await db.get(TestCase, run.case_id)
    module = await db.get(Module, case.module_id) if case else None
    if not module:
        raise HTTPException(status_code=404, detail="用例所属模块不存在")
    await assert_project_access(db, user, module.project_id, ProjectRole.viewer)


async def _assert_suite_run_access(db: AsyncSession, user: User, run: SuiteRun) -> None:
    suite = await db.get(TestSuite, run.suite_id)
    if not suite:
        raise HTTPException(status_code=404, detail="套件不存在")
    await assert_project_access(db, user, suite.project_id, ProjectRole.viewer)


async def _assert_plan_run_access(db: AsyncSession, user: User, run: PlanRun) -> None:
    plan = await db.get(TestPlan, run.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="测试计划不存在")
    await assert_project_access(db, user, plan.project_id, ProjectRole.viewer)


async def _validate_cover_logo_url(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return await asyncio.to_thread(validate_public_http_url, value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"封面 Logo 地址不安全: {exc}") from exc


@router.get("/runs/{run_id}/junit")
async def export_run_junit(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出单用例执行结果为 JUnit XML"""
    run = await db.get(TestRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    await _assert_test_run_access(db, user, run)

    result = await db.execute(select(StepResult).where(StepResult.run_id == run_id).order_by(StepResult.step_index))
    steps = result.scalars().all()
    run_status = getattr(run.status, "value", str(run.status))
    run_summary = getattr(run, "result_summary", None) or {}
    matrix_results = run_summary.get("device_matrix_results") if isinstance(run_summary, dict) else None
    has_matrix_results = isinstance(matrix_results, list) and bool(matrix_results)
    has_run_level_issue = (
        not steps and not has_matrix_results and run_status in {"failed", "error", "skipped", "cancelled"}
    )

    root = ET.Element("testsuites")
    suite_el = ET.SubElement(
        root,
        "testsuite",
        {
            "name": f"TestRun-{run.id}",
            "time": f"{(run.duration_ms or 0) / 1000:.3f}",
        },
    )

    if has_run_level_issue:
        tc = ET.SubElement(
            suite_el,
            "testcase",
            {
                "name": f"Run-{run.id}",
                "classname": f"TestRun-{run.id}",
                "time": f"{(run.duration_ms or 0) / 1000:.3f}",
            },
        )
        message = run.error_message or f"Run status: {run_status}"
        write_outcome(tc, run_status, message)
    elif has_matrix_results:
        for index, item in enumerate(matrix_results):
            item = item if isinstance(item, dict) else {}
            status = str(item.get("status") or "error")
            serial = str(item.get("serial") or f"Device-{index + 1}")
            duration_ms = item.get("duration_ms") if isinstance(item.get("duration_ms"), (int, float)) else 0
            tc = ET.SubElement(
                suite_el,
                "testcase",
                {
                    "name": serial,
                    "classname": f"TestRun-{run.id}-AndroidMatrix",
                    "time": f"{duration_ms / 1000:.3f}",
                },
            )
            write_outcome(tc, status, item.get("error"))
    else:
        for step in steps:
            tc = ET.SubElement(
                suite_el,
                "testcase",
                {
                    "name": step.name or f"Step-{step.step_index}",
                    "classname": f"TestRun-{run.id}",
                    "time": f"{(step.duration_ms or 0) / 1000:.3f}",
                },
            )
            write_outcome(tc, step.status.value, step.error_message)
    if run_status == "cancelled" and not has_run_level_issue and suite_el.find("testcase/error") is None:
        tc = ET.SubElement(suite_el, "testcase", {"name": f"Run-{run.id}", "classname": f"TestRun-{run.id}"})
        write_outcome(tc, run_status, run.error_message)
    count_cases(suite_el)

    xml_bytes = ET.tostring(root, encoding="unicode", xml_declaration=True)
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f"attachment; filename=run-{run_id}-junit.xml"},
    )


@router.get("/suite-runs/{run_id}/junit")
async def export_suite_run_junit(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出套件执行结果为 JUnit XML"""
    suite_run = await db.get(SuiteRun, run_id)
    if not suite_run:
        raise HTTPException(status_code=404, detail="套件执行记录不存在")
    await _assert_suite_run_access(db, user, suite_run)

    root = ET.Element("testsuites")
    case_runs = suite_run.case_run_ids or []
    runs_by_id = await _load_by_ids(db, TestRun, (item.get("run_id") for item in case_runs))
    append_suite(root, f"SuiteRun-{suite_run.id}", suite_run, runs_by_id)

    xml_bytes = ET.tostring(root, encoding="unicode", xml_declaration=True)
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f"attachment; filename=suite-run-{run_id}-junit.xml"},
    )


@router.get("/plan-runs/{run_id}/junit")
async def export_plan_run_junit(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出计划执行结果为 JUnit XML（包含所有套件）"""
    plan_run = await db.get(PlanRun, run_id)
    if not plan_run:
        raise HTTPException(status_code=404, detail="计划执行记录不存在")
    await _assert_plan_run_access(db, user, plan_run)

    root = ET.Element("testsuites")
    suite_runs = plan_run.suite_run_ids or []
    suite_runs_by_id = await _load_by_ids(db, SuiteRun, (item.get("suite_run_id") for item in suite_runs))
    runs_by_id = await _load_by_ids(
        db,
        TestRun,
        (cr.get("run_id") for sr in suite_runs_by_id.values() for cr in (sr.case_run_ids or [])),
    )

    for item in suite_runs:
        raw_suite_name = item.get("suite_name") or f"Suite-{item.get('suite_id', '?')}"
        suite_name = sanitize_xml_text(raw_suite_name)
        suite_run_id = item.get("suite_run_id")

        if not suite_run_id:
            ts = ET.SubElement(root, "testsuite", {"name": suite_name, "time": "0"})
            tc = ET.SubElement(ts, "testcase", {"name": suite_name, "classname": f"PlanRun-{run_id}"})
            skipped = item.get("status") == "skipped"
            write_outcome(
                tc,
                "skipped" if skipped else "error",
                item.get("error") or ("Skipped" if skipped else "Suite not found"),
            )
            count_cases(ts)
            continue
        sr = suite_runs_by_id.get(suite_run_id)
        if sr:
            append_suite(root, suite_name, sr, runs_by_id)
    append_group_outcome(root, plan_run, f"PlanRun-{run_id}")

    xml_bytes = ET.tostring(root, encoding="unicode", xml_declaration=True)
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f"attachment; filename=plan-run-{run_id}-junit.xml"},
    )


# ── HTML / PDF 报告导出 ─────────────────────────────────────

logger = logging.getLogger(__name__)


def _report_cache_object_name(run: TestRun, template_mode: str, cover_signature: str) -> str:
    """构造 MinIO 缓存 key。包含 updated_at（毫秒）+ template + cover hash，保证内容变化即失效。"""
    ts = ""
    if run.updated_at:
        ts = run.updated_at.strftime("%Y%m%d%H%M%S%f")
    suffix = hashlib.md5(
        f"{template_mode}|{cover_signature}|{ts}".encode(),
        usedforsecurity=False,
    ).hexdigest()[:12]
    return f"reports/run-{run.id}/{template_mode}-{suffix}.html"


def _try_read_cached_report(object_name: str) -> bytes | None:
    try:
        return read_bytes(object_name)
    except Exception:
        return None


def _try_write_cached_report(object_name: str, html: str) -> None:
    try:
        from app.core.minio_client import upload_bytes

        upload_bytes(object_name, html.encode("utf-8"), content_type="text/html; charset=utf-8")
    except Exception as exc:
        logger.warning(f"report cache write skipped: {exc}")


async def _render_pdf_from_html(html: str) -> bytes:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(html, wait_until="networkidle")
        pdf_bytes = await page.pdf(
            format="A4",
            print_background=True,
            margin={
                "top": "20mm",
                "bottom": "20mm",
                "left": "15mm",
                "right": "15mm",
            },
        )
        await browser.close()
    return pdf_bytes


@router.get("/runs/{run_id}/export/html")
async def export_run_html(
    run_id: int,
    template: str = Query("full", pattern="^(full|summary)$"),
    cover_title: str | None = Query(None, max_length=200),
    cover_logo_url: str | None = Query(None, max_length=500),
    use_cache: bool = Query(True, description="命中 MinIO 缓存则直接返回"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出执行报告为 HTML（截图内嵌 base64）。

    E.1: template=summary 不渲染请求/响应/截图；cover_title/cover_logo_url 自定义封面；
    use_cache=True 时命中 MinIO 缓存直接返回，缓存 key 含 updated_at 自动失效。
    """
    run = await db.get(TestRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    await _assert_test_run_access(db, user, run)
    cover_logo_url = await _validate_cover_logo_url(cover_logo_url)

    cover_sig = f"{cover_title or ''}|{cover_logo_url or ''}"
    run_status_val = getattr(run.status, "value", run.status)
    cacheable = run_status_val in {"passed", "failed", "error", "skipped", "cancelled"} and run.updated_at is not None
    cache_obj = _report_cache_object_name(run, template, cover_sig) if cacheable else ""
    if use_cache and cacheable:
        cached = await asyncio.to_thread(_try_read_cached_report, cache_obj)
        if cached:
            return Response(
                content=cached,
                media_type="text/html; charset=utf-8",
                headers={
                    "Content-Disposition": f"attachment; filename=run-{run_id}-report.html",
                    "X-Atp-Cache": "hit",
                },
            )

    result = await db.execute(select(StepResult).where(StepResult.run_id == run_id).order_by(StepResult.step_index))
    steps = result.scalars().all()

    case = await db.get(TestCase, run.case_id)
    case_name = case.name if case else f"Case-{run.case_id}"
    case_type = case.case_type.value if case else ""

    html = await _build_report_html(
        run,
        list(steps),
        case_name,
        case_type,
        template_mode=template,
        cover_title=cover_title,
        cover_logo_url=cover_logo_url,
    )
    if cacheable:
        await asyncio.to_thread(_try_write_cached_report, cache_obj, html)
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=run-{run_id}-report.html",
            "X-Atp-Cache": "miss",
        },
    )


@router.get("/runs/{run_id}/export/pdf")
async def export_run_pdf(
    run_id: int,
    template: str = Query("full", pattern="^(full|summary)$"),
    cover_title: str | None = Query(None, max_length=200),
    cover_logo_url: str | None = Query(None, max_length=500),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出执行报告为 PDF（通过 Playwright 渲染 HTML）"""
    run = await db.get(TestRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    await _assert_test_run_access(db, user, run)
    cover_logo_url = await _validate_cover_logo_url(cover_logo_url)

    result = await db.execute(select(StepResult).where(StepResult.run_id == run_id).order_by(StepResult.step_index))
    steps = result.scalars().all()

    case = await db.get(TestCase, run.case_id)
    case_name = case.name if case else f"Case-{run.case_id}"
    case_type = case.case_type.value if case else ""

    html = await _build_report_html(
        run,
        list(steps),
        case_name,
        case_type,
        template_mode=template,
        cover_title=cover_title,
        cover_logo_url=cover_logo_url,
        include_video=False,
    )
    pdf_bytes = await _render_pdf_from_html(html)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=run-{run_id}-report.pdf"},
    )


@router.post("/runs/export/zip")
async def export_runs_zip(
    payload: dict = Body(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """批量导出多个执行记录的 HTML 报告为 ZIP（E.1）。

    body: {"run_ids": [int], "template": "full"|"summary", "cover_title": str?, "cover_logo_url": str?}
    最多 50 个 run_id；逐个生成 HTML 后打包，缺失的 run 跳过并在 _missing.txt 中记录。
    """
    run_ids = payload.get("run_ids") or []
    if not isinstance(run_ids, list) or not run_ids:
        raise HTTPException(status_code=400, detail="run_ids 不能为空")
    if len(run_ids) > 50:
        raise HTTPException(status_code=400, detail="单次最多导出 50 条")

    template_mode = payload.get("template", "full")
    if template_mode not in ("full", "summary"):
        raise HTTPException(status_code=400, detail="template 仅支持 full|summary")
    cover_title = payload.get("cover_title")
    cover_logo_url = await _validate_cover_logo_url(payload.get("cover_logo_url"))

    buf = io.BytesIO()
    missing: list[int] = []
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rid in run_ids:
            try:
                rid_int = int(rid)
            except (TypeError, ValueError):
                missing.append(rid)
                continue
            run = await db.get(TestRun, rid_int)
            if not run:
                missing.append(rid_int)
                continue
            await _assert_test_run_access(db, user, run)
            result = await db.execute(
                select(StepResult).where(StepResult.run_id == rid_int).order_by(StepResult.step_index)
            )
            steps = result.scalars().all()
            case = await db.get(TestCase, run.case_id)
            case_name = case.name if case else f"Case-{run.case_id}"
            case_type = case.case_type.value if case else ""
            html = await _build_report_html(
                run,
                list(steps),
                case_name,
                case_type,
                template_mode=template_mode,
                cover_title=cover_title,
                cover_logo_url=cover_logo_url,
            )
            zf.writestr(f"run-{rid_int}-report.html", html)
        if missing:
            zf.writestr(
                "_missing.txt",
                "以下 run_id 未找到或无效：\n" + "\n".join(str(m) for m in missing),
            )

    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=runs-bundle.zip"},
    )


@router.get("/suite-runs/{run_id}/export/html")
async def export_suite_run_html(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    suite_run = await db.get(SuiteRun, run_id)
    if not suite_run:
        raise HTTPException(status_code=404, detail="套件执行记录不存在")
    await _assert_suite_run_access(db, user, suite_run)

    html = await _build_suite_run_report_html(db, suite_run)
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=suite-run-{run_id}-report.html"},
    )


@router.get("/suite-runs/{run_id}/export/pdf")
async def export_suite_run_pdf(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    suite_run = await db.get(SuiteRun, run_id)
    if not suite_run:
        raise HTTPException(status_code=404, detail="套件执行记录不存在")
    await _assert_suite_run_access(db, user, suite_run)

    html = await _build_suite_run_report_html(db, suite_run)
    pdf_bytes = await _render_pdf_from_html(html)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=suite-run-{run_id}-report.pdf"},
    )


@router.get("/plan-runs/{run_id}/export/html")
async def export_plan_run_html(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    plan_run = await db.get(PlanRun, run_id)
    if not plan_run:
        raise HTTPException(status_code=404, detail="计划执行记录不存在")
    await _assert_plan_run_access(db, user, plan_run)

    html = await _build_plan_run_report_html(db, plan_run)
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=plan-run-{run_id}-report.html"},
    )


@router.get("/plan-runs/{run_id}/export/pdf")
async def export_plan_run_pdf(
    run_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    plan_run = await db.get(PlanRun, run_id)
    if not plan_run:
        raise HTTPException(status_code=404, detail="计划执行记录不存在")
    await _assert_plan_run_access(db, user, plan_run)

    html = await _build_plan_run_report_html(db, plan_run)
    pdf_bytes = await _render_pdf_from_html(html)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=plan-run-{run_id}-report.pdf"},
    )
