"""导出包 - HTML / PDF / ZIP 报告导出端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.exports`` 模块访问。
"""

from __future__ import annotations

import asyncio
import io
import zipfile

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

import app.api.v1.exports as _exp
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.case import TestCase, TestRun
from app.models.plan import PlanRun
from app.models.project import Module
from app.models.suite import SuiteRun
from app.models.user import User
from app.models.user_project import ProjectRole
from app.services.case_reports import iteration_summary, load_report_details, load_report_details_batch

from .rendering import (
    _inline_cover_logo_for_pdf,
    _report_cache_object_name,
    _validate_cover_logo_url,
)

router = APIRouter(tags=["导出"])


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
            await _exp.assert_project_access(db, user, project_id, ProjectRole.viewer)
            authorized.add(project_id)
        reports[run_id] = (run, name, case_type.value)
    return reports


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
    await _exp._assert_test_run_access(db, user, run)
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
        cached = await asyncio.to_thread(_exp._try_read_cached_report, cache_obj)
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

    html = await _exp._build_report_html(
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
        await asyncio.to_thread(_exp._try_write_cached_report, cache_obj, html)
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
    await _exp._assert_test_run_access(db, user, run)
    cover_logo_url = await _inline_cover_logo_for_pdf(cover_logo_url)

    steps, iterations = await load_report_details(db, run)

    case = await db.get(TestCase, run.case_id)
    case_name = case.name if case else f"Case-{run.case_id}"
    case_type = case.case_type.value if case else ""

    html = await _exp._build_report_html(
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
    pdf_bytes = await _exp._render_pdf_from_html(html)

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
            html = await _exp._build_report_html(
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
    await _exp._assert_suite_run_access(db, user, suite_run)

    html = await _exp._build_suite_run_report_html(db, suite_run)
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
    await _exp._assert_suite_run_access(db, user, suite_run)

    html = await _exp._build_suite_run_report_html(db, suite_run)
    pdf_bytes = await _exp._render_pdf_from_html(html)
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
    await _exp._assert_plan_run_access(db, user, plan_run)

    html = await _exp._build_plan_run_report_html(db, plan_run)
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
    await _exp._assert_plan_run_access(db, user, plan_run)

    html = await _exp._build_plan_run_report_html(db, plan_run)
    pdf_bytes = await _exp._render_pdf_from_html(html)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=plan-run-{run_id}-report.pdf"},
    )
