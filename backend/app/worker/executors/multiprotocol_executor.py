import asyncio
import json
import logging
import time
from typing import Any

import httpx

from app.core.otel import get_tracer
from app.models.case import RunStatus, StepResult
from app.services.dataset_execution import redact_execution_evidence
from app.services.execution_contract import assertion_result, extraction_result, response_contract
from app.services.url_resolver import resolve_http_target
from app.services.execution_run_leases import check_case_action
from app.services.step_result_collector import StepResultBatchCollector
from app.services.template_variables import render_template_string
from app.worker.executors._assertion_helpers import (
    build_basic_auth_header,
    collect_auth_redact_fields,
    compare_assertion_operator,
)
from app.core.tracing import inject_w3c_trace_headers
from app.worker.executors._protocol_plan import prepare_protocol_plan
from app.worker.executors import api_executor, graphql_executor, websocket_executor
from app.worker.executors.events import safe_publish_run_event as _safe_publish_run_event

logger = logging.getLogger(__name__)
_tracer = get_tracer("atp.executor.multiprotocol")


def render_template(text: Any, context: dict[str, Any]) -> Any:
    if not isinstance(text, str):
        return text
    return render_template_string(text, context)


def render_dict(data: Any, context: dict[str, Any]) -> Any:
    if isinstance(data, dict):
        return {k: render_dict(v, context) for k, v in data.items()}
    if isinstance(data, list):
        return [render_dict(v, context) for v in data]
    return render_template(data, context)


def extract_json_value(data: Any, expression: str) -> Any:
    """提取字段值，支持简单 dot 路径与基础 JsonPath。"""
    if not expression or not isinstance(data, (dict, list)):
        return None
    try:
        from jsonpath_ng import parse as jp_parse

        expr = jp_parse(expression)
        matches = expr.find(data)
        if matches:
            return matches[0].value
    except Exception:
        pass
    # 简易 dot path 降级
    curr = data
    for part in expression.strip("$.").split("."):
        if not part:
            continue
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        elif isinstance(curr, list) and part.isdigit() and int(part) < len(curr):
            curr = curr[int(part)]
        else:
            return None
    return curr


def evaluate_assertion(assertion: dict[str, Any], actual_val: Any) -> tuple[bool, str | None]:
    raw_op = str(assertion.get("operator", "eq") or "eq").strip().lower()
    effective_op = raw_op if raw_op in {"eq", "ne", "neq", "contains", "gt", "lt", "exists", "not_exists"} else "eq"
    passed, msg = compare_assertion_operator(
        effective_op,
        actual_val,
        assertion.get("expected"),
        target=str(assertion.get("target") or ""),
    )
    return passed, (None if passed else msg)


async def _apply_http_auth(step: dict[str, Any], headers: dict[str, str], context: dict[str, Any]) -> dict[str, Any]:
    """按标准接口执行器的语义注入认证，避免多协议步骤静默丢弃认证配置。"""
    auth_cfg = step.get("auth") or {}
    auth_type = auth_cfg.get("type")
    extra_kwargs: dict[str, Any] = {}
    if auth_type == "bearer":
        headers["Authorization"] = f"Bearer {render_template(auth_cfg.get('token', ''), context)}"
    elif auth_type == "basic":
        headers["Authorization"] = build_basic_auth_header(auth_cfg, lambda value: render_template(value, context))
    elif auth_type == "apikey":
        header_name = render_template(auth_cfg.get("header", "X-API-Key"), context).strip()
        header_value = render_template(auth_cfg.get("value", ""), context)
        if header_name:
            headers[header_name] = header_value
    elif auth_type == "digest":
        from app.services.api_auth import build_digest_auth

        extra_kwargs["auth"] = build_digest_auth(auth_cfg, lambda value: render_template(value, context))
    elif auth_type == "oauth2_client_credentials":
        from app.services.api_auth import resolve_oauth2_client_credentials_token

        # 每条步骤独立取 token，避免跨运行共享凭据缓存。
        headers["Authorization"] = await resolve_oauth2_client_credentials_token(
            auth_cfg,
            lambda value: render_template(value, context),
            float(step.get("timeout", 15.0)),
            {},
        )
    return extra_kwargs


def _build_http_request_kwargs(
    step: dict[str, Any], context: dict[str, Any], headers: dict[str, str], params: dict[str, str]
) -> tuple[dict[str, Any], Any]:
    """构造请求体参数，与标准接口执行器的 body_type 形状保持一致。

    兼容多协议步骤既有简写 ``{"json": ...}``；遇到本执行器尚未支持的形状时显式
    报错，而不是静默丢弃请求体。
    """
    if "body_type" in step:
        body_type = step.get("body_type") or "none"
        body = step.get("body")
    elif "json" in step:
        body_type = "json"
        body = step.get("json")
    else:
        body_type = "none"
        body = None

    request_kwargs: dict[str, Any] = {"headers": headers, "params": params}
    record_body: Any = None
    if body_type == "json":
        record_body = render_dict(body, context)
        request_kwargs["json"] = record_body
    elif body_type == "form":
        record_body = render_dict(body, context)
        request_kwargs["data"] = record_body
    elif body_type in {"raw", "xml"}:
        record_body = render_template(body if isinstance(body, str) else "", context)
        request_kwargs["content"] = record_body
        if body_type == "xml" and not any(key.lower() == "content-type" for key in headers):
            headers["Content-Type"] = "application/xml"
    elif body_type == "multipart":
        raise ValueError("多协议 HTTP 步骤暂不支持 multipart 请求体，请改用标准接口执行器")
    elif body_type != "none":
        raise ValueError(f"不支持的请求体类型: {body_type}")
    return request_kwargs, record_body


async def _execute_http_step(step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    url = resolve_http_target(render_template(step.get("url", ""), context), context)
    method = render_template(step.get("method", "GET"), context).upper()
    headers = render_dict(step.get("headers", {}), context)
    params = render_dict(step.get("params", {}), context)
    cookies = {key: render_template(value, context) for key, value in (step.get("cookies") or {}).items()}
    timeout = float(step.get("timeout", 15.0))

    extra_kwargs = await _apply_http_auth(step, headers, context)
    headers = inject_w3c_trace_headers(headers, trace_id=context.get("trace_id"))
    request_kwargs, record_body = _build_http_request_kwargs(step, context, headers, params)
    url = api_executor.merge_url_query_params(url, request_kwargs)
    request_kwargs.update(extra_kwargs)
    if cookies:
        request_kwargs["cookies"] = cookies

    start = time.monotonic()
    async with httpx.AsyncClient(timeout=timeout) as client:
        await check_case_action()
        resp = await client.request(method=method, url=url, **request_kwargs)

    duration = int((time.monotonic() - start) * 1000)
    try:
        body = resp.json()
    except Exception:
        body = resp.text

    return {
        "status_code": resp.status_code,
        "body": body,
        "headers": dict(resp.headers),
        "duration_ms": duration,
        "raw_request": {
            "url": url,
            "method": method,
            "headers": headers,
            "params": params,
            "cookies": cookies,
            "body": record_body,
        },
    }


async def _execute_websocket_step(step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    url = render_template(step.get("url", ""), context)
    messages_cfg = step.get("messages", [])
    frame_assertions: list[dict] = []
    frame_extractions: list[dict] = []
    frame_error = None
    headers = render_dict(step.get("headers") or {}, context)
    if not isinstance(headers, dict):
        headers = {}
    await _apply_http_auth(step, headers, context)
    timeout = float(step.get("timeout", 15.0))

    start = time.monotonic()
    received_messages: list[Any] = []
    import websockets

    connect_kwargs: dict[str, Any] = {"open_timeout": timeout}
    if headers:
        connect_kwargs["additional_headers"] = headers

    async with websockets.connect(url, **connect_kwargs) as ws:
        for index, message in enumerate(messages_cfg):
            msg = render_dict(message, context)
            action = msg.get("action", "send")
            if action == "send":
                payload = msg["data"] if "data" in msg else msg.get("payload", "")
                data_str = (
                    json.dumps(payload, ensure_ascii=False)
                    if isinstance(payload, (dict, list))
                    else ("" if payload is None else str(payload))
                )
                await check_case_action()
                await ws.send(data_str)
            elif action == "receive":
                recv_timeout = float(msg.get("timeout", 5.0))
                raw_recv = await asyncio.wait_for(ws.recv(), timeout=recv_timeout)
                try:
                    parsed = json.loads(raw_recv)
                except Exception:
                    parsed = raw_recv
                received_messages.append(parsed)
                frame_error = websocket_executor.check_received_message(
                    msg, parsed, index, context, frame_assertions, frame_extractions
                )
                if frame_error:
                    break
            elif action == "disconnect":
                await ws.close()
                break

    duration = int((time.monotonic() - start) * 1000)
    last_body = received_messages[-1] if received_messages else {}
    return {
        "status_code": 101,
        "body": last_body,
        "messages": received_messages,
        "assertions": frame_assertions,
        "extractions": frame_extractions,
        "error": frame_error,
        "duration_ms": duration,
        "raw_request": {"url": url, "headers": headers, "messages_sent": messages_cfg},
    }


async def _execute_grpc_step(step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    target = render_template(step.get("target", ""), context)
    service = render_template(step.get("service", ""), context)
    method = render_template(step.get("method", ""), context)
    req_body = render_dict(step.get("body", {}), context)
    timeout = float(step.get("timeout", 15.0))

    start = time.monotonic()
    import grpc

    # 通过 grpc channel 进行调用
    channel = grpc.aio.insecure_channel(target)
    try:
        rpc_call = channel.unary_unary(
            f"/{service}/{method}",
            request_serializer=lambda x: json.dumps(x).encode("utf-8")
            if isinstance(x, dict)
            else str(x).encode("utf-8"),
            response_deserializer=lambda x: json.loads(x.decode("utf-8")) if x else {},
        )
        await check_case_action()
        resp_data = await asyncio.wait_for(rpc_call(req_body), timeout=timeout)
        duration = int((time.monotonic() - start) * 1000)
        return {
            "status_code": 0,
            "grpc_status": "OK",
            "body": resp_data,
            "duration_ms": duration,
            "raw_request": {"target": target, "service": service, "method": method, "body": req_body},
        }
    except grpc.aio.AioRpcError as exc:
        return {
            "status_code": exc.code().value[0],
            "grpc_status": exc.code().name,
            "grpc_details": exc.details() or "",
            "body": None,
            "duration_ms": int((time.monotonic() - start) * 1000),
            "raw_request": {"target": target, "service": service, "method": method, "body": req_body},
        }
    finally:
        await channel.close()


async def _execute_graphql_step(step: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    endpoint = resolve_http_target(render_template(step.get("endpoint", step.get("url", "")), context), context)
    query = render_template(step.get("query", ""), context)
    variables = render_dict(step.get("variables", {}), context)
    headers = render_dict(step.get("headers", {}), context)
    auth_kwargs = await _apply_http_auth(step, headers, context)
    payload = {"query": query, "variables": variables}
    if step.get("operation_name"):
        payload["operationName"] = render_template(step["operation_name"], context)
    headers = inject_w3c_trace_headers(headers, trace_id=context.get("trace_id"))
    timeout = float(step.get("timeout", 15.0))

    start = time.monotonic()
    async with httpx.AsyncClient(timeout=timeout) as client:
        await check_case_action()
        resp = await client.post(
            endpoint,
            json=payload,
            headers=headers,
            **auth_kwargs,
        )

    duration = int((time.monotonic() - start) * 1000)
    try:
        body = resp.json()
    except Exception:
        body = resp.text

    return {
        "status_code": resp.status_code,
        "body": body,
        "headers": dict(resp.headers),
        "duration_ms": duration,
        "raw_request": {"endpoint": endpoint, "query": query, "variables": variables},
    }


def _assert_response(protocol, assertion, result, response):
    target = assertion["target"]
    body = result.get("body")
    duration = result.get("duration_ms", 0)
    if protocol == "graphql" and target == "graphql_errors":
        return graphql_executor._assert(assertion, response, body, duration)
    if protocol == "grpc" and target == "grpc_status":
        actual = result.get("grpc_status", "OK")
    elif target in {
        "status_code",
        "duration",
        "header",
        "body",
        "jsonpath",
        "json_schema",
        "schema",
        "body_contains",
        "response_header",
        "expression",
    }:
        return api_executor._assert(assertion, response, body, duration)
    elif protocol == "websocket" and target == "raw":
        return websocket_executor._assert_ws(assertion, body)
    else:
        actual = extract_json_value(body, assertion.get("expression") or target)
    return compare_assertion_operator(assertion.get("operator"), actual, assertion.get("expected"), target=target)


def _check_response(protocol, result, data, assertions) -> tuple[RunStatus, str | None]:
    records = data["assertions"] = list(result.get("assertions", []))
    if result.get("error"):
        return RunStatus.failed, result["error"]
    response = httpx.Response(result.get("status_code", 200), headers=result.get("headers", {}))
    for assertion in assertions:
        passed, message = _assert_response(protocol, assertion, result, response)
        records.append(assertion_result(assertion, passed=passed, message=message))
        if not passed:
            return RunStatus.failed, message
    if protocol == "graphql":
        error = graphql_executor.graphql_default_error(response.status_code, result.get("body"), assertions, records)
        if error:
            return RunStatus.failed, error
    if protocol == "grpc" and (status := result.get("grpc_status", "OK")) != "OK":
        from app.worker.executors.grpc_executor import expects_grpc_error

        if not expects_grpc_error(assertions, status):
            return RunStatus.error, f"gRPC 错误 [{status}]: {result.get('grpc_details', '')}"
    return RunStatus.passed, None


async def run_multiprotocol_case(
    db: Any,
    run: Any,
    case: Any,
    extra_vars: dict[str, Any],
) -> None:
    """多协议穿梭场景流执行引擎 (MultiProtocolPipelineExecutor)。

    支持在单一测试用例场景流中混编 HTTP、WebSocket、GraphQL 与 gRPC 步骤，
    实现跨协议共享上下文提取、透传、断言与批处理持久化。
    """
    cfg = case.config or {}
    evidence_redact_fields = cfg.get("dataset_redact_fields") or []
    project_id = await api_executor._resolve_case_project_id(db, case)
    plan = await prepare_protocol_plan(
        db, run, cfg, "mixed", _safe_publish_run_event, project_id=project_id, context=extra_vars
    )
    if plan is None:
        return
    steps = plan.steps

    shared_context: dict[str, Any] = {**extra_vars}
    all_passed = True
    total_start = time.monotonic()

    step_collector = StepResultBatchCollector(db)
    try:
        for idx, step in enumerate(steps):
            if await plan.skip(idx, step_collector, run, _safe_publish_run_event):
                continue
            context = shared_context if plan.policy.context_scope == "scenario" else dict(extra_vars)
            step_name = step.get("name", f"Step {idx + 1}")
            protocol = step["protocol"]

            step_start = time.monotonic()
            step_result = StepResult(
                run_id=run.id,
                step_index=idx,
                name=step_name,
                status=RunStatus.running,
                duration_ms=0,
            )

            request_data: dict[str, Any] = {}
            response_data: dict[str, Any] = {}
            error_msg: str | None = None
            step_status = RunStatus.passed

            with _tracer.start_as_current_span(f"pipeline.step.{idx}.{protocol}") as step_span:
                step_span.set_attribute("step.index", idx)
                step_span.set_attribute("step.protocol", protocol)

                # HTTP 和 GraphQL 适配器按字段渲染，不能再次解释数据行里形似模板的文本。
                if protocol in {"http", "graphql"}:
                    request_step = dict(step)
                    for field in ("timeout", "body_type"):
                        if field in step:
                            request_step[field] = render_template(step[field], context)
                else:
                    request_step = render_dict(step, context)
                step_redact_fields = list(evidence_redact_fields)
                step_redact_fields.extend(
                    collect_auth_redact_fields(
                        request_step.get("auth") or {},
                        lambda value: str(render_template(value, context)),
                    )
                )
                try:
                    if protocol == "http":
                        exec_res = await _execute_http_step(request_step, context)
                    elif protocol == "websocket":
                        exec_res = await _execute_websocket_step(request_step, context)
                    elif protocol == "grpc":
                        exec_res = await _execute_grpc_step(request_step, context)
                    elif protocol == "graphql":
                        exec_res = await _execute_graphql_step(request_step, context)
                    else:
                        raise ValueError(f"未支持的多协议类型: '{protocol}'")

                    request_data = exec_res.get("raw_request") or {}
                    resp_body = exec_res.get("body")
                    duration_ms = exec_res.get("duration_ms", 0)

                    response_data = response_contract(
                        protocol,
                        status_code=exec_res.get("status_code", 200),
                        headers=exec_res.get("headers", {}),
                        body=resp_body,
                        duration_ms=duration_ms,
                    )

                    # 1. 跨协议参数池变量提取
                    for key in ("messages", "grpc_status", "grpc_details"):
                        if key in exec_res:
                            response_data[key] = exec_res[key]
                    extraction_records: list[dict[str, Any]] = list(exec_res.get("extractions", []))
                    for ext in step.get("extractions", []):
                        var_name = ext.get("variable")
                        expr = ext.get("expression", "")
                        val = extract_json_value(resp_body, expr)
                        if val is not None and var_name:
                            context[var_name] = val
                        extraction_records.append(
                            extraction_result(
                                ext,
                                value=val,
                                success=val is not None,
                                error=None if val is not None else "未提取到值",
                            )
                        )
                    if extraction_records:
                        response_data["extractions"] = extraction_records

                    assertions = [api_executor._render_assertion(item, context) for item in step.get("assertions", [])]
                    step_status, error_msg = _check_response(protocol, exec_res, response_data, assertions)
                    if step_status != RunStatus.passed:
                        all_passed = False

                except Exception as exc:
                    step_status = RunStatus.error
                    all_passed = False
                    error_msg = str(exc)
                    step_span.record_exception(exc)

                step_result.status = step_status
                step_result.duration_ms = int((time.monotonic() - step_start) * 1000)
                persisted_request = redact_execution_evidence(request_data, step_redact_fields)
                persisted_response = redact_execution_evidence(response_data, step_redact_fields)
                step_result.request_data = persisted_request
                step_result.response_data = persisted_response
                step_result.error_message = error_msg

                await step_collector.add(step_result)

                # WebSocket 实时广播步骤进度
                await _safe_publish_run_event(
                    run.id,
                    {
                        "type": "step_result",
                        "run_id": run.id,
                        "step": {
                            "step_index": idx,
                            "name": step_name,
                            "protocol": protocol,
                            "status": step_status.value,
                            "duration_ms": step_result.duration_ms,
                            "request_data": persisted_request,
                            "response_data": persisted_response,
                            "error_message": error_msg,
                        },
                    },
                )

                plan.completed[idx] = step_status
    finally:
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
