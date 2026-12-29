"""从实际输出的节点统计 JUnit 结果，兼容缺少摘要的历史记录。"""

import re
import xml.etree.ElementTree as ET
from typing import Any

from app.services.sensitive_data_redactor import redact_sensitive_text

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f]")


def sanitize_xml_text(value: Any) -> str:
    """Strip XML 1.0 illegal control characters (e.g., ANSI escape codes in test errors)."""
    return _XML_CTRL_RE.sub("", str(value))


def write_outcome(tc: ET.Element, status: Any, reason: str | None) -> None:
    status_str = str(getattr(status, "value", status))
    if status_str == "passed":
        return
    tag = {"failed": "failure", "skipped": "skipped"}.get(status_str, "error")
    safe_reason = redact_sensitive_text(reason) if reason else None
    safe_message = sanitize_xml_text(safe_reason or status_str)
    node = ET.SubElement(tc, tag, {"message": safe_message})
    if safe_reason:
        node.text = sanitize_xml_text(safe_reason)


def count_cases(suite: ET.Element) -> None:
    suite.set("tests", str(len(suite.findall("testcase"))))
    for key, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
        suite.set(key, str(len(suite.findall(f"testcase/{tag}"))))


def run_time_attributes(run: Any) -> dict[str, str]:
    # 历史父执行可能未计时。省略可选的 time，保留真实的零耗时及已清理记录的兼容行为。
    duration = getattr(run, "duration_ms", 0)
    if duration is None:
        return {}
    return {"time": f"{duration / 1000:.3f}"}


def append_suite(root: ET.Element, name: str, run: Any, runs: dict) -> None:
    safe_suite_name = sanitize_xml_text(name)
    suite = ET.SubElement(root, "testsuite", {"name": safe_suite_name, "time": f"{(run.duration_ms or 0) / 1000:.3f}"})
    for item in run.case_run_ids or []:
        actual = runs.get(item.get("run_id"))
        tc = ET.SubElement(
            suite,
            "testcase",
            {
                "name": sanitize_xml_text(item.get("case_name") or f"Case-{item.get('case_id', '?')}"),
                "classname": safe_suite_name,
                **run_time_attributes(actual),
            },
        )
        status = item.get("status") or "error"
        write_outcome(
            tc,
            "skipped" if status == "cancelled" and item.get("suite_cancel_requested") else status,
            item.get("error") or item.get("error_message"),
        )
    fixtures = (getattr(run, "result_summary", None) or {}).get("fixtures") or {}
    if fixtures.get("status") == "failed":
        tc = ET.SubElement(suite, "testcase", {"name": "fixtures", "classname": safe_suite_name})
        write_outcome(tc, "error", fixtures.get("error") or getattr(run, "error_message", None))
    else:
        append_group_outcome(suite, run, safe_suite_name)
    count_cases(suite)


def append_group_outcome(root: ET.Element, run: Any, name: str, *, cancel_as_skip: bool = True) -> None:
    """保留未体现在明细中的组级失败，如计划在两批之间被取消。"""
    raw_status = getattr(run, "status", None)
    status = getattr(raw_status, "value", raw_status)
    if status not in {"failed", "error", "cancelled"}:
        return
    if status == "cancelled" and cancel_as_skip:
        # 主动停止在 JUnit 中用 skipped 表示，已有跳过明细时不再追加一条组级记录。
        if root.find(".//testcase/skipped") is not None:
            return
        status = "skipped"
    if root.find(".//testcase/error") is not None or (
        status == "failed" and root.find(".//testcase/failure") is not None
    ):
        return
    suite = root
    if root.tag == "testsuites":
        suite = ET.SubElement(root, "testsuite", {"name": name, "time": "0"})
    tc = ET.SubElement(suite, "testcase", {"name": name, "classname": name})
    write_outcome(tc, status, getattr(run, "error_message", None))
    if suite is not root:
        count_cases(suite)
