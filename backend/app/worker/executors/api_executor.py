"""HTTP/REST 接口测试执行器"""

import asyncio
import json
import re
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from defusedxml import ElementTree as ET

import httpx
from jsonpath_ng import parse as jp_parse
from opentelemetry.trace import Status, StatusCode
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.otel import get_tracer
from app.core.minio_client import read_bytes
from app.models.case import TestRun, TestCase, StepResult, RunStatus
from app.models.api_schema import ApiSchemaAsset
from app.models.project import Module
from app.services.ai_healing import apply_healing_hook, enqueue_diagnosis, maybe_enqueue_run_healing
from app.services.api_session import (
    apply_cookies,
    load_project_api_session,
    save_project_api_session,
    serialize_cookies,
)
from app.services.api_hooks import execute_api_hooks
from app.services.api_auth import build_digest_auth, resolve_oauth2_client_credentials_token
from app.services.api_scenario import ApiScenarioError, build_api_scenario_policy, step_dependencies
from app.services.dataset_execution import redact_execution_evidence
from app.services.safe_expressions import SafeExpressionError, evaluate_safe_expression
from app.services.execution_contract import assertion_result, extraction_result, response_contract
from app.services.url_resolver import resolve_relative_url
from app.services.step_result_collector import StepResultBatchCollector
from app.services.template_variables import render_template_string, render_template_value
from app.worker.executors._assertion_helpers import (
    build_basic_auth_header,
    collect_auth_redact_fields,
    compare_assertion_operator,
)
from app.core.tracing import inject_w3c_trace_headers
from app.worker.executors.events import safe_publish_run_event as _safe_publish_run_event

_tracer = get_tracer("atp.executor.api")
_API_RETRY_DELAY_SECONDS = 1.0
MAX_API_RETRY_COUNT = 3


def parse_api_retry_count(step: dict[str, Any]) -> int:
    """Parse bounded write-safe retry count (0..3, default 0)."""
    raw = step.get("retry_count", 0)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0
    return max(0, min(MAX_API_RETRY_COUNT, value))


def is_write_safe_retryable(exc: Exception) -> bool:
    """Return True ONLY when the request provably never reached the server.

    ReadTimeout / WriteTimeout / HTTP error responses are NEVER retried so write
    endpoints (e.g. POST /orders) cannot silently duplicate business data.
    """
    return isinstance(exc, (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError))


async def _send_request_with_write_safe_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    timeout: float,
    request_kwargs: dict,
    response_type: str | None,
    sse_max_events: int,
    *,
    retry_count: int = 0,
    retry_delay_seconds: float | None = None,
) -> tuple[httpx.Response, list[dict] | None, dict[str, Any]]:
    """Send HTTP request with write-safe connect-only retries."""
    max_retries = max(0, min(MAX_API_RETRY_COUNT, int(retry_count or 0)))
    delay = _API_RETRY_DELAY_SECONDS if retry_delay_seconds is None else max(0.0, float(retry_delay_seconds))
    history: list[dict[str, Any]] = []
    for attempt in range(1, max_retries + 2):
        try:
            resp, streamed = await _send_request(
                client,
                method,
                url,
                timeout,
                request_kwargs,
                response_type,
                sse_max_events,
            )
            return (
                resp,
                streamed,
                {
                    "attempts": attempt,
                    "retry_count": max_retries,
                    "retried": attempt > 1,
                    "history": history,
                },
            )
        except Exception as exc:
            if not is_write_safe_retryable(exc) or attempt > max_retries:
                if history:
                    setattr(
                        exc,
                        "_atp_retry_meta",
                        {
                            "attempts": attempt,
                            "retry_count": max_retries,
                            "retried": attempt > 1,
                            "history": [
                                *history,
                                {"attempt": attempt, "error_type": type(exc).__name__, "error": str(exc)},
                            ],
                        },
                    )
                raise
            history.append({"attempt": attempt, "error_type": type(exc).__name__, "error": str(exc)})
            if delay > 0:
                await asyncio.sleep(delay)
    raise RuntimeError("unreachable retry loop")


async def _resolve_case_project_id(db: AsyncSession, case: TestCase) -> int | None:
    project_id = getattr(case, "project_id", None)
    if isinstance(project_id, int):
        return project_id
    module_id = getattr(case, "module_id", None)
    if not isinstance(module_id, int):
        return None
    result = await db.execute(select(Module.project_id).where(Module.id == module_id))
    return result.scalar_one_or_none()


async def _resolve_schema_assertions(
    db: AsyncSession,
    assertions: object,
    project_id: int | None,
) -> list[dict]:
    """Resolve optional schema asset references without trusting cross-project IDs."""
    if not isinstance(assertions, list):
        return []
    resolved: list[dict] = []
    for assertion in assertions:
        if not isinstance(assertion, dict):
            continue
        item = dict(assertion)
        asset_id = item.get("schema_asset_id")
        if asset_id is not None:
            if project_id is None:
                raise ValueError("JSON Schema 资产缺少项目上下文")
            try:
                normalized_id = int(asset_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("JSON Schema 资产 ID 无效") from exc
            asset = await db.get(ApiSchemaAsset, normalized_id)
            if asset is None or asset.project_id != project_id:
                raise ValueError("JSON Schema 资产不存在或不属于当前项目")
            item["schema"] = asset.definition
        resolved.append(item)
    return resolved


async def _record_skipped_scenario_step(
    db: AsyncSession,
    run: TestRun,
    index: int,
    name: str,
    reason: str,
    collector: StepResultBatchCollector | None = None,
) -> None:
    result = StepResult(
        run_id=run.id,
        step_index=index,
        name=name,
        status=RunStatus.skipped,
        duration_ms=0,
        response_data={"orchestration": {"skipped": True, "reason": reason}},
        error_message=reason,
    )
    if collector is not None:
        await collector.add(result)
    else:
        db.add(result)
        await db.commit()
    await _safe_publish_run_event(
        run.id,
        {
            "type": "step_result",
            "run_id": run.id,
            "step": {
                "step_index": index,
                "name": name,
                "status": RunStatus.skipped.value,
                "duration_ms": 0,
                "response_data": result.response_data,
                "error_message": reason,
            },
        },
    )


async def run_api_case(db: AsyncSession, run: TestRun, case: TestCase, extra_vars: dict):
    evidence_redact_fields = (case.config or {}).get("dataset_redact_fields") or []
    cfg = case.config  # 用例配置 JSON
    steps = cfg.get("steps", [{"name": "主请求", **cfg}])
    policy = build_api_scenario_policy(cfg)
    if not isinstance(steps, list):
        raise ApiScenarioError("API 场景 steps 必须是数组")

    reuse_api_session = policy.session_lifecycle == "reuse"
    project_id: int | None = None
    try:
        project_id = await _resolve_case_project_id(db, case)
    except Exception:
        project_id = None
    shared_client: httpx.AsyncClient | None = None
    if reuse_api_session:
        if project_id is not None:
            shared_client_kwargs: dict[str, Any] = {}
            if settings.OUTBOUND_ALLOW_PRIVATE_NETWORKS:
                shared_client_kwargs["verify"] = False
            shared_client = httpx.AsyncClient(**shared_client_kwargs)
            try:
                apply_cookies(shared_client.cookies, await load_project_api_session(project_id))
            except Exception:
                # Optional session reuse must not make an otherwise valid API case fail.
                pass

    context: dict = {**extra_vars}  # 变量上下文
    all_passed = True
    total_start = time.monotonic()
    completed_status: dict[int, RunStatus] = {}
    stop_remaining = False
    oauth_token_cache: dict[str, tuple[str, float]] = {}
    require_assertions = bool(cfg.get("require_assertions", False))
    retried_step_count = 0
    unchecked_step_count = 0

    step_collector = StepResultBatchCollector(db)
    try:
        for idx, step in enumerate(steps):
            step_name = step.get("name", f"Step {idx + 1}")
            dependencies = step_dependencies(step, idx)
            failed_dependencies = [
                dependency
                for dependency in dependencies
                if completed_status.get(dependency) in {RunStatus.failed, RunStatus.error, RunStatus.skipped}
            ]
            if stop_remaining or failed_dependencies:
                reason = (
                    "场景失败策略已停止后续步骤"
                    if stop_remaining
                    else f"依赖步骤未通过: {', '.join(str(item + 1) for item in failed_dependencies)}"
                )
                await _record_skipped_scenario_step(db, run, idx, step_name, reason, collector=step_collector)
                completed_status[idx] = RunStatus.skipped
                all_passed = False
                continue
            request_context = context if policy.context_scope == "scenario" else {**extra_vars}
            with _tracer.start_as_current_span(f"step.{idx}") as step_span:
                step_span.set_attribute("step.index", idx)
                step_span.set_attribute("step.name", step_name)

                step_start = time.monotonic()
                step_result = StepResult(
                    run_id=run.id,
                    step_index=idx,
                    name=step_name,
                    status=RunStatus.running,
                )

                request_data = {}
                response_data = {}
                assertion_records: list[dict] = []
                extraction_records: list[dict] = []
                error_msg = None
                step_status = RunStatus.passed
                step_redact_fields = list(evidence_redact_fields)

                try:
                    raw_assertions = step.get("assertions") or []
                    if require_assertions and (not isinstance(raw_assertions, list) or len(raw_assertions) == 0):
                        unchecked_step_count += 1
                        step_status = RunStatus.failed
                        all_passed = False
                        error_msg = "步骤未配置任何断言，已按 require_assertions 策略在发送请求前拦截"
                        response_data = {
                            "verification_status": "unchecked",
                            "assertions": [],
                        }
                    else:
                        hook_summaries = execute_api_hooks(step.get("pre_actions"), request_context)
                        # 变量替换与环境相对路径补全
                        url = _render(step.get("url", ""), request_context)
                        url = resolve_relative_url(
                            url,
                            str(request_context.get("base_url") or request_context.get("BASE_URL") or ""),
                        )
                        method = step.get("method", "GET").upper()
                        headers = {k: _render(v, request_context) for k, v in step.get("headers", {}).items()}
                        params = {k: _render(v, request_context) for k, v in step.get("params", {}).items()}
                        cookies = {k: _render(v, request_context) for k, v in step.get("cookies", {}).items()}
                        env_auth_cookies = extra_vars.get("_env_auth_cookies")
                        if isinstance(env_auth_cookies, dict) and env_auth_cookies:
                            cookies = {**{str(k): str(v) for k, v in env_auth_cookies.items()}, **cookies}
                            step_redact_fields.extend(str(k) for k in env_auth_cookies.keys() if k)
                        timeout = step.get("timeout", 30)
                        step_span.set_attribute("http.request.method", method)
                        step_span.set_attribute("http.url", url)

                        # 认证注入（使用 request_context 确保 step 作用域前置 Hook 变量也可注入认证头）
                        auth_cfg = step.get("auth", {})
                        auth_type = auth_cfg.get("type")
                        env_auth_headers = extra_vars.get("_env_auth_headers")
                        if isinstance(env_auth_headers, dict) and env_auth_headers and auth_type in {None, "", "none"}:
                            existing_lower = {k.lower() for k in headers}
                            for h_key, h_val in env_auth_headers.items():
                                if str(h_key).lower() not in existing_lower:
                                    headers[str(h_key)] = str(h_val)
                                if h_key:
                                    step_redact_fields.append(str(h_key))
                        step_redact_fields.extend(
                            collect_auth_redact_fields(auth_cfg, lambda value: _render(str(value), request_context))
                        )
                        if auth_type == "bearer":
                            headers["Authorization"] = f"Bearer {_render(auth_cfg.get('token', ''), request_context)}"
                        elif auth_type == "basic":
                            headers["Authorization"] = build_basic_auth_header(
                                auth_cfg, lambda value: _render(str(value), request_context)
                            )
                        elif auth_type == "apikey":
                            header_name = _render(auth_cfg.get("header", "X-API-Key"), request_context).strip()
                            header_value = _render(auth_cfg.get("value", ""), request_context)
                            if header_name:
                                headers[header_name] = header_value
                        headers = inject_w3c_trace_headers(
                            headers,
                            run_id=getattr(run, "id", None),
                            case_id=getattr(case, "id", None),
                            trace_id=getattr(run, "trace_id", None),
                        )

                        request_kwargs, request_body_for_record = await _build_request_kwargs(
                            step,
                            request_context,
                            headers=headers,
                            params=params,
                            cookies=cookies,
                            project_id=project_id,
                        )
                        url = merge_url_query_params(url, request_kwargs)
                        if auth_type == "digest":
                            request_kwargs["auth"] = build_digest_auth(
                                auth_cfg, lambda value: _render(value, request_context)
                            )
                        elif auth_type == "oauth2_client_credentials":
                            headers["Authorization"] = await resolve_oauth2_client_credentials_token(
                                auth_cfg,
                                lambda value: _render(value, request_context),
                                float(timeout),
                                oauth_token_cache,
                            )
                        request_data = {
                            "method": method,
                            "url": url,
                            "headers": headers,
                            "params": params,
                            "cookies": cookies,
                            "body": request_body_for_record,
                        }
                        if shared_client is not None and cookies:
                            shared_client.cookies.update(cookies)
                            request_kwargs.pop("cookies", None)
                        step_retry_count = parse_api_retry_count(step)
                        if shared_client is not None:
                            resp, streamed_body, retry_meta = await _send_request_with_write_safe_retry(
                                shared_client,
                                method,
                                url,
                                timeout,
                                request_kwargs,
                                step.get("response_type"),
                                step.get("sse_max_events", 100),
                                retry_count=step_retry_count,
                            )
                        else:
                            client_kwargs: dict[str, Any] = {"timeout": timeout}
                            if settings.OUTBOUND_ALLOW_PRIVATE_NETWORKS:
                                client_kwargs["verify"] = False
                            async with httpx.AsyncClient(**client_kwargs) as client:
                                resp, streamed_body, retry_meta = await _send_request_with_write_safe_retry(
                                    client,
                                    method,
                                    url,
                                    timeout,
                                    request_kwargs,
                                    step.get("response_type"),
                                    step.get("sse_max_events", 100),
                                    retry_count=step_retry_count,
                                )

                        if retry_meta.get("retried"):
                            retried_step_count += 1

                        duration = int((time.monotonic() - step_start) * 1000)
                        resp_body = (
                            streamed_body
                            if streamed_body is not None
                            else _parse_response_body(resp, step.get("response_type"))
                        )

                        response_data = response_contract(
                            "http",
                            status_code=resp.status_code,
                            headers=dict(resp.headers),
                            body=resp_body,
                            duration_ms=duration,
                        )
                        if retry_meta.get("attempts", 1) > 1 or step_retry_count > 0:
                            response_data["retry"] = retry_meta
                        step_span.set_attribute("http.response.status_code", resp.status_code)

                        # 变量提取
                        for extraction in step.get("extractions", []):
                            val = _extract_value(
                                resp_body,
                                extraction.get("expression", ""),
                                extraction.get("type", "jsonpath"),
                                response_headers=dict(resp.headers),
                            )
                            if val is not None:
                                request_context[extraction["variable"]] = val
                            extraction_records.append(
                                extraction_result(
                                    extraction,
                                    value=val,
                                    success=val is not None,
                                    error=None if val is not None else "未提取到值",
                                )
                            )
                        response_data["extractions"] = extraction_records

                        hook_summaries.extend(
                            execute_api_hooks(
                                step.get("post_actions"),
                                request_context,
                                response_body=resp_body,
                                response_headers=dict(resp.headers),
                            )
                        )
                        if hook_summaries:
                            response_data["hook_actions"] = hook_summaries

                        # 断言
                        assertions = await _resolve_schema_assertions(db, raw_assertions, project_id)
                        if not assertions:
                            unchecked_step_count += 1
                            response_data["verification_status"] = "unchecked"
                        else:
                            response_data["verification_status"] = "verified"
                            for assertion in assertions:
                                rendered_assertion = _render_assertion(assertion, request_context)
                                passed, msg = _assert(rendered_assertion, resp, resp_body, duration)
                                assertion_records.append(
                                    assertion_result(rendered_assertion, passed=passed, message=msg)
                                )
                                if not passed:
                                    step_status = RunStatus.failed
                                    all_passed = False
                                    error_msg = msg
                                    break
                        response_data["assertions"] = assertion_records

                except Exception as e:
                    step_status = RunStatus.error
                    all_passed = False
                    error_msg = str(e)
                    retry_meta = getattr(e, "_atp_retry_meta", None)
                    if isinstance(retry_meta, dict):
                        response_data["retry"] = retry_meta
                    step_span.record_exception(e)

                step_result.status = step_status
                step_result.duration_ms = int((time.monotonic() - step_start) * 1000)
                persisted_request_data = redact_execution_evidence(request_data, step_redact_fields)
                persisted_response_data = redact_execution_evidence(response_data, step_redact_fields)
                step_result.request_data = persisted_request_data
                step_result.response_data = persisted_response_data
                step_result.error_message = error_msg
                needs_healing = apply_healing_hook(step_result)
                await step_collector.add(step_result, flush=needs_healing)
                if needs_healing:
                    enqueue_diagnosis(step_result.id)

                step_span.set_attribute("step.status", step_status.value)
                step_span.set_attribute("step.duration_ms", step_result.duration_ms)
                if step_status in (RunStatus.failed, RunStatus.error):
                    step_span.set_status(Status(StatusCode.ERROR, error_msg or step_status.value))

                completed_status[idx] = step_status
                if step_status in (RunStatus.failed, RunStatus.error) and policy.failure_strategy == "stop":
                    stop_remaining = True

                # 推送步骤结果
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
    finally:
        try:
            await step_collector.flush()
        finally:
            if shared_client is not None:
                try:
                    if project_id is not None:
                        await save_project_api_session(project_id, serialize_cookies(shared_client.cookies))
                except Exception:
                    # Redis is an optional persistence layer for this opt-in feature.
                    pass
                finally:
                    await shared_client.aclose()

    total_ms = int((time.monotonic() - total_start) * 1000)
    run.status = RunStatus.passed if all_passed else RunStatus.failed
    run.duration_ms = total_ms
    if retried_step_count > 0 or unchecked_step_count > 0:
        run.result_summary = {
            **dict(run.result_summary or {}),
            "retried_step_count": retried_step_count,
            "unchecked_step_count": unchecked_step_count,
        }
    await db.commit()

    # iter3 多 step 综合诊断（异步入队，不阻塞 completed 推送）
    await maybe_enqueue_run_healing(db, run)

    # 推送执行完成
    await _safe_publish_run_event(
        run.id,
        {
            "type": "completed",
            "run_id": run.id,
            "status": run.status.value,
            "duration_ms": total_ms,
        },
    )


def _render(template: str, context: dict) -> str:
    """渲染 {{variable}} 与内置 {{$dynamic}} 占位符。"""
    return render_template_string(template, context)


def _render_body_value(value: Any, context: dict[str, Any]) -> Any:
    """Render placeholders recursively while preserving exact-placeholder types."""
    return render_template_value(value, context, preserve_type=True)


def merge_url_query_params(url: str, request_kwargs: dict[str, Any]) -> str:
    """Merge non-empty query params into an URL that already contains query parameters.

    httpx treats any non-None ``params`` mapping (including ``{}``) as replacing the
    URL's existing query string, so empty params must be omitted and non-empty params
    must be merged when the URL already carries query parameters.
    """
    raw_params = request_kwargs.get("params")
    if not raw_params:
        request_kwargs.pop("params", None)
        return url
    parsed = urlsplit(url)
    if not parsed.query or not isinstance(raw_params, dict):
        return url
    param_items = [(str(k), str(v)) for k, v in raw_params.items()]
    override_keys = {key for key, _ in param_items}
    merged = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k not in override_keys]
    merged.extend(param_items)
    request_kwargs.pop("params", None)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(merged), parsed.fragment))


async def _build_request_kwargs(
    step: dict,
    context: dict,
    *,
    headers: dict[str, str],
    params: dict[str, str],
    cookies: dict[str, str],
    project_id: int | None,
) -> tuple[dict, object]:
    """Build httpx request arguments while keeping file bytes out of run records."""
    body_type = step.get("body_type", "none")
    body = step.get("body")
    kwargs: dict = {"headers": headers}
    if params:
        kwargs["params"] = params
    record_body = body

    if body_type == "json":
        record_body = _render_body_value(body, context)
        kwargs["json"] = record_body
    elif body_type == "form":
        record_body = _render_body_value(body, context)
        kwargs["data"] = record_body
    elif body_type in {"raw", "xml"}:
        kwargs["content"] = _render(body if isinstance(body, str) else "", context)
        if body_type == "xml" and not any(key.lower() == "content-type" for key in headers):
            headers["Content-Type"] = "application/xml"
    elif body_type == "multipart":
        form_data: dict[str, str] = {}
        files: list[tuple[str, tuple[str, bytes, str]]] = []
        record_parts: list[dict] = []
        for part in step.get("multipart", []):
            name = _render(str(part.get("name", "")), context).strip()
            if not name:
                continue
            part_type = part.get("type", "text")
            if part_type == "file":
                object_name = str(part.get("object_name", ""))
                expected_prefix = f"api-files/projects/{project_id}/" if project_id is not None else "api-files/"
                if not object_name.startswith(expected_prefix):
                    raise ValueError("multipart 文件引用无效，必须使用 API 请求文件上传返回的对象")
                content = await asyncio.to_thread(read_bytes, object_name)
                filename = _render(str(part.get("filename") or "upload.bin"), context)
                content_type = str(part.get("content_type") or "application/octet-stream")
                files.append((name, (filename, content, content_type)))
                record_parts.append(
                    {
                        "name": name,
                        "type": "file",
                        "filename": filename,
                        "object_name": object_name,
                        "content_type": content_type,
                        "size": len(content),
                    }
                )
            else:
                value = _render(str(part.get("value", "")), context)
                form_data[name] = value
                record_parts.append({"name": name, "type": "text", "value": value})
        kwargs["data"] = form_data
        kwargs["files"] = files
        record_body = record_parts
    elif body_type != "none":
        raise ValueError(f"不支持的请求体类型: {body_type}")

    if cookies:
        kwargs["cookies"] = cookies
    return kwargs, record_body


async def _send_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    timeout: float,
    request_kwargs: dict,
    response_type: str | None,
    sse_max_events: int,
) -> tuple[httpx.Response, list[dict] | None]:
    """Send a regular request or consume a bounded Server-Sent Events stream."""
    if response_type != "sse":
        return await client.request(method, url, timeout=timeout, **request_kwargs), None

    events: list[dict] = []
    max_events = max(1, min(int(sse_max_events), 1000))
    async with client.stream(method, url, timeout=timeout, **request_kwargs) as response:
        current_event = "message"
        data_lines: list[str] = []
        async for line in response.aiter_lines():
            if line.startswith("event:"):
                current_event = line[6:].strip() or "message"
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif not line.strip() and data_lines:
                events.append({"event": current_event, "data": "\n".join(data_lines)})
                current_event = "message"
                data_lines = []
                if len(events) >= max_events:
                    break
        if data_lines and len(events) < max_events:
            events.append({"event": current_event, "data": "\n".join(data_lines)})
        return response, events


def _parse_response_body(resp: httpx.Response, response_type: str | None):
    if response_type == "xml":
        return resp.text
    try:
        return resp.json()
    except Exception:
        return resp.text


def _jsonpath_extract(data, expression: str):
    try:
        matches = jp_parse(expression).find(data)
        return matches[0].value if matches else None
    except Exception:
        return None


def _xpath_extract(xml_text: str, expression: str):
    """Extract text/attribute values using ElementTree's safe XPath subset."""
    if not isinstance(xml_text, str) or not xml_text.strip() or not expression.strip():
        return None
    try:
        root = ET.fromstring(xml_text)
        path = expression.strip()
        attribute = None
        if "/@" in path:
            path, attribute = path.rsplit("/@", 1)
        if path in {".", ""}:
            node = root
        else:
            if path.startswith("//"):
                path = f".{path}"
            elif path.startswith("/"):
                path = f".{path}"
            node = root.find(path)
        if node is None:
            return None
        if attribute:
            return node.attrib.get(attribute)
        return node.text if node.text is not None else node
    except (ET.ParseError, SyntaxError, ValueError):
        return None


def _regex_extract(data: Any, pattern: str):
    if not pattern:
        return None
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    try:
        matched = re.search(pattern, text)
    except re.error:
        return None
    if not matched:
        return None
    return matched.group(1) if matched.groups() else matched.group(0)


def _extract_value(
    data,
    expression: str,
    expression_type: str = "jsonpath",
    *,
    response_headers: dict[str, str] | None = None,
):
    kind = str(expression_type or "jsonpath").strip().lower()
    if kind == "xpath":
        return _xpath_extract(data, expression)
    if kind == "regex":
        return _regex_extract(data, expression)
    if kind == "header":
        if not response_headers:
            return None
        target_name = str(expression or "").strip().lower()
        for k, v in response_headers.items():
            if str(k).lower() == target_name:
                return v
        return None
    return _jsonpath_extract(data, expression)


def _load_schema(schema):
    if isinstance(schema, str):
        try:
            return json.loads(schema)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON Schema 不是合法 JSON: {exc.msg}") from exc
    return schema


def _schema_valid(body, schema) -> tuple[bool, str]:
    try:
        from jsonschema import Draft202012Validator

        schema = _load_schema(schema)
        errors = sorted(Draft202012Validator(schema).iter_errors(body), key=lambda error: list(error.path))
        if errors:
            error = errors[0]
            path = ".".join(str(item) for item in error.path) or "$"
            return False, f"JSON Schema 校验失败 [{path}]: {error.message}"
        return True, ""
    except ImportError as exc:
        raise ValueError("JSON Schema 校验依赖未安装") from exc


def _render_assertion(assertion: dict, context: dict | None) -> dict:
    """按上下文单次渲染断言期望值与表达式，空 dict 仍允许展开内置 {{$...}} 变量。"""
    if context is None:
        return assertion
    target = assertion.get("target")
    operator = assertion.get("operator")
    if target in {"json_schema", "schema"}:
        return assertion

    updated: dict[str, Any] = {}
    if target == "expression" or operator in {"expression", "safe_expression"}:
        expression = assertion.get("expression")
        expected = assertion.get("expected")
        if isinstance(expression, str) and "{{" in expression:
            rendered_expr = _render(expression, context)
            if rendered_expr != expression:
                updated["expression"] = rendered_expr
        elif expression is None and isinstance(expected, str) and "{{" in expected:
            rendered_exp = _render(expected, context)
            if rendered_exp != expected:
                updated["expected"] = rendered_exp
        return {**assertion, **updated} if updated else assertion

    expected = assertion.get("expected")
    if expected is not None:
        rendered_expected = _render_body_value(expected, context)
        if rendered_expected != expected:
            updated["expected"] = rendered_expected
    expression = assertion.get("expression")
    if isinstance(expression, str) and "{{" in expression:
        rendered_expression = _render(expression, context)
        if rendered_expression != expression:
            updated["expression"] = rendered_expression
    return {**assertion, **updated} if updated else assertion


def _assert(
    assertion: dict,
    resp: httpx.Response,
    body,
    duration_ms: int,
    context: dict | None = None,
) -> tuple[bool, str]:
    if context is not None:
        assertion = _render_assertion(assertion, context)
    raw_target = str(assertion.get("target") or "").strip().lower()
    operator = assertion.get("operator")  # eq / contains / gt / lt / exists / not_empty
    expected = assertion.get("expected")
    expression = assertion.get("expression", "")
    expression_type = assertion.get("expression_type", assertion.get("type", "jsonpath"))

    if raw_target == "jsonpath":
        target = "body"
        expression_type = "jsonpath"
    elif raw_target == "body_contains":
        target = "body"
        expression = ""
        if not operator:
            operator = "contains"
    elif raw_target == "response_header":
        target = "header"
    else:
        target = raw_target

    if target == "expression" or operator in {"expression", "safe_expression"}:
        expression_text = str(expression or expected or "")
        try:
            value = evaluate_safe_expression(
                expression_text,
                {
                    "status_code": resp.status_code,
                    "body": body,
                    "headers": dict(resp.headers),
                    "response_time_ms": duration_ms,
                },
            )
        except SafeExpressionError as exc:
            return False, f"受限表达式无效: {exc}"
        if not bool(value):
            return False, f"表达式断言失败: {expression_text}"
        return True, ""

    if target in {"json_schema", "schema"}:
        try:
            valid, message = _schema_valid(body, assertion.get("schema", expected))
        except ValueError as exc:
            return False, str(exc)
        operator = operator or "valid"
        ok = valid if operator == "valid" else not valid if operator == "invalid" else False
        if not ok:
            return False, message or f"JSON Schema 断言失败，实际响应符合 Schema: {valid}"
        return True, ""

    actual = None
    if target == "status_code":
        actual = resp.status_code
    elif target == "body":
        actual = _extract_value(body, expression, expression_type) if expression else body
    elif target == "header":
        actual = resp.headers.get(expression)
    elif target == "duration":
        actual = duration_ms

    return compare_assertion_operator(operator, actual, expected, target=str(target or ""))
