"""WebSocket 接口测试执行器"""

import asyncio
import json
import time
import websockets
from jsonpath_ng import parse as jp_parse
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import TestRun, TestCase, StepResult, RunStatus
from app.services.dataset_execution import redact_execution_evidence
from app.services.execution_contract import assertion_result, extraction_result, response_contract
from app.services.execution_run_leases import check_case_action
from app.services.step_result_collector import StepResultBatchCollector
from app.worker.executors._assertion_helpers import (
    build_basic_auth_header,
    collect_auth_redact_fields,
    compare_assertion_operator,
)
from app.worker.executors._protocol_plan import prepare_protocol_plan
from app.worker.executors.events import safe_publish_run_event as _safe_publish_run_event


def check_received_message(msg, body, index, context, assertions, extractions) -> str | None:
    """按帧提取和断言。首个失败必须阻断同一连接上后续的发送。"""
    for extraction in msg.get("extractions", []):
        value = _jsonpath_extract(body, extraction["expression"])
        if value is not None:
            context[extraction["variable"]] = value
        extractions.append(
            extraction_result(
                extraction, value=value, success=value is not None, error=None if value is not None else "未提取到值"
            )
        )
    for assertion in msg.get("assertions", []):
        passed, message = _assert_ws(assertion, body)
        assertions.append(assertion_result(assertion, passed=passed, message=message))
        if not passed:
            return f"消息 #{index}: {message}"
    return None


async def run_websocket_case(db: AsyncSession, run: TestRun, case: TestCase, extra_vars: dict):
    cfg = case.config
    evidence_redact_fields = cfg.get("dataset_redact_fields") or []
    plan = await prepare_protocol_plan(db, run, cfg, "websocket", _safe_publish_run_event)
    if plan is None:
        return
    steps = plan.steps

    shared_context: dict = {**extra_vars}
    all_passed = True
    total_start = time.monotonic()

    step_collector = StepResultBatchCollector(db)
    for idx, step in enumerate(steps):
        if await plan.skip(idx, step_collector, run, _safe_publish_run_event):
            continue
        context = shared_context if plan.policy.context_scope == "scenario" else dict(extra_vars)
        step_start = time.monotonic()
        step_result = StepResult(
            run_id=run.id,
            step_index=idx,
            name=step.get("name", f"Step {idx + 1}"),
            status=RunStatus.running,
            duration_ms=0,
        )
        request_data: dict = {}
        response_data: dict = {}
        assertion_records: list[dict] = []
        extraction_records: list[dict] = []
        error_msg = None
        step_status = RunStatus.passed
        step_redact_fields = list(evidence_redact_fields)

        try:
            url = _render(step.get("url", ""), context)
            connect_timeout = step.get("timeout", 30)
            messages_cfg = step.get("messages", [])

            # 构建连接 headers
            headers = {}
            for k, v in step.get("headers", {}).items():
                headers[k] = _render(v, context)

            # 认证注入
            auth_cfg = step.get("auth", {})
            auth_type = auth_cfg.get("type")
            step_redact_fields.extend(collect_auth_redact_fields(auth_cfg, lambda value: _render(str(value), context)))
            if auth_type == "bearer":
                headers["Authorization"] = f"Bearer {_render(auth_cfg.get('token', ''), context)}"
            elif auth_type == "basic":
                headers["Authorization"] = build_basic_auth_header(auth_cfg, lambda value: _render(str(value), context))
            elif auth_type == "apikey":
                header_name = _render(auth_cfg.get("header", "X-API-Key"), context).strip()
                header_value = _render(auth_cfg.get("value", ""), context)
                if header_name:
                    headers[header_name] = header_value

            reconnect_attempts = max(0, min(int(step.get("reconnect_attempts", 0)), 5))
            reconnect_delay_ms = max(0, min(int(step.get("reconnect_delay_ms", 500)), 30_000))
            request_data = {
                "url": url,
                "headers": headers,
                "messages": [],
                "reconnect": {"attempts": reconnect_attempts, "delay_ms": reconnect_delay_ms},
            }
            message_log: list[dict] = []

            # 建立 WebSocket 连接
            connection = _ReconnectableConnect(
                url,
                headers=headers,
                timeout=float(connect_timeout),
                reconnect_attempts=reconnect_attempts,
                reconnect_delay_ms=reconnect_delay_ms,
            )
            async with connection as ws:
                # 遍历消息序列
                for msg_idx, msg_cfg in enumerate(messages_cfg):
                    action = msg_cfg.get("action", "send")

                    if action == "send":
                        data = _render(msg_cfg.get("data", ""), context)
                        data_type = msg_cfg.get("data_type", "text")

                        if data_type == "json":
                            # 尝试解析为 JSON 以验证格式，但仍以文本发送
                            try:
                                parsed = json.loads(data)
                                data = json.dumps(parsed, ensure_ascii=False)
                            except json.JSONDecodeError:
                                pass

                        await check_case_action()
                        await ws.send(data)
                        message_log.append(
                            {
                                "index": msg_idx,
                                "action": "send",
                                "data": data,
                                "data_type": data_type,
                            }
                        )

                    elif action == "receive":
                        recv_timeout = msg_cfg.get("timeout", 10)
                        try:
                            received = await asyncio.wait_for(ws.recv(), timeout=recv_timeout)
                        except asyncio.TimeoutError:
                            message_log.append(
                                {
                                    "index": msg_idx,
                                    "action": "receive",
                                    "error": f"接收超时（{recv_timeout}s）",
                                }
                            )
                            step_status = RunStatus.failed
                            all_passed = False
                            error_msg = f"消息 #{msg_idx} 接收超时（{recv_timeout}s）"
                            break

                        # 尝试解析为 JSON
                        recv_body: any = received
                        if isinstance(received, str):
                            try:
                                recv_body = json.loads(received)
                            except (json.JSONDecodeError, TypeError):
                                recv_body = received

                        message_log.append(
                            {
                                "index": msg_idx,
                                "action": "receive",
                                "data": recv_body,
                            }
                        )

                        error_msg = check_received_message(
                            msg_cfg, recv_body, msg_idx, context, assertion_records, extraction_records
                        )
                        if error_msg:
                            step_status = RunStatus.failed
                            all_passed = False
                            break

                    elif action == "disconnect":
                        message_log.append({"index": msg_idx, "action": "disconnect"})
                        break

            duration = int((time.monotonic() - step_start) * 1000)
            response_data = response_contract(
                "websocket",
                duration_ms=duration,
                body=None,
                metadata={"messages": message_log},
            )
            response_data["messages"] = message_log
            response_data["assertions"] = assertion_records
            response_data["extractions"] = extraction_records
            response_data["connection_attempts"] = connection.connection_attempts
            request_data["messages"] = [m for m in message_log if m.get("action") == "send"]

        except Exception as e:
            step_status = RunStatus.error
            all_passed = False
            error_msg = str(e)

        plan.completed[idx] = step_status
        step_result.status = step_status
        step_result.duration_ms = int((time.monotonic() - step_start) * 1000)
        persisted_request_data = redact_execution_evidence(request_data, step_redact_fields)
        persisted_response_data = redact_execution_evidence(response_data, step_redact_fields)
        step_result.request_data = persisted_request_data
        step_result.response_data = persisted_response_data
        step_result.error_message = error_msg
        await step_collector.add(step_result)

        await _safe_publish_run_event(
            run.id,
            {
                "type": "step_result",
                "run_id": run.id,
                "step": {
                    "step_index": idx,
                    "name": step_result.name,
                    "status": step_status.value,
                    "duration_ms": step_result.duration_ms,
                    "request_data": persisted_request_data,
                    "response_data": persisted_response_data,
                    "error_message": error_msg,
                },
            },
        )

    await step_collector.flush()
    total_ms = int((time.monotonic() - total_start) * 1000)
    plan.finish(run, all_passed)
    run.duration_ms = total_ms
    await db.commit()

    await _safe_publish_run_event(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": total_ms,
        },
    )


class _ReconnectableConnect:
    """仅对建连阶段执行有界重试，避免消息已发送后隐式重放。"""

    def __init__(self, url: str, *, headers: dict, timeout: float, reconnect_attempts: int, reconnect_delay_ms: int):
        self.url = url
        self.headers = headers
        self.timeout = timeout
        self.reconnect_attempts = reconnect_attempts
        self.reconnect_delay = reconnect_delay_ms / 1000
        self.connection_attempts = 0
        self._manager = None

    async def __aenter__(self):
        for attempt in range(self.reconnect_attempts + 1):
            self.connection_attempts = attempt + 1
            try:
                self._manager = websockets.connect(
                    self.url,
                    additional_headers=self.headers or None,
                    open_timeout=self.timeout,
                    close_timeout=5,
                )
                return await self._manager.__aenter__()
            except Exception:
                self._manager = None
                if attempt >= self.reconnect_attempts:
                    raise
                if self.reconnect_delay:
                    await asyncio.sleep(self.reconnect_delay)
        raise RuntimeError("WebSocket 连接失败")

    async def __aexit__(self, exc_type, exc, traceback):
        if self._manager is not None:
            return await self._manager.__aexit__(exc_type, exc, traceback)
        return False


def _render(template: str, context: dict) -> str:
    """简单的 {{variable}} 占位符替换"""
    for k, v in context.items():
        template = template.replace(f"{{{{{k}}}}}", str(v))
    return template


def _jsonpath_extract(data, expression: str):
    try:
        matches = jp_parse(expression).find(data)
        return matches[0].value if matches else None
    except Exception:
        return None


def _assert_ws(assertion: dict, body) -> tuple[bool, str]:
    """WebSocket 消息断言"""
    target = assertion.get("target")
    operator = assertion.get("operator")
    expected = assertion.get("expected")
    expression = assertion.get("expression", "")

    actual = None
    if target == "body":
        actual = _jsonpath_extract(body, expression) if expression else body
    elif target == "raw":
        actual = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)

    return compare_assertion_operator(operator, actual, expected, target=str(target or ""))
