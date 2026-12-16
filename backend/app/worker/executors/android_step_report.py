"""Android 低代码步骤结果与报告。数据库、执行回调和实时事件共享同一份脱敏数据。"""

from dataclasses import dataclass
from typing import Any

from app.models.case import RunStatus, StepResult
from app.services.dataset_execution import redact_execution_evidence
from app.services.step_outcome import evaluate_step_failure_outcome, normalize_error_strategy


@dataclass
class AndroidStepOutcome:
    status: RunStatus
    response: dict[str, Any] | None = None
    error: str | None = None
    abort: bool = False
    affects_pass: bool = False
    retried: bool = False

    def as_step_result(
        self,
        *,
        run_id: int,
        index: int,
        name: str,
        action: str,
        params: dict,
        redact_fields: list[str],
        duration_ms: int,
        screenshot_url: str | None,
    ) -> StepResult:
        return StepResult(
            run_id=run_id,
            step_index=index,
            name=name,
            status=self.status,
            duration_ms=duration_ms,
            request_data=redact_execution_evidence({"action": action, "params": params}, redact_fields),
            response_data=redact_execution_evidence(self.response, redact_fields),
            error_message=self.error,
            screenshot_url=screenshot_url,
        )


def step_outcome(
    step: dict,
    result: dict,
    retry: dict,
    context_vars: dict[str, str],
    *,
    exc: Exception | None = None,
) -> AndroidStepOutcome:
    data = result.get("data")
    response = dict(data) if isinstance(data, dict) else ({"value": data} if data is not None else {})
    if retry.get("retried") or retry.get("retry_count"):
        response["retry"] = retry
    if result.get("success"):
        if isinstance(data, dict) and data.get("save_as") and data.get("extracted_text") is not None:
            context_vars[str(data["save_as"]).strip()] = str(data["extracted_text"])
        return AndroidStepOutcome(RunStatus.passed, response or None, retried=bool(retry.get("retried")))

    message = str(exc)[:2000] if exc is not None else str(result.get("error") or "步骤执行失败")
    status, abort, affects_pass, meta = evaluate_step_failure_outcome(
        strategy=normalize_error_strategy(step),
        error_message=message,
        action=step.get("action", ""),
        platform="android",
        exc=exc,
    )
    response["outcome"] = meta
    return AndroidStepOutcome(
        status,
        response,
        meta.get("skip_reason", message),
        abort,
        affects_pass,
        retried=bool(retry.get("retried")),
    )


def step_payload(step: StepResult) -> dict[str, Any]:
    return {
        "step_index": step.step_index,
        "name": step.name,
        "status": step.status.value,
        "duration_ms": step.duration_ms,
        "request_data": step.request_data,
        "response_data": step.response_data,
        "error_message": step.error_message,
        "screenshot_url": step.screenshot_url,
    }
