"""LLM 调用客户端，统一 prompt → text 及流式事件接口。

支持六类 provider:
  - deepseek / openai / openai_compatible / qwen / ollama → OpenAI-compatible chat/completions
  - openai_responses → OpenAI Responses API (/v1/responses)
  - claude / anthropic → Anthropic /v1/messages

均通过 httpx 直接发起 HTTP 请求，避免引入 SDK。
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

import httpx

logger = logging.getLogger(__name__)

LLMStreamEventKind = Literal["reasoning", "token"]


_DEFAULT_ENDPOINTS = {
    "deepseek": "https://api.deepseek.com",
    "openai": "https://api.openai.com",
    "openai_responses": "https://api.openai.com",
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode",
    "ollama": "http://localhost:11434",
    "claude": "https://api.anthropic.com",
    "anthropic": "https://api.anthropic.com",
}


@dataclass
class LLMRequest:
    provider: str
    api_key: str
    model_name: str
    prompt: str
    endpoint: str | None = None
    temperature: float = 0.4
    max_tokens: int = 8192
    system_prompt: str | None = None
    timeout_seconds: float = 90.0
    extra_params: dict | None = None
    image_base64: str | None = None
    image_media_type: str = "image/png"


@dataclass
class LLMResponse:
    text: str
    raw: dict


def _resolve_endpoint(provider: str, endpoint: str | None) -> str:
    base = endpoint or _DEFAULT_ENDPOINTS.get(provider)
    if not base:
        raise ValueError(f"未配置 endpoint 且 provider={provider} 无默认值")
    return base.rstrip("/")


def _v1_url(base: str, resource: str) -> str:
    """Build a provider URL without duplicating a user-supplied /v1 prefix."""
    if base.endswith("/v1"):
        return f"{base}/{resource}"
    return f"{base}/v1/{resource}"


def _build_openai_compatible_request(
    request: LLMRequest, *, stream: bool = False
) -> tuple[str, dict[str, Any], dict[str, str]]:
    base = _resolve_endpoint(request.provider, request.endpoint)
    url = _v1_url(base, "chat/completions")
    messages: list[dict] = []
    if request.system_prompt:
        messages.append({"role": "system", "content": request.system_prompt})
    if request.image_base64:
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": request.prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{request.image_media_type};base64,{request.image_base64}"},
                    },
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": request.prompt})

    payload: dict[str, Any] = {
        "model": request.model_name,
        "messages": messages,
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
    }
    if stream:
        payload["stream"] = True
    if request.extra_params:
        payload.update(request.extra_params)

    headers = {"Content-Type": "application/json"}
    if request.api_key:
        headers["Authorization"] = f"Bearer {request.api_key}"
    return url, payload, headers


def _build_claude_request(request: LLMRequest, *, stream: bool = False) -> tuple[str, dict[str, Any], dict[str, str]]:
    base = _resolve_endpoint(request.provider, request.endpoint)
    url = _v1_url(base, "messages")

    payload: dict[str, Any] = {
        "model": request.model_name,
        "max_tokens": request.max_tokens,
        "temperature": request.temperature,
        "messages": [
            {
                "role": "user",
                "content": (
                    [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": request.image_media_type,
                                "data": request.image_base64,
                            },
                        },
                        {"type": "text", "text": request.prompt},
                    ]
                    if request.image_base64
                    else request.prompt
                ),
            }
        ],
    }
    if stream:
        payload["stream"] = True
    if request.system_prompt:
        payload["system"] = request.system_prompt
    if request.extra_params:
        payload.update(request.extra_params)

    headers = {
        "x-api-key": request.api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    return url, payload, headers


def _build_openai_responses_request(
    request: LLMRequest, *, stream: bool = False
) -> tuple[str, dict[str, Any], dict[str, str]]:
    base = _resolve_endpoint(request.provider, request.endpoint)
    url = _v1_url(base, "responses")
    if request.image_base64:
        input_payload: Any = [
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": request.prompt},
                    {
                        "type": "input_image",
                        "image_url": f"data:{request.image_media_type};base64,{request.image_base64}",
                    },
                ],
            }
        ]
    else:
        input_payload = request.prompt

    payload: dict[str, Any] = {
        "model": request.model_name,
        "input": input_payload,
        "max_output_tokens": request.max_tokens,
    }
    if stream:
        payload["stream"] = True
    if request.system_prompt:
        payload["instructions"] = request.system_prompt
    if request.extra_params:
        payload.update(request.extra_params)

    headers = {"Content-Type": "application/json"}
    if request.api_key:
        headers["Authorization"] = f"Bearer {request.api_key}"
    return url, payload, headers


async def _call_openai_compatible(request: LLMRequest) -> LLMResponse:
    url, payload, headers = _build_openai_compatible_request(request, stream=False)

    async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"LLM 返回结构无效: {data}") from exc
    return LLMResponse(text=text or "", raw=data)


async def _call_claude(request: LLMRequest) -> LLMResponse:
    url, payload, headers = _build_claude_request(request, stream=False)

    async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    blocks = data.get("content") or []
    text_parts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return LLMResponse(text="".join(text_parts), raw=data)


def _extract_responses_text(data: dict[str, Any]) -> str:
    output_text = data.get("output_text")
    if isinstance(output_text, str) and output_text:
        return output_text
    parts: list[str] = []
    for item in data.get("output") or []:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        for content in item.get("content") or []:
            if not isinstance(content, dict):
                continue
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                parts.append(content["text"])
    return "".join(parts)


async def _call_openai_responses(request: LLMRequest) -> LLMResponse:
    url, payload, headers = _build_openai_responses_request(request, stream=False)

    async with httpx.AsyncClient(timeout=request.timeout_seconds) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    text = _extract_responses_text(data)
    if not text and not isinstance(data.get("output"), list):
        raise ValueError(f"LLM 返回结构无效: {data}")
    return LLMResponse(text=text, raw=data)


async def call_llm(request: LLMRequest) -> LLMResponse:
    """统一入口：根据 provider 路由到具体适配器。"""
    provider = request.provider.lower()
    if provider in ("claude", "anthropic"):
        return await _call_claude(request)
    if provider == "openai_responses":
        return await _call_openai_responses(request)
    if provider in ("deepseek", "openai", "openai_compatible", "qwen", "ollama"):
        return await _call_openai_compatible(request)
    raise ValueError(f"不支持的 provider: {provider}")


def _stream_timeout(request: LLMRequest) -> httpx.Timeout:
    return httpx.Timeout(connect=15.0, read=request.timeout_seconds, write=30.0, pool=15.0)


def _iter_sse_json_events(line: str) -> dict[str, Any] | Literal["done"] | None:
    stripped = line.strip()
    if not stripped or not stripped.startswith("data:"):
        return None
    data_str = stripped[5:].strip()
    if not data_str:
        return None
    if data_str == "[DONE]":
        return "done"
    try:
        parsed = json.loads(data_str)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def stream_openai_compatible_events(request: LLMRequest) -> AsyncIterator[tuple[LLMStreamEventKind, str]]:
    """Stream reasoning and answer text deltas from OpenAI-compatible chat/completions."""
    url, payload, headers = _build_openai_compatible_request(request, stream=True)

    async with httpx.AsyncClient(timeout=_stream_timeout(request)) as client:
        async with client.stream("POST", url, json=payload, headers=headers) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                event = _iter_sse_json_events(line)
                if event == "done":
                    break
                if event is None:
                    continue
                try:
                    choices = event.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                    if isinstance(reasoning, str) and reasoning:
                        yield ("reasoning", reasoning)
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield ("token", content)
                except (KeyError, IndexError, TypeError):
                    continue


async def stream_openai_compatible(request: LLMRequest) -> AsyncIterator[str]:
    async for kind, text in stream_openai_compatible_events(request):
        if kind == "token":
            yield text


async def stream_openai_responses_events(request: LLMRequest) -> AsyncIterator[tuple[LLMStreamEventKind, str]]:
    """Stream reasoning summaries and output text deltas from OpenAI Responses API."""
    url, payload, headers = _build_openai_responses_request(request, stream=True)
    emitted_token = False

    async with httpx.AsyncClient(timeout=_stream_timeout(request)) as client:
        async with client.stream("POST", url, json=payload, headers=headers) as resp:
            resp.raise_for_status()
            resp_headers = getattr(resp, "headers", None)
            content_type = str(resp_headers.get("content-type") or "").lower() if resp_headers else "text/event-stream"
            if content_type and "text/event-stream" not in content_type and "json" in content_type:
                raw_bytes = await resp.aread()
                data = json.loads(raw_bytes.decode("utf-8"))
                text = _extract_responses_text(data)
                if text:
                    yield ("token", text)
                return

            async for line in resp.aiter_lines():
                event = _iter_sse_json_events(line)
                if event == "done":
                    break
                if event is None:
                    continue
                event_type = str(event.get("type") or "")
                if event_type in {"response.reasoning_summary_text.delta", "response.reasoning_text.delta"}:
                    delta = event.get("delta")
                    if isinstance(delta, str) and delta:
                        yield ("reasoning", delta)
                elif event_type == "response.output_text.delta":
                    delta = event.get("delta")
                    if isinstance(delta, str) and delta:
                        emitted_token = True
                        yield ("token", delta)
                elif event_type in {"response.failed", "error"}:
                    err = event.get("error") or (event.get("response") or {}).get("error") or event
                    raise ValueError(f"LLM 流式响应失败: {err}")
                elif event_type == "response.completed" and not emitted_token:
                    completed_resp = event.get("response")
                    if isinstance(completed_resp, dict):
                        fallback_text = _extract_responses_text(completed_resp)
                        if fallback_text:
                            emitted_token = True
                            yield ("token", fallback_text)


async def stream_claude_events(request: LLMRequest) -> AsyncIterator[tuple[LLMStreamEventKind, str]]:
    """Stream thinking and text deltas from Anthropic Messages API."""
    url, payload, headers = _build_claude_request(request, stream=True)

    async with httpx.AsyncClient(timeout=_stream_timeout(request)) as client:
        async with client.stream("POST", url, json=payload, headers=headers) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                event = _iter_sse_json_events(line)
                if event == "done":
                    break
                if event is None:
                    continue
                event_type = str(event.get("type") or "")
                if event_type == "content_block_delta":
                    delta = event.get("delta") or {}
                    if not isinstance(delta, dict):
                        continue
                    delta_type = delta.get("type")
                    if delta_type == "thinking_delta":
                        thinking = delta.get("thinking")
                        if isinstance(thinking, str) and thinking:
                            yield ("reasoning", thinking)
                    elif delta_type == "text_delta":
                        text = delta.get("text")
                        if isinstance(text, str) and text:
                            yield ("token", text)
                elif event_type == "error":
                    raise ValueError(f"Claude 流式响应失败: {event.get('error') or event}")
                elif event_type == "message_stop":
                    break


async def stream_llm_events(request: LLMRequest) -> AsyncIterator[tuple[LLMStreamEventKind, str]]:
    """统一流式事件入口：按 provider 实时产出 ``('reasoning' | 'token', delta)``。"""
    provider = request.provider.lower()
    if provider in ("deepseek", "openai", "openai_compatible", "qwen", "ollama"):
        async for kind, text in stream_openai_compatible_events(request):
            yield (kind, text)
        return
    if provider == "openai_responses":
        async for kind, text in stream_openai_responses_events(request):
            yield (kind, text)
        return
    if provider in ("claude", "anthropic"):
        async for kind, text in stream_claude_events(request):
            yield (kind, text)
        return
    raise ValueError(f"不支持的 provider: {provider}")


async def stream_llm(request: LLMRequest) -> AsyncIterator[str]:
    """统一流式入口：根据 provider 逐 token 产生回复。"""
    async for kind, text in stream_llm_events(request):
        if kind == "token":
            yield text
