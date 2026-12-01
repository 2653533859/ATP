"""Tests for app.services.ai_case.llm_client + prompts."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.ai_case.llm_client import LLMRequest, call_llm, stream_llm, stream_llm_events
from app.services.ai_case.prompts import build_user_prompt, parse_llm_json_array


# ──────────── prompts ────────────


def test_build_user_prompt_contains_constraints():
    prompt = build_user_prompt(
        endpoints=[{"method": "GET", "path": "/x", "summary": "S"}],
        user_requirement="登录场景",
        case_type="api",
        priority="P1",
        case_level="core",
        max_cases=3,
    )
    assert "P1" in prompt and "core" in prompt and "api" in prompt
    assert "GET /x" in prompt
    assert "登录场景" in prompt
    assert "3 条测试用例" in prompt


def test_build_user_prompt_includes_selected_dataset_and_mock_context():
    prompt = build_user_prompt(
        endpoints=[],
        user_requirement="登录",
        case_type="api",
        priority="P2",
        case_level="regression",
        max_cases=2,
        dataset_context={"name": "accounts", "schema_fields": [{"name": "username"}]},
        mock_context=[{"method": "POST", "path": "/login", "status_code": 200}],
    )

    assert "accounts" in prompt
    assert "username" in prompt
    assert "POST" in prompt and "/login" in prompt
    assert "{{字段名}}" in prompt


def test_build_user_prompt_empty_endpoints():
    prompt = build_user_prompt(
        endpoints=[],
        user_requirement="",
        case_type="api",
        priority="P2",
        case_level="regression",
        max_cases=1,
    )
    assert "未提供接口" in prompt


def test_parse_llm_json_array_plain():
    text = '[{"name": "a"}, {"name": "b"}]'
    assert parse_llm_json_array(text) == [{"name": "a"}, {"name": "b"}]


def test_parse_llm_json_array_with_fence():
    text = """```json
[{"name": "a"}]
```"""
    assert parse_llm_json_array(text) == [{"name": "a"}]


def test_parse_llm_json_array_with_prefix_text():
    text = '说明文字...\n[{"x": 1}]\n收尾'
    assert parse_llm_json_array(text) == [{"x": 1}]


def test_parse_llm_json_array_missing_bracket_raises():
    with pytest.raises(ValueError):
        parse_llm_json_array("not json")


def test_parse_llm_json_array_not_array():
    with pytest.raises(ValueError):
        parse_llm_json_array('{"name": "a"}')


# ──────────── llm_client ────────────


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


class _FakeAsyncClient:
    def __init__(self, response):
        self._response = response
        self.captured: dict = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, json=None, headers=None):
        self.captured = {"url": url, "json": json, "headers": headers}
        return self._response


def _patch_httpx(monkeypatch, response_payload):
    response = _FakeResponse(response_payload)
    fake_client = _FakeAsyncClient(response)

    def factory(*args, **kwargs):
        return fake_client

    monkeypatch.setattr("app.services.ai_case.llm_client.httpx.AsyncClient", factory)
    return fake_client


def test_call_llm_openai_compatible(monkeypatch):
    payload = {
        "choices": [{"message": {"content": "hello"}}],
    }
    captured = _patch_httpx(monkeypatch, payload)

    request = LLMRequest(
        provider="deepseek",
        api_key="sk-xxx",
        model_name="deepseek-chat",
        prompt="hi",
        system_prompt="sys",
    )
    response = asyncio.run(call_llm(request))
    assert response.text == "hello"
    assert captured.captured["url"].endswith("/v1/chat/completions")
    assert captured.captured["headers"]["Authorization"] == "Bearer sk-xxx"
    body = captured.captured["json"]
    assert body["model"] == "deepseek-chat"
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][1]["content"] == "hi"


def test_call_llm_claude(monkeypatch):
    payload = {
        "content": [
            {"type": "text", "text": "claude says"},
            {"type": "text", "text": "!"},
        ]
    }
    captured = _patch_httpx(monkeypatch, payload)

    request = LLMRequest(
        provider="claude",
        api_key="sk-ant",
        model_name="claude-3-5-sonnet",
        prompt="hi",
        system_prompt="sys",
    )
    response = asyncio.run(call_llm(request))
    assert response.text == "claude says!"
    assert captured.captured["url"].endswith("/v1/messages")
    assert captured.captured["headers"]["x-api-key"] == "sk-ant"
    body = captured.captured["json"]
    assert body["model"] == "claude-3-5-sonnet"
    assert body["system"] == "sys"


def test_call_llm_invalid_provider():
    request = LLMRequest(provider="foo", api_key="x", model_name="m", prompt="p")
    with pytest.raises(ValueError):
        asyncio.run(call_llm(request))


def test_call_llm_openai_invalid_response(monkeypatch):
    _patch_httpx(monkeypatch, {"unexpected": True})
    request = LLMRequest(provider="openai", api_key="x", model_name="m", prompt="p")
    with pytest.raises(ValueError):
        asyncio.run(call_llm(request))


def test_call_llm_custom_endpoint(monkeypatch):
    payload = {"choices": [{"message": {"content": "x"}}]}
    captured = _patch_httpx(monkeypatch, payload)

    request = LLMRequest(
        provider="ollama",
        api_key="ignored",
        model_name="qwen2",
        prompt="p",
        endpoint="http://my-host:8000",
    )
    asyncio.run(call_llm(request))
    assert captured.captured["url"] == "http://my-host:8000/v1/chat/completions"


def test_call_llm_ollama_without_api_key_omits_authorization_header(monkeypatch):
    payload = {"choices": [{"message": {"content": "local response"}}]}
    captured = _patch_httpx(monkeypatch, payload)

    response = asyncio.run(
        call_llm(
            LLMRequest(
                provider="ollama",
                api_key="",
                model_name="qwen3",
                prompt="hello",
                endpoint="http://ollama:11434",
            )
        )
    )

    assert response.text == "local response"
    assert captured.captured["headers"] == {"Content-Type": "application/json"}


def test_call_llm_custom_v1_endpoint_does_not_duplicate_prefix(monkeypatch):
    payload = {"choices": [{"message": {"content": "x"}}]}
    captured = _patch_httpx(monkeypatch, payload)

    request = LLMRequest(
        provider="openai",
        api_key="token",
        model_name="local-model",
        prompt="p",
        endpoint="http://my-host:3000/v1",
    )
    asyncio.run(call_llm(request))
    assert captured.captured["url"] == "http://my-host:3000/v1/chat/completions"


def test_call_llm_openai_compatible_provider_requires_and_uses_custom_endpoint(monkeypatch):
    payload = {"choices": [{"message": {"content": "compatible"}}]}
    captured = _patch_httpx(monkeypatch, payload)

    request = LLMRequest(
        provider="openai_compatible",
        api_key="third-party-token",
        model_name="qwen2.5-vl",
        prompt="看图",
        endpoint="http://llm.example.test/v1",
    )
    response = asyncio.run(call_llm(request))

    assert response.text == "compatible"
    assert captured.captured["url"] == "http://llm.example.test/v1/chat/completions"
    assert captured.captured["headers"]["Authorization"] == "Bearer third-party-token"


class _FakeStreamResponse:
    def __init__(self, lines, headers=None):
        self._lines = list(lines)
        self.headers = headers or {"content-type": "text/event-stream; charset=utf-8"}

    def raise_for_status(self):
        return None

    async def aiter_lines(self):
        for line in self._lines:
            yield line

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


class _FakeStreamAsyncClient:
    def __init__(self, lines):
        self._lines = lines
        self.captured: dict = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    def stream(self, method, url, json=None, headers=None):
        self.captured = {"method": method, "url": url, "json": json, "headers": headers}
        return _FakeStreamResponse(self._lines)


def _patch_stream_httpx(monkeypatch, lines):
    fake_client = _FakeStreamAsyncClient(lines)
    monkeypatch.setattr("app.services.ai_case.llm_client.httpx.AsyncClient", lambda *a, **kw: fake_client)
    return fake_client


def test_stream_llm_events_openai_responses_streams_reasoning_and_tokens(monkeypatch):
    sse_lines = [
        "event: response.reasoning_summary_text.delta",
        'data: {"type": "response.reasoning_summary_text.delta", "delta": "step 1 "}',
        "event: response.reasoning_text.delta",
        'data: {"type": "response.reasoning_text.delta", "delta": "step 2"}',
        "event: response.output_text.delta",
        'data: {"type": "response.output_text.delta", "delta": "你好"}',
        "event: response.output_text.delta",
        'data: {"type": "response.output_text.delta", "delta": "，世界"}',
        'data: {"type": "response.completed", "response": {"output": []}}',
    ]
    captured = _patch_stream_httpx(monkeypatch, sse_lines)
    req = LLMRequest(
        provider="openai_responses",
        api_key="sk-resp",
        model_name="deepseek-v4.1-flash",
        prompt="hello",
        system_prompt="sys",
        endpoint="http://127.0.0.1:7864/v1",
    )

    async def _collect():
        events = [item async for item in stream_llm_events(req)]
        tokens = [tok async for tok in stream_llm(req)]
        return events, tokens

    events, tokens = asyncio.run(_collect())
    assert captured.captured["url"] == "http://127.0.0.1:7864/v1/responses"
    assert captured.captured["json"]["stream"] is True
    assert events == [
        ("reasoning", "step 1 "),
        ("reasoning", "step 2"),
        ("token", "你好"),
        ("token", "，世界"),
    ]
    assert tokens == ["你好", "，世界"]


def test_stream_llm_events_claude_streams_thinking_and_text(monkeypatch):
    sse_lines = [
        'data: {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "hmm"}}',
        'data: {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "answer "}}',
        'data: {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "ok"}}',
        'data: {"type": "message_stop"}',
    ]
    captured = _patch_stream_httpx(monkeypatch, sse_lines)
    req = LLMRequest(provider="claude", api_key="sk-ant", model_name="claude-sonnet", prompt="hi")

    async def _run():
        return [item async for item in stream_llm_events(req)]

    events = asyncio.run(_run())
    assert captured.captured["url"].endswith("/v1/messages")
    assert captured.captured["json"]["stream"] is True
    assert events == [("reasoning", "hmm"), ("token", "answer "), ("token", "ok")]
