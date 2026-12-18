"""套件和计划的聚合报告。API 导出与 Worker 通知共用同一份数据和模板。"""

from datetime import datetime, timezone, timedelta
from jinja2 import Environment, select_autoescape
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.case import TestRun
from app.models.plan import PlanRun
from app.models.suite import SuiteRun
from app.services.sensitive_data_redactor import redact_sensitive_text

_TEMPLATE_ENV = Environment(autoescape=select_autoescape(["html", "xml"]))

_AGGREGATE_REPORT_TEMPLATE = _TEMPLATE_ENV.from_string("""\
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{{ title }}</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:32px;color:#333;background:#fff}
h1{font-size:24px;margin-bottom:12px}
h2{font-size:18px;margin:24px 0 12px}
h3{font-size:15px;margin:0}
.meta-table{border-collapse:collapse;width:100%;margin-bottom:20px}
.meta-table td,.meta-table th{border:1px solid #e8e8e8;padding:8px 12px;text-align:left;font-size:13px}
.meta-table th{background:#fafafa;width:140px;color:#595959}
.badge{display:inline-block;padding:2px 10px;border-radius:4px;font-size:12px;font-weight:600;color:#fff}
.badge-passed{background:#52c41a}.badge-failed{background:#ff4d4f}
.badge-error{background:#fa8c16}.badge-running{background:#1890ff}
.badge-pending{background:#d9d9d9;color:#666}.badge-skipped{background:#bfbfbf;color:#666}
.summary{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:20px}
.summary-card{border:1px solid #e8e8e8;border-radius:8px;padding:12px 16px;min-width:120px;background:#fafafa}
.summary-card .label{font-size:12px;color:#999;margin-bottom:4px}
.summary-card .value{font-size:22px;font-weight:600}
.section{border:1px solid #e8e8e8;border-radius:8px;margin-bottom:16px;overflow:hidden}
.section-header{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;background:#fafafa;border-bottom:1px solid #f0f0f0}
.section-body{padding:16px}
.data-table{border-collapse:collapse;width:100%}
.data-table td,.data-table th{border:1px solid #f0f0f0;padding:8px 10px;text-align:left;font-size:13px;vertical-align:top}
.data-table th{background:#fcfcfc;color:#595959}
.muted{color:#999}
.error-box{background:#fff2f0;border:1px solid #ffccc7;border-radius:4px;padding:8px 12px;color:#cf1322;font-size:13px;white-space:pre-wrap;word-break:break-all}
.footer{margin-top:32px;padding-top:16px;border-top:1px solid #f0f0f0;color:#999;font-size:12px;text-align:center}
@media print{
  body{padding:16px}
  .section{break-inside:avoid}
  .badge{print-color-adjust:exact;-webkit-print-color-adjust:exact}
}
</style>
</head>
<body>
<h1>{{ title }}</h1>
<table class="meta-table">
{% for row in meta_rows %}
<tr>
{% for cell in row %}
<th>{{ cell.label }}</th><td>{{ cell.value }}</td>
{% endfor %}
</tr>
{% endfor %}
</table>
<div class="summary">
  <div class="summary-card"><div class="label">总数</div><div class="value">{{ summary.total }}</div></div>
  <div class="summary-card"><div class="label">通过</div><div class="value">{{ summary.passed }}</div></div>
  <div class="summary-card"><div class="label">失败</div><div class="value">{{ summary.failed }}</div></div>
  <div class="summary-card"><div class="label">错误</div><div class="value">{{ summary.error }}</div></div>
  <div class="summary-card"><div class="label">跳过</div><div class="value">{{ summary.skipped }}</div></div>
</div>
{% for section in sections %}
<div class="section">
  <div class="section-header">
    <h3>{{ section.title }}</h3>
    <span><span class="badge badge-{{ section.status }}">{{ section.status }}</span>{% if section.duration %} {{ section.duration }}{% endif %}</span>
  </div>
  <div class="section-body">
    {% if section.description %}<p style="margin-bottom:12px">{{ section.description }}</p>{% endif %}
    {% if section.error_message %}<div class="error-box" style="margin-bottom:12px">{{ section.error_message }}</div>{% endif %}
    {% if section.rows %}
    <table class="data-table">
      <thead>
        <tr>
          {% for header in section.headers %}<th>{{ header }}</th>{% endfor %}
        </tr>
      </thead>
      <tbody>
        {% for row in section.rows %}
        <tr>
          <td>{{ row.name }}</td>
          <td>{{ row.status }}</td>
          <td>{{ row.duration }}</td>
          <td>{{ row.environment }}</td>
          <td>{% if row.error_message %}<span class="error-box" style="display:block">{{ row.error_message }}</span>{% else %}<span class="muted">-</span>{% endif %}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
    {% else %}
    <p class="muted">暂无明细数据</p>
    {% endif %}
  </div>
</div>
{% endfor %}
<div class="footer">ATP 自动化测试平台 &mdash; 报告生成于 {{ now }}</div>
</body>
</html>
""")


async def load_by_ids(db: AsyncSession, model, raw_ids) -> dict:
    """按主键批量加载并返回 {id: obj}，替代循环内逐条 db.get（N+1）；没有有效 id 时不发查询。"""
    ids = list(dict.fromkeys(raw_id for raw_id in raw_ids if raw_id))
    if not ids:
        return {}
    result = await db.execute(select(model).where(model.id.in_(ids)))
    return {obj.id: obj for obj in result.scalars().all()}


def normalize_status(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value or "pending")


def format_duration(duration_ms: object) -> str:
    if not isinstance(duration_ms, (int, float, str)):
        return "-"
    try:
        return f"{int(duration_ms) / 1000:.1f}s"
    except (TypeError, ValueError, OverflowError):
        return "-"


def merge_summary(summary: dict | None, total: int) -> dict[str, int]:
    data = dict(summary or {})
    return {
        "total": int(data.get("total", total) or total),
        "passed": int(data.get("passed", 0) or 0),
        "failed": int(data.get("failed", 0) or 0),
        "error": int(data.get("error", 0) or 0),
        "skipped": int(data.get("skipped", 0) or 0),
    }


async def build_suite_run_report_html(db: AsyncSession, suite_run: SuiteRun) -> str:
    case_rows = []
    case_run_items = suite_run.case_run_ids or []
    runs_by_id = await load_by_ids(db, TestRun, (item.get("run_id") for item in case_run_items))
    for item in case_run_items:
        case_run_id = item.get("run_id")
        actual_run = runs_by_id.get(case_run_id) if case_run_id else None
        case_rows.append(
            {
                "name": item.get("case_name", f"Case-{item.get('case_id', '?')}"),
                "status": item.get("status", normalize_status(getattr(actual_run, "status", None))),
                "duration": format_duration(item.get("duration_ms") or getattr(actual_run, "duration_ms", None)),
                "environment": getattr(actual_run, "environment", None) or "-",
                "error_message": redact_sensitive_text(
                    item.get("error") or getattr(actual_run, "error_message", None) or ""
                )
                or "",
            }
        )

    summary = merge_summary(suite_run.result_summary, len(case_rows))
    tz_cst = timezone(timedelta(hours=8))
    return _AGGREGATE_REPORT_TEMPLATE.render(
        title=f"套件执行报告 #{suite_run.id}",
        meta_rows=[
            [{"label": "套件执行 ID", "value": suite_run.id}, {"label": "套件 ID", "value": suite_run.suite_id}],
            [
                {"label": "状态", "value": normalize_status(suite_run.status)},
                {"label": "耗时", "value": format_duration(suite_run.duration_ms)},
            ],
            [
                {
                    "label": "触发时间",
                    "value": suite_run.created_at.strftime("%Y-%m-%d %H:%M:%S") if suite_run.created_at else "-",
                },
                {"label": "备注", "value": "按用例执行结果聚合"},
            ],
        ],
        summary=summary,
        sections=[
            {
                "title": "用例执行明细",
                "status": normalize_status(suite_run.status),
                "duration": format_duration(suite_run.duration_ms),
                "description": "当前套件下所有用例执行结果。",
                "error_message": redact_sensitive_text(suite_run.error_message),
                "headers": ["用例", "状态", "耗时", "环境", "错误信息"],
                "rows": case_rows,
            }
        ],
        now=datetime.now(tz_cst).strftime("%Y-%m-%d %H:%M:%S (UTC+8)"),
    )


async def build_plan_run_report_html(db: AsyncSession, plan_run: PlanRun) -> str:
    sections = []
    total_cases = 0
    passed = 0
    failed = 0
    error = 0
    skipped = 0

    suite_run_items = plan_run.suite_run_ids or []
    suite_runs_by_id = await load_by_ids(db, SuiteRun, (item.get("suite_run_id") for item in suite_run_items))
    runs_by_id = await load_by_ids(
        db,
        TestRun,
        (
            case_item.get("run_id")
            for loaded_suite_run in suite_runs_by_id.values()
            for case_item in (getattr(loaded_suite_run, "case_run_ids", []) or [])
        ),
    )

    for item in suite_run_items:
        suite_run_id = item.get("suite_run_id")
        suite_run = suite_runs_by_id.get(suite_run_id) if suite_run_id else None
        case_rows = []
        suite_summary = merge_summary(
            getattr(suite_run, "result_summary", None), len(getattr(suite_run, "case_run_ids", []) or [])
        )
        total_cases += suite_summary["total"]
        passed += suite_summary["passed"]
        failed += suite_summary["failed"]
        error += suite_summary["error"]
        skipped += suite_summary["skipped"]

        for case_item in getattr(suite_run, "case_run_ids", []) or []:
            case_run_id = case_item.get("run_id")
            actual_run = runs_by_id.get(case_run_id) if case_run_id else None
            case_rows.append(
                {
                    "name": case_item.get("case_name", f"Case-{case_item.get('case_id', '?')}"),
                    "status": case_item.get("status", normalize_status(getattr(actual_run, "status", None))),
                    "duration": format_duration(
                        case_item.get("duration_ms") or getattr(actual_run, "duration_ms", None)
                    ),
                    "environment": getattr(actual_run, "environment", None) or "-",
                    "error_message": redact_sensitive_text(
                        case_item.get("error") or getattr(actual_run, "error_message", None) or ""
                    )
                    or "",
                }
            )

        sections.append(
            {
                "title": item.get("suite_name", f"Suite-{item.get('suite_id', '?')}"),
                "status": normalize_status(getattr(suite_run, "status", item.get("status", "pending"))),
                "duration": format_duration(getattr(suite_run, "duration_ms", None)),
                "description": f"套件执行 ID：{suite_run_id or '-'}",
                "error_message": redact_sensitive_text(item.get("error") or getattr(suite_run, "error_message", None)),
                "headers": ["用例", "状态", "耗时", "环境", "错误信息"],
                "rows": case_rows,
            }
        )

    summary = {"total": total_cases, "passed": passed, "failed": failed, "error": error, "skipped": skipped}
    tz_cst = timezone(timedelta(hours=8))
    return _AGGREGATE_REPORT_TEMPLATE.render(
        title=f"计划执行报告 #{plan_run.id}",
        meta_rows=[
            [{"label": "计划执行 ID", "value": plan_run.id}, {"label": "计划 ID", "value": plan_run.plan_id}],
            [
                {"label": "状态", "value": normalize_status(plan_run.status)},
                {"label": "耗时", "value": format_duration(plan_run.duration_ms)},
            ],
            [
                {
                    "label": "触发时间",
                    "value": plan_run.created_at.strftime("%Y-%m-%d %H:%M:%S") if plan_run.created_at else "-",
                },
                {"label": "备注", "value": "按套件与用例结果聚合"},
            ],
        ],
        summary=summary,
        sections=sections,
        now=datetime.now(tz_cst).strftime("%Y-%m-%d %H:%M:%S (UTC+8)"),
    )
