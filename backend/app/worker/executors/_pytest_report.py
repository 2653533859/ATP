"""Normalize pytest-json-report across Android and Web script runs."""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.models.case import RunStatus


@dataclass(frozen=True)
class ScriptStep:
    name: str
    status: RunStatus
    duration_ms: int
    error: str | None
    complete: bool = True


@dataclass(frozen=True)
class ScriptReport:
    steps: list[ScriptStep]
    status: RunStatus
    error: str | None = None


def _step(raw: dict[str, Any], index: int) -> ScriptStep:
    name = str(raw.get("nodeid") or f"test_{index}")
    phases = {key: raw[key] for key in ("setup", "call", "teardown") if key in raw}
    durations = [float(p["duration"]) for p in phases.values() if "duration" in p]
    duration = sum(durations) if durations else float(raw.get("duration", 0))
    if not math.isfinite(duration) or duration < 0:
        raise ValueError("无效的步骤耗时")
    status = {"passed": RunStatus.passed, "failed": RunStatus.failed, "skipped": RunStatus.skipped}.get(
        raw.get("outcome", ""), RunStatus.error
    )
    reason = None
    for key, phase in phases.items():
        if phase.get("outcome") in {"failed", "error"}:
            status = RunStatus.failed if key == "call" else RunStatus.error
            reason = phase.get("longrepr") or phase.get("crash")
            break
    # 旧版报告只有顶层 duration。带阶段的报告可能在 pytest.exit 后只写入 setup。
    partial = (
        status == RunStatus.passed
        and bool(phases)
        and any(
            key not in phases or phases[key].get("outcome", "passed") != "passed"
            for key in ("setup", "call", "teardown")
        )
    )
    if partial:
        status = RunStatus.error
        reason = "pytest 步骤阶段不完整"
    if status != RunStatus.passed:
        reason = reason or next((p["longrepr"] for p in phases.values() if p.get("longrepr")), raw.get("longrepr"))
    return ScriptStep(name, status, int(duration * 1000), str(reason)[:4000] if reason else None, not partial)


def read_script_report(path: Path, returncode: int, diagnostics: str, elapsed_ms: int) -> ScriptReport:
    def invalid(reason: str) -> ScriptReport:
        error = f"pytest {reason}（退出码 {returncode}）"
        if diagnostics:
            error += " " + diagnostics[:1800]
        return ScriptReport([ScriptStep("脚本执行", RunStatus.error, elapsed_ms, error)], RunStatus.error, error[:500])

    if not path.is_file():
        return invalid("没有生成报告")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        tests = report.get("tests")
        if not isinstance(tests, list) or not tests:
            return invalid("没有找到测试函数（确保函数名以 test_ 开头）")
        steps = [_step(item, i) for i, item in enumerate(tests)]
        summary = report.get("summary") or {}
        selected = int(summary.get("collected", len(tests))) - int(summary.get("deselected", 0))
        complete = selected == len(tests) == int(summary.get("total", len(tests)))
        consistent = int(report.get("exitcode", returncode)) == returncode
    except (AttributeError, OSError, ValueError, TypeError, OverflowError):
        return invalid("报告格式无效")
    failures = [step for step in steps if step.status in {RunStatus.failed, RunStatus.error}]
    if returncode not in (0, 1) or (returncode == 1 and not failures) or not consistent:
        return ScriptReport(steps, RunStatus.error, f"pytest 执行异常结束（退出码 {returncode}）")
    if not complete or any(not s.complete for s in steps):
        return ScriptReport(steps, RunStatus.error, f"pytest 报告不完整（预计 {selected} 条，收到 {len(steps)} 条）")
    if failures:
        return ScriptReport(steps, RunStatus.failed, (failures[0].error or "pytest 用例执行失败")[:500])
    if all(step.status == RunStatus.skipped for step in steps):
        return ScriptReport(steps, RunStatus.skipped, "全部 pytest 步骤已跳过")
    return ScriptReport(steps, RunStatus.passed)
