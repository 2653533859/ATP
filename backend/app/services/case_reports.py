"""单用例 HTML 渲染，供导出与桌面执行完成通知复用。"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from urllib.parse import urlparse

from jinja2 import Environment, select_autoescape
from sqlalchemy import case, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.core.minio_client import read_bytes
from app.core.object_refs import extract_object_name
from app.models.case import RunStatus, StepResult, TestRun
from app.services.group_reports import format_duration, normalize_status
from app.services.sensitive_data_redactor import redact_sensitive_text, redact_url_credentials

logger = logging.getLogger(__name__)

_TEMPLATE_ENV = Environment(autoescape=select_autoescape(["html", "xml"]))

_REPORT_TEMPLATE = _TEMPLATE_ENV.from_string("""\
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{{ cover_title or (case_name ~ ' - 执行报告') }}</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:32px;color:#333;background:#fff}
h1{font-size:24px;margin-bottom:12px}
h2{font-size:18px;margin:24px 0 12px}
.cover{display:flex;align-items:center;gap:16px;margin-bottom:24px;padding-bottom:16px;border-bottom:2px solid #1890ff}
.cover img{max-height:48px}
.cover .title{font-size:22px;font-weight:600;color:#1890ff}
.meta-table,.step-table{border-collapse:collapse;width:100%}
.meta-table{margin-bottom:20px}
.meta-table td,.meta-table th,.step-table td,.step-table th{border:1px solid #e8e8e8;padding:8px 12px;text-align:left;font-size:13px;vertical-align:top}
.meta-table th,.step-table th{background:#fafafa;color:#595959}
.badge{display:inline-block;padding:2px 10px;border-radius:4px;font-size:12px;font-weight:600;color:#fff}
.badge-passed{background:#52c41a}.badge-failed{background:#ff4d4f}
.badge-error{background:#fa8c16}.badge-running{background:#1890ff}
.badge-pending{background:#d9d9d9;color:#666}.badge-skipped,.badge-cancelled{background:#bfbfbf;color:#666}
.error-box{background:#fff2f0;border:1px solid #ffccc7;border-radius:4px;padding:8px 12px;color:#cf1322;font-size:13px;white-space:pre-wrap;word-break:break-all}
.screenshot{max-width:100%;border:1px solid #f0f0f0;border-radius:6px;margin-top:8px}
.matrix-table{margin-bottom:20px}
.muted{color:#999}
.footer{margin-top:32px;padding-top:16px;border-top:1px solid #f0f0f0;color:#999;font-size:12px;text-align:center}
</style>
</head>
<body>
{% if cover_title or cover_logo_url %}
<div class="cover">
  {% if cover_logo_url %}<img src="{{ cover_logo_url }}" alt="logo">{% endif %}
  <div class="title">{{ cover_title or case_name }}</div>
</div>
{% endif %}
<h1>{{ case_name }} 执行报告 {% if template_mode == 'summary' %}<span style="font-size:13px;color:#999">(简洁版)</span>{% endif %}</h1>
{% if video_url %}
<div style="margin:16px 0 24px">
  <h2 style="margin-top:0">执行录像</h2>
  <video controls preload="metadata" style="max-width:100%;border:1px solid #f0f0f0;border-radius:6px" src="{{ video_url }}"></video>
  <p class="muted" style="margin-top:4px;font-size:12px">如视频无法播放，<a href="{{ video_url }}" target="_blank">点此直接下载</a></p>
</div>
{% endif %}
<table class="meta-table">
<tr><th>执行 ID</th><td>{{ run.id }}</td><th>状态</th><td><span class="badge badge-{{ run_status }}">{{ run_status }}</span></td></tr>
<tr><th>用例类型</th><td>{{ case_type or '-' }}</td><th>耗时</th><td>{{ run_duration }}</td></tr>
<tr><th>生成时间</th><td>{{ now }}</td><th>错误信息</th><td>{% if run_error_message %}<span class="error-box">{{ run_error_message }}</span>{% else %}<span class="muted">-</span>{% endif %}</td></tr>
</table>
{% if device_matrix %}
<h2>Android 设备矩阵结果</h2>
<table class="step-table matrix-table">
<thead><tr><th>设备总数</th><th>通过</th><th>失败</th><th>异常</th></tr></thead>
<tbody><tr><td>{{ device_matrix.total }}</td><td>{{ device_matrix.passed }}</td><td>{{ device_matrix.failed }}</td><td>{{ device_matrix.error }}</td></tr></tbody>
</table>
<table class="step-table matrix-table">
<thead><tr><th>设备</th><th>子运行 ID</th><th>状态</th><th>耗时</th><th>错误信息</th></tr></thead>
<tbody>
{% for item in device_matrix.results %}
<tr><td>{{ item.serial or '未知设备' }}</td><td>{{ item.run_id or '-' }}</td><td><span class="badge badge-{{ item.status }}">{{ item.status }}</span></td><td>{{ '%.1fs' % ((item.duration_ms or 0) / 1000) }}</td><td>{% if item.error %}<span class="error-box">{{ item.error }}</span>{% else %}<span class="muted">-</span>{% endif %}</td></tr>
{% endfor %}
</tbody>
</table>
{% endif %}
{% if iterations or iteration_total %}
<h2>数据集迭代明细</h2>
{% if iteration_summary and iteration_summary.missing %}
<p>保留 {{ iterations|length }} 条迭代明细，缺失 {{ iteration_summary.missing }} 条。{% if iteration_summary.passed is not none %}父执行记录已通过 {{ iteration_summary.passed }} 条。{% endif %}</p>
{% else %}
<p>已创建 {{ iterations|length }}{% if iteration_total %} / {{ iteration_total }}{% endif %} 条，已通过 {{ iterations|selectattr('status', 'equalto', 'passed')|list|length }} 条</p>
{% endif %}
{% if iterations %}
<table class="step-table">
<thead><tr><th>迭代序号</th><th>子运行 ID</th><th>状态</th><th>耗时</th>{% if template_mode != 'summary' %}<th>错误信息</th>{% endif %}</tr></thead>
<tbody>
{% for item in iterations %}
<tr>
<td>{{ item.number }}</td><td>#{{ item.id }}</td>
<td><span class="badge badge-{{ item.status }}">{{ item.status }}</span></td><td>{{ item.duration }}</td>
{% if template_mode != 'summary' %}
<td>{% if item.error %}<span class="error-box">{{ item.error }}</span>{% else %}<span class="muted">-</span>{% endif %}</td>
{% endif %}
</tr>
{% endfor %}
</tbody>
</table>
{% endif %}
{% else %}
<h2>步骤明细</h2>
{% if steps %}
<table class="step-table">
<thead><tr><th>序号</th><th>步骤</th><th>状态</th><th>耗时</th>{% if template_mode != 'summary' %}<th>错误信息</th><th>截图</th>{% endif %}</tr></thead>
<tbody>
{% for step in steps %}
<tr>
<td>{{ step.step_index }}</td>
<td>{{ step.name or '-' }}</td>
<td><span class="badge badge-{{ step.status }}">{{ step.status }}</span></td>
<td>{{ '%.1fs' % ((step.duration_ms or 0) / 1000) }}</td>
{% if template_mode != 'summary' %}
<td>{% if step.error_message %}<span class="error-box">{{ step.error_message }}</span>{% else %}<span class="muted">-</span>{% endif %}</td>
<td>{% if step.screenshot_b64 %}<img class="screenshot" src="data:image/png;base64,{{ step.screenshot_b64 }}" alt="step screenshot" />{% else %}<span class="muted">-</span>{% endif %}</td>
{% endif %}
</tr>
{% endfor %}
</tbody>
</table>
{% else %}
<p class="muted">暂无步骤明细</p>
{% endif %}
{% endif %}
<div class="footer">ATP 自动化测试平台 &mdash; 报告生成于 {{ now }}</div>
</body>
</html>
""")


def _is_safe_screenshot_object(obj_name: str, run_id: int | None) -> bool:
    normalized = obj_name.strip().lstrip("/")
    if not normalized or "\\" in normalized or ".." in normalized.split("/"):
        return False
    if normalized.startswith("screenshots/"):
        if normalized.startswith("screenshots/runs/") and run_id is not None:
            return normalized.startswith(f"screenshots/runs/{run_id}/")
        return True
    if run_id is not None:
        return normalized.startswith((f"android-artifacts/runs/{run_id}/", f"ios-artifacts/runs/{run_id}/"))
    return normalized.startswith(("android-artifacts/runs/", "ios-artifacts/runs/"))


_SAFE_IMAGE_DATA_URI_RE = re.compile(r"^data:image/(?:png|jpeg|jpg|gif|webp);base64,[A-Za-z0-9+/=]+$")


def _sanitize_cover_logo_url(value: object) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        if _SAFE_IMAGE_DATA_URI_RE.fullmatch(cleaned):
            return cleaned
    return _sanitize_report_url(value)


def _sanitize_report_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.startswith("/api/v1/storage/media/") and not cleaned.startswith("//"):
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
        return cleaned
    return None


async def _build_report_steps_view(steps: list[StepResult], *, run_id: int | None = None) -> list[dict]:
    semaphore = asyncio.Semaphore(8)

    async def _render_step(step: StepResult) -> dict:
        screenshot_b64 = ""
        if step.screenshot_url:
            obj_name = extract_object_name(step.screenshot_url)
            if obj_name and _is_safe_screenshot_object(obj_name, run_id):
                try:
                    async with semaphore:
                        img_bytes = await asyncio.to_thread(read_bytes, obj_name)
                    screenshot_b64 = base64.b64encode(img_bytes).decode()
                except Exception:
                    logger.warning(f"Failed to read screenshot: {obj_name}")
        return {
            "step_index": step.step_index,
            "name": step.name,
            "status": getattr(step.status, "value", step.status),
            "duration_ms": step.duration_ms,
            "error_message": redact_sensitive_text(step.error_message),
            "screenshot_b64": screenshot_b64,
        }

    return await asyncio.gather(*(_render_step(step) for step in steps))


def _build_device_matrix_report_view(summary: object) -> dict | None:
    """Normalize Android matrix results for the single-run HTML/PDF report."""
    if not isinstance(summary, dict):
        return None
    raw_results = summary.get("device_matrix_results")
    if not isinstance(raw_results, list):
        raw_results = summary.get("device_matrix_variants")
    if not isinstance(raw_results, list):
        return None

    results: list[dict] = []
    for index, raw in enumerate(raw_results):
        item = raw if isinstance(raw, dict) else {}
        duration_ms = item.get("duration_ms")
        results.append(
            {
                "run_id": item.get("run_id"),
                "index": item.get("index", index),
                "serial": str(item.get("serial") or ""),
                "status": normalize_status(item.get("status")),
                "duration_ms": duration_ms if isinstance(duration_ms, (int, float)) else None,
                "error": redact_sensitive_text(item.get("error")) or "",
            }
        )

    def count(key: str, fallback: int) -> int:
        value = summary.get(f"device_matrix_{key}")
        return int(value) if isinstance(value, (int, float)) else fallback

    return {
        "total": int(summary.get("device_matrix_total", len(results)) or len(results)),
        "passed": count("passed", sum(item["status"] == "passed" for item in results)),
        "failed": count("failed", sum(item["status"] == "failed" for item in results)),
        "error": count("error", sum(item["status"] == "error" for item in results)),
        "results": results,
    }


class ReportIteration(NamedTuple):
    id: int
    iteration_index: int
    status: RunStatus
    duration_ms: int | None
    error_message: str | None


class ReportDetails(NamedTuple):
    steps: list[StepResult]
    iterations: list[ReportIteration]


class IterationSummary(NamedTuple):
    total: int
    passed: int | None
    missing: int


def iteration_summary(run: TestRun, available: int = 0) -> IterationSummary | None:
    """按父运行已记录的结果判断明细缺失，未开始的迭代不计入。"""
    summary = getattr(run, "result_summary", None)
    if not isinstance(summary, dict) or getattr(run, "parent_run_id", None) is not None:
        return None
    total = summary.get("iteration_total")
    if type(total) is not int or total <= 0:
        return None

    def count(key: str) -> int | None:
        value = summary.get(key)
        return value if type(value) is int and 0 <= value <= total else None

    not_started = count("iteration_not_started")
    if not_started is not None:
        recorded = total - not_started
    else:
        keys = (
            "iteration_passed",
            "iteration_failed",
            "iteration_error",
            "iteration_skipped",
            "iteration_cancelled_count",
        )
        recorded = min(total, sum(count(key) or 0 for key in keys))
    return IterationSummary(total, count("iteration_passed"), max(0, recorded - available))


def _can_have_iterations(run: TestRun) -> bool:
    summary = getattr(run, "result_summary", None)
    matrix = isinstance(summary, dict) and ("device_matrix_results" in summary or "device_matrix_variants" in summary)
    return not matrix and getattr(run, "parent_run_id", None) is None and bool(getattr(run, "case_id", None))


async def load_report_details(db: AsyncSession, run: TestRun) -> ReportDetails:
    return (await load_report_details_batch(db, [run]))[run.id]


async def load_report_details_batch(db: AsyncSession, runs: list[TestRun]) -> dict[int, ReportDetails]:
    """批量读取已授权运行的报告明细，跳过步骤请求、响应和原始数据行。"""
    details = {run.id: ReportDetails([], []) for run in runs}
    if not details:
        return details
    result = await db.execute(
        select(StepResult)
        .options(
            load_only(
                StepResult.run_id,
                StepResult.step_index,
                StepResult.name,
                StepResult.status,
                StepResult.duration_ms,
                StepResult.error_message,
                StepResult.screenshot_url,
            )
        )
        .where(StepResult.run_id.in_(details.keys()))
        .order_by(StepResult.run_id, StepResult.step_index, StepResult.id)
    )
    for step in result.scalars().all():
        details[step.run_id].steps.append(step)

    parents = [(run.id, run.case_id) for run in runs if not details[run.id].steps and _can_have_iterations(run)]
    if not parents:
        return details

    # 接口断言失败时，原因可能只写在步骤上。只取首个失败原因，不加载请求、响应或数据行。
    failures = (RunStatus.failed, RunStatus.error)
    step_error = (
        select(StepResult.error_message)
        .where(
            StepResult.run_id == TestRun.id,
            StepResult.status.in_(failures),
            func.trim(StepResult.error_message) != "",
        )
        .order_by(StepResult.step_index, StepResult.id)
        .limit(1)
        .scalar_subquery()
    )
    error_message = func.coalesce(
        func.nullif(func.trim(TestRun.error_message), ""),
        case((TestRun.status.in_(failures), step_error)),
    )
    # 兼容早期没有 iteration_total 的记录。按实际子运行计数，不能用计划行数推测执行结果。
    # 只取列，避免批量导出时后续 db.get 命中只加载了部分字段的子运行。
    children = await db.execute(
        select(
            TestRun.parent_run_id,
            TestRun.id,
            TestRun.iteration_index,
            TestRun.status,
            TestRun.duration_ms,
            error_message,
        )
        .where(
            tuple_(TestRun.parent_run_id, TestRun.case_id).in_(parents),
            TestRun.iteration_index.is_not(None),
        )
        .order_by(TestRun.parent_run_id, TestRun.iteration_index, TestRun.id)
    )
    for parent_id, *row in children.all():
        details[parent_id].iterations.append(ReportIteration(*row))
    return details


async def build_report_html(
    run: TestRun,
    steps: list[StepResult],
    case_name: str,
    case_type: str = "",
    template_mode: str = "full",
    cover_title: str | None = None,
    cover_logo_url: str | None = None,
    include_video: bool = True,
    iterations: list[ReportIteration] | None = None,
) -> str:
    """构建 HTML 报告，截图内嵌为 base64。

    template_mode: "full"（默认，含错误信息+截图）/ "summary"（仅步骤名+状态+耗时）
    cover_title / cover_logo_url: 自定义封面标题与 Logo（E.1）
    include_video: 若 run.result_summary.video_url 存在则嵌入 <video>（P1.1）；
                   PDF 渲染路径应传 False（PDF 不支持视频）。
    """
    run_status = getattr(run.status, "value", str(run.status))
    tz_cst = timezone(timedelta(hours=8))
    rendered_steps = (
        await _build_report_steps_view(steps, run_id=getattr(run, "id", None))
        if template_mode == "full"
        else [
            {
                "step_index": s.step_index,
                "name": s.name,
                "status": getattr(s.status, "value", s.status),
                "duration_ms": s.duration_ms,
                "error_message": None,
                "screenshot_b64": "",
            }
            for s in steps
        ]
    )
    video_url = None
    if include_video:
        summary = getattr(run, "result_summary", None) or {}
        if isinstance(summary, dict):
            candidate = summary.get("video_url")
            if not isinstance(candidate, str) or not candidate:
                android_artifacts = summary.get("android_artifacts")
                if isinstance(android_artifacts, dict):
                    candidate = android_artifacts.get("screen_recording")
            video_url = redact_url_credentials(_sanitize_report_url(candidate)) if candidate else None
    safe_cover_logo_url = _sanitize_cover_logo_url(cover_logo_url)
    summary = getattr(run, "result_summary", None)
    device_matrix = _build_device_matrix_report_view(summary)
    totals = None if steps or device_matrix else iteration_summary(run, len(iterations or []))
    rendered_iterations = [
        {
            "number": child.iteration_index + 1,
            "id": child.id,
            "status": normalize_status(child.status),
            "duration": format_duration(child.duration_ms),
            "error": redact_sensitive_text(child.error_message) if template_mode != "summary" else None,
        }
        for child in iterations or []
    ]
    run_error_message = redact_sensitive_text(getattr(run, "error_message", None))
    html = _REPORT_TEMPLATE.render(
        run=run,
        run_duration=format_duration(getattr(run, "duration_ms", None)),
        run_error_message=run_error_message,
        run_status=run_status,
        steps=rendered_steps,
        case_name=case_name,
        case_type=case_type,
        template_mode=template_mode,
        cover_title=cover_title,
        cover_logo_url=safe_cover_logo_url,
        video_url=video_url,
        device_matrix=device_matrix,
        iteration_summary=totals,
        iteration_total=totals.total if totals else None,
        iterations=rendered_iterations,
        now=datetime.now(tz_cst).strftime("%Y-%m-%d %H:%M:%S (UTC+8)"),
    )
    return html
