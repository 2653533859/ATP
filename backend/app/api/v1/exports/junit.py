"""导出包 - JUnit XML 导出端点。

可被测试 monkeypatch 的符号通过 ``app.api.v1.exports`` 模块访问。
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

import app.api.v1.exports as _exp
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.case import TestRun
from app.models.plan import PlanRun
from app.models.suite import SuiteRun
from app.models.user import User
from app.services.case_reports import iteration_summary, load_report_details
from app.services.group_reports import load_by_ids as _load_by_ids
from app.services.junit import (
    append_group_outcome,
    append_suite,
    count_cases,
    run_time_attributes,
    sanitize_xml_text,
    write_outcome,
)

router = APIRouter(tags=["导出"])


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
    await _exp._assert_test_run_access(db, user, run)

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
    await _exp._assert_suite_run_access(db, user, suite_run)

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
    await _exp._assert_plan_run_access(db, user, plan_run)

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
