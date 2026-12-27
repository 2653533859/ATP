"""协议执行共用的预检和前置步骤判定。任何预检失败都不得发送业务请求。"""

from dataclasses import dataclass, field

from app.models.case import RunStatus, StepResult
from app.services.execution_run_leases import check_case_action
from app.services.api_scenario import (
    ApiScenarioError,
    ApiScenarioPolicy,
    build_api_scenario_policy,
    resolve_schema_assertions,
    step_dependencies,
    validate_api_assertions,
)
from app.services.step_result_collector import StepResultBatchCollector
from app.services.template_variables import render_template_string
from app.services.url_resolver import resolve_http_target


def _check_assertion_policy(step: dict, kind: str, strict: bool) -> str:
    protocol = kind
    if kind in {"http", "mixed"}:
        raw = step.get("protocol", "http")
        if not isinstance(raw, str):
            raise ApiScenarioError("协议类型必须是字符串")
        protocol = raw.lower().strip()
        protocol = {"ws": "websocket", "rest": "http"}.get(protocol, protocol)
        if protocol not in {"http", "graphql", "grpc", "websocket"} or (kind == "http" and protocol != "http"):
            raise ApiScenarioError(f"未支持的多协议类型 '{protocol}'")
        if kind == "mixed":
            step["protocol"] = protocol
    assertions = step.get("assertions", [])
    if protocol == "websocket" and kind != "mixed" and assertions:
        raise ApiScenarioError("WebSocket 消息断言须配置在 receive 上")
    validate_api_assertions(assertions, protocol, mixed=kind == "mixed")
    checked = bool(assertions)
    if protocol == "websocket":
        messages = step.get("messages", [])
        if not isinstance(messages, list):
            raise ApiScenarioError("WebSocket messages 必须是数组")
        for message in messages:
            if not isinstance(message, dict):
                raise ApiScenarioError("WebSocket 消息必须是对象")
            checks = message.get("assertions", [])
            validate_api_assertions(checks, "receive")
            if checks and message.get("action") != "receive":
                raise ApiScenarioError("WebSocket 消息断言须配置在 receive 上")
            checked |= bool(checks)
            if message.get("action") == "disconnect":
                break
    if (strict or step.get("require_assertions")) and not checked:
        raise ApiScenarioError("步骤未配置任何断言，已按 require_assertions 策略在发送请求前拦截")
    return protocol


def _normalize_http_request(step: dict) -> None:
    """兼容历史 step.request。显式顶层地址是独立请求，不能继承旧正文或凭据。"""
    request = step.get("request")
    if "url" in step or not isinstance(request, dict):
        return
    for key in ("url", "method", "headers", "cookies", "params", "auth", "body_type", "body", "multipart", "timeout"):
        if key in request:
            step.setdefault(key, request[key])
    if "json" in request and "body_type" not in step and "body" not in step:
        step["body_type"] = "json"
        step["body"] = request["json"]


def _preview_variables(actions: object, context: dict) -> None:
    """仅在预检副本中展开静态赋值，不执行提取、断言或动态函数。"""
    if not isinstance(actions, list):
        return
    for action in actions:
        if not isinstance(action, dict):
            continue
        key = str(action.get("variable") or "").strip()
        kind = str(action.get("action") or "").strip()
        if kind == "set_variable":
            value = action.get("value", "")
            context[key] = (
                render_template_string(value, context, resolve_dynamic=False) if isinstance(value, str) else value
            )
        elif kind == "delete_variable":
            context.pop(key, None)


def _check_request_address(step: dict, protocol: str, kind: str, context: dict) -> None:
    if protocol not in {"http", "graphql"}:
        return
    subscription = kind == "graphql" and str(step.get("operation_type")).lower() == "subscription"
    raw = step.get("url")
    if protocol == "graphql":
        raw = step.get("endpoint", raw)
        if subscription:
            raw = step.get("subscription_url") or raw
    rendered = render_template_string(str(raw or ""), context, resolve_dynamic=False)
    try:
        resolve_http_target(rendered, context, subscription=subscription)
    except ValueError as exc:
        raise ApiScenarioError(str(exc)) from exc


@dataclass
class ProtocolPlan:
    steps: list[dict]
    policy: ApiScenarioPolicy
    completed: dict[int, RunStatus] = field(default_factory=dict)

    def finish(self, run, all_passed: bool) -> None:
        if not self.completed or all(status == RunStatus.skipped for status in self.completed.values()):
            run.status = RunStatus.skipped
            run.error_message = "全部步骤已跳过，没有执行有效步骤"
            run.result_summary = {
                **(getattr(run, "result_summary", None) or {}),
                "warning": "all_steps_skipped",
                "executed_steps": 0,
            }
        else:
            run.status = RunStatus.passed if all_passed else RunStatus.failed

    async def skip(self, idx, collector, run, publish) -> bool:
        await check_case_action()
        step = self.steps[idx]
        blocked = [d for d in step["depends_on"] if self.completed.get(d) != RunStatus.passed]
        if step.get("disabled"):
            reason = "步骤已禁用"
        elif self.policy.failure_strategy == "stop" and any(
            s in {RunStatus.failed, RunStatus.error} for s in self.completed.values()
        ):
            reason = "场景失败策略已停止后续步骤"
        elif blocked:
            reason = f"依赖步骤未通过: {', '.join(str(d + 1) for d in blocked)}"
        else:
            return False
        self.completed[idx] = RunStatus.skipped
        await _record_blocked(collector, run.id, idx, step, reason, publish)
        return True


async def _record_blocked(collector, run_id, idx, step, reason, publish, *, invalid=False):
    status = RunStatus.failed if invalid else RunStatus.skipped
    name = step.get("name") or f"Step {idx+1}"
    data: dict = (
        {"verification_status": "unchecked", "assertions": []}
        if invalid
        else {"orchestration": {"skipped": True, "reason": reason}}
    )
    fields = dict(step_index=idx, name=name, duration_ms=0, response_data=data, error_message=reason)
    await collector.add(StepResult(run_id=run_id, status=status, **fields))
    await publish(run_id, {"type": "step_result", "run_id": run_id, "step": {**fields, "status": status.value}})


async def prepare_protocol_plan(
    db, run, config: dict, kind: str, publish, *, project_id: int | None = None, context: dict | None = None
) -> ProtocolPlan | None:
    raw = config.get("steps")
    if kind == "http" and "steps" not in config and config.get("url"):
        raw = [{"name": "主请求", **config}]
    steps: list[dict] = []
    errors: dict[int, str] = {}
    try:
        policy = build_api_scenario_policy(config)
        if not isinstance(raw, list) or not raw:
            raise ApiScenarioError("协议用例未配置可执行步骤")
    except ApiScenarioError as exc:
        run.status = RunStatus.error
        run.error_message = str(exc)
    else:
        preview = dict(context or {})
        for idx, item in enumerate(raw):
            step = dict(item) if isinstance(item, dict) else {}
            steps.append(step)
            try:
                step["depends_on"] = step_dependencies(item, idx)
                if not step.get("disabled"):
                    protocol = _check_assertion_policy(step, kind, bool(config.get("require_assertions")))
                    if protocol == "http":
                        _normalize_http_request(step)
                    step_context = preview if policy.context_scope == "scenario" else dict(context or {})
                    if kind == "http":
                        _preview_variables(step.get("pre_actions"), step_context)
                    _check_request_address(step, protocol, kind, step_context)
                    if kind == "http":
                        _preview_variables(step.get("post_actions"), step_context)
                    assertions = step.get("assertions", [])
                    if any(a.get("schema_asset_id") is not None for a in assertions):
                        step["assertions"] = await resolve_schema_assertions(db, assertions, project_id)
            except ApiScenarioError as exc:
                errors[idx] = f"第 {idx+1} 步预检失败，{exc}"
        if not errors:
            return ProtocolPlan(steps, policy)
        run.status = RunStatus.failed
        run.error_message = next(iter(errors.values()))
        run.result_summary = {**(getattr(run, "result_summary", None) or {}), "unchecked_step_count": len(errors)}
        async with StepResultBatchCollector(db) as collector:
            for idx, step in enumerate(steps):
                await _record_blocked(
                    collector,
                    run.id,
                    idx,
                    step,
                    errors.get(idx, "场景预检失败，未发送请求"),
                    publish,
                    invalid=idx in errors,
                )
    run.duration_ms = 0
    await db.commit()
    await publish(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": 0,
            "error_message": run.error_message,
        },
    )
    return None
