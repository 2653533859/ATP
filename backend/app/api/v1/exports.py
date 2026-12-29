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
E.1 报告缓存：MinIO key reports/run-{id}/{template}-{版本摘要}.html，校验父子运行版本后返回
"""

import asyncio
import base64
import hashlib
import io
import ipaddress
import logging
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import urlparse, urlunparse
from weakref import WeakKeyDictionary

import httpx

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.api.deps import assert_project_access, get_current_user
from app.core.database import get_db
from app.core.minio_client import read_bytes
from app.core.object_refs import extract_object_name
from app.core.url_security import resolve_public_http_url, validate_public_http_url
from app.models.case import TestCase, TestRun
from app.models.plan import PlanRun, TestPlan
from app.models.project import Module
from app.models.suite import SuiteRun, TestSuite
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.case_reports import build_report_html as _build_report_html
from app.services.case_reports import iteration_summary, load_report_details, load_report_details_batch
from app.services.group_reports import (
    build_plan_run_report_html as _build_plan_run_report_html,
)
from app.services.group_reports import (
    build_suite_run_report_html as _build_suite_run_report_html,
)
from app.services.group_reports import (
    load_by_ids as _load_by_ids,
)
from app.services.junit import (
    append_group_outcome,
    append_suite,
    count_cases,
    run_time_attributes,
    sanitize_xml_text,
    write_outcome,
)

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


_PDF_RENDER_SEMAPHORES: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()
_MAX_COVER_LOGO_BYTES = 512 * 1024
_ALLOWED_LOGO_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def _get_pdf_render_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _PDF_RENDER_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(2)
        _PDF_RENDER_SEMAPHORES[loop] = sem
    return sem


_DEFAULT_VALIDATE_PUBLIC_HTTP_URL = validate_public_http_url


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


async def _resolve_cover_logo_target(value: str | None) -> tuple[str, str | None] | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        if validate_public_http_url is _DEFAULT_VALIDATE_PUBLIC_HTTP_URL:
            safe_url, pinned_ip = await asyncio.to_thread(resolve_public_http_url, value.strip())
            return safe_url, pinned_ip
        safe_url = await asyncio.to_thread(validate_public_http_url, value.strip())
        if not safe_url:
            return None
        return safe_url, None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"封面 Logo 地址不安全: {exc}") from exc


async def _validate_cover_logo_url(value: str | None) -> str | None:
    resolved = await _resolve_cover_logo_target(value)
    return resolved[0] if resolved else None


async def _inline_cover_logo_for_pdf(value: str | None) -> str | None:
    """拉取公网封面 Logo 并内联为 data URI，禁止 HTTP 重定向与 DNS Rebinding 绕过 SSRF 校验。"""
    resolved = await _resolve_cover_logo_target(value)
    if not resolved:
        return None
    safe_url, pinned_ip = resolved
    parsed = urlparse(safe_url)
    hostname = parsed.hostname or ""
    request_url = safe_url
    headers: dict[str, str] = {}
    extensions: dict[str, str] = {}
    if pinned_ip and hostname:
        ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
        host_header = f"[{hostname}]" if ":" in hostname else hostname
        port_part = f":{parsed.port}" if parsed.port is not None else ""
        request_url = urlunparse(parsed._replace(netloc=f"{ip_host}{port_part}"))
        headers["Host"] = f"{host_header}{port_part}"
        if parsed.scheme == "https" and not _is_ip_literal(hostname):
            extensions["sni_hostname"] = hostname
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=5.0) as client:
            async with client.stream(
                "GET",
                request_url,
                headers=headers or None,
                extensions=extensions or None,
            ) as resp:
                if 300 <= resp.status_code < 400:
                    raise HTTPException(status_code=400, detail="封面 Logo 地址不允许重定向")
                if resp.status_code != 200:
                    raise HTTPException(status_code=400, detail=f"封面 Logo 拉取失败 (HTTP {resp.status_code})")
                content_type = (resp.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
                if content_type not in _ALLOWED_LOGO_CONTENT_TYPES:
                    raise HTTPException(status_code=400, detail="不支持的封面 Logo 图片类型")
                content_length = resp.headers.get("content-length")
                if content_length:
                    try:
                        if int(content_length) > _MAX_COVER_LOGO_BYTES:
                            raise HTTPException(status_code=400, detail="封面 Logo 大小不能超过 512KB")
                    except ValueError:
                        pass
                buf = bytearray()
                async for chunk in resp.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > _MAX_COVER_LOGO_BYTES:
                        raise HTTPException(status_code=400, detail="封面 Logo 大小不能超过 512KB")
                raw_bytes = bytes(buf)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=400, detail=f"封面 Logo 拉取失败: {exc}") from exc
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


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

    steps, iterations = await load_report_details(db, run)
    run_status = getattr(run.status, "value", str(run.status))
    run_summary = getattr(run, "result_summary", None) or {}
    matrix_results = run_summary.get("device_matrix_results") if isinstance(run_summary, dict) else None
    has_matrix_results = isinstance(matrix_results, list) and bool(matrix_results)
    totals = None if steps or has_matrix_results else iteration_summary(run, len(iterations))
    export_parent = not (steps or iterations or has_matrix_results) and (
        run_status in {"failed", "error", "skipped", "cancelled"} or (totals is not None and run_status == "passed")
    )

    root = ET.Element("testsuites")
    suite_el = ET.SubElement(
        root,
        "testsuite",
        {
            "name": f"TestRun-{run.id}",
            **run_time_attributes(run),
        },
    )

    if totals and totals.missing:
        props = ET.SubElement(suite_el, "properties")
        ET.SubElement(props, "property", {"name": "iteration_details_missing", "value": str(totals.missing)})
    if export_parent:
        tc = ET.SubElement(
            suite_el,
            "testcase",
            {
                "name": f"Run-{run.id}",
                "classname": f"TestRun-{run.id}",
                **run_time_attributes(run),
            },
        )
        write_outcome(tc, run_status, getattr(run, "error_message", None) or f"Run status: {run_status}")
    elif has_matrix_results:
        for index, item in enumerate(matrix_results):
            item = item if isinstance(item, dict) else {}
            status = str(item.get("status") or "error")
            serial = sanitize_xml_text(item.get("serial") or f"Device-{index + 1}")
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
    elif iterations:
        for child in iterations:
            tc = ET.SubElement(
                suite_el,
                "testcase",
                {
                    "name": f"Iteration-{child.iteration_index + 1} (Run-{child.id})",
                    "classname": f"TestRun-{run.id}-Dataset",
                    **run_time_attributes(child),
                },
            )
            write_outcome(tc, child.status, child.error_message)
        append_group_outcome(suite_el, run, f"Run-{run.id}", cancel_as_skip=False)
    else:
        for step in steps:
            tc = ET.SubElement(
                suite_el,
                "testcase",
                {
                    "name": sanitize_xml_text(step.name or f"Step-{step.step_index}"),
                    "classname": f"TestRun-{run.id}",
                    "time": f"{(step.duration_ms or 0) / 1000:.3f}",
                },
            )
            write_outcome(tc, getattr(step.status, "value", step.status), step.error_message)
    if run_status == "cancelled" and not export_parent and suite_el.find("testcase/error") is None:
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
            skipped = item.get("status") in {"skipped", "cancelled"}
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
    """按运行更新时间、模板、封面和迭代版本生成 MinIO 缓存键。"""
    ts = ""
    if run.updated_at:
        ts = run.updated_at.strftime("%Y%m%d%H%M%S%f")
    suffix = hashlib.md5(
        f"s01-v3|{template_mode}|{cover_signature}|{ts}".encode(),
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

    sem = _get_pdf_render_semaphore()
    try:
        await asyncio.wait_for(sem.acquire(), timeout=30.0)
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=503, detail="PDF 渲染服务繁忙，请稍后重试") from exc

    async def _render_once() -> bytes:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()

                async def _block_network(route) -> None:
                    url = str(getattr(getattr(route, "request", None), "url", "") or "").lower()
                    if url.startswith("about:") or url.startswith("data:image/"):
                        await route.continue_()
                        return
                    await route.abort()

                await page.route("**/*", _block_network)
                await page.set_content(html, wait_until="load")
                return await page.pdf(
                    format="A4",
                    print_background=True,
                    margin={
                        "top": "20mm",
                        "bottom": "20mm",
                        "left": "15mm",
                        "right": "15mm",
                    },
                )
            finally:
                try:
                    await asyncio.wait_for(browser.close(), timeout=5.0)
                except Exception:
                    pass

    try:
        try:
            return await asyncio.wait_for(_render_once(), timeout=60.0)
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail="PDF 渲染超时，请稍后重试") from exc
    finally:
        sem.release()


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
    use_cache=True 时可直接返回 MinIO 缓存。数据集父报告同时校验子运行版本。
    """
    run = await db.get(TestRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    await _assert_test_run_access(db, user, run)
    cover_logo_url = await _validate_cover_logo_url(cover_logo_url)

    cover_sig = f"{cover_title or ''}|{cover_logo_url or ''}"
    run_status_val = getattr(run.status, "value", run.status)
    cacheable = run_status_val in {"passed", "failed", "error", "skipped", "cancelled"} and run.updated_at is not None
    dataset_parent = iteration_summary(run) is not None
    if cacheable and dataset_parent:
        # 单独删除或更新迭代不会改变父运行的 updated_at。只读取同用例明细的版本信息。
        revision = await db.execute(
            select(func.count(TestRun.id), func.max(TestRun.id), func.max(TestRun.updated_at)).where(
                TestRun.parent_run_id == run.id, TestRun.case_id == run.case_id, TestRun.iteration_index.is_not(None)
            )
        )
        count, last_id, updated = revision.one()
        cover_sig += f"|iterations:{count}:{last_id}:{updated}"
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

    steps, iterations = await load_report_details(db, run)

    case = await db.get(TestCase, run.case_id)
    case_name = case.name if case else f"Case-{run.case_id}"
    case_type = case.case_type.value if case else ""

    html = await _build_report_html(
        run,
        steps,
        case_name,
        case_type,
        iterations=iterations,
        template_mode=template,
        cover_title=cover_title,
        cover_logo_url=cover_logo_url,
    )
    # 历史数据缺少迭代摘要，无法在读取缓存之前识别依赖关系，按实际明细渲染。
    if cacheable and (dataset_parent or not iterations):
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
    cover_logo_url = await _inline_cover_logo_for_pdf(cover_logo_url)

    steps, iterations = await load_report_details(db, run)

    case = await db.get(TestCase, run.case_id)
    case_name = case.name if case else f"Case-{run.case_id}"
    case_type = case.case_type.value if case else ""

    html = await _build_report_html(
        run,
        steps,
        case_name,
        case_type,
        iterations=iterations,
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


def _parse_zip_run_id(value: object) -> int | None:
    # 与 test_runs.id 的有符号 INTEGER 一致。禁止 int(True)、int(1.9) 意外选中其他报告。
    if isinstance(value, str):
        digits = value.strip().lstrip("0")
        if not (digits.isascii() and digits.isdecimal() and len(digits) <= 10):
            return None
        value = int(digits)
    return value if type(value) is int and 0 < value <= 2_147_483_647 else None


async def _load_zip_runs(db: AsyncSession, user: User, ids: list[int]) -> dict[int, tuple[TestRun, str, str]]:
    """批次内每个项目只鉴权一次，全部通过后才读取步骤和渲染报告。"""
    if not ids:
        return {}
    result = await db.execute(
        select(TestRun, TestCase.name, TestCase.case_type, Module.project_id)
        .outerjoin(TestCase, TestCase.id == TestRun.case_id)
        .outerjoin(Module, Module.id == TestCase.module_id)
        .options(
            load_only(
                TestRun.id,
                TestRun.case_id,
                TestRun.parent_run_id,
                TestRun.status,
                TestRun.duration_ms,
                TestRun.error_message,
                TestRun.result_summary,
            )
        )
        .where(TestRun.id.in_(ids))
    )
    rows = {row[0].id: row for row in result.all()}
    reports = {}
    authorized = set()
    for run_id in ids:
        if run_id not in rows:
            continue
        run, name, case_type, project_id = rows[run_id]
        if project_id is None:
            raise HTTPException(status_code=404, detail="用例所属模块不存在")
        if project_id not in authorized:
            await assert_project_access(db, user, project_id, ProjectRole.viewer)
            authorized.add(project_id)
        reports[run_id] = (run, name, case_type.value)
    return reports


@router.post("/runs/export/zip")
async def export_runs_zip(
    payload: dict = Body(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """批量导出多个执行记录的 HTML 报告为 ZIP（E.1）。

    body: {"run_ids": [int], "template": "full"|"summary", "cover_title": str?, "cover_logo_url": str?}
    最多 50 个 run_id，按首次出现顺序打包，缺失和无效编号记入 _missing.txt。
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

    parsed = [(_parse_zip_run_id(raw), raw) for raw in run_ids]
    ids = list(dict.fromkeys(rid for rid, _ in parsed if rid is not None))
    reports = await _load_zip_runs(db, user, ids)
    missing = dict.fromkeys(str(raw if rid is None else rid) for rid, raw in parsed if rid not in reports)
    details = await load_report_details_batch(db, [report[0] for report in reports.values()])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for run_id, (run, case_name, case_type) in reports.items():
            steps, iterations = details[run_id]
            html = await _build_report_html(
                run,
                steps,
                case_name,
                case_type,
                iterations=iterations,
                template_mode=template_mode,
                cover_title=cover_title,
                cover_logo_url=cover_logo_url,
            )
            zf.writestr(f"run-{run_id}-report.html", html)
        if missing:
            zf.writestr(
                "_missing.txt",
                "以下 run_id 未找到或无效：\n" + "\n".join(missing),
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
