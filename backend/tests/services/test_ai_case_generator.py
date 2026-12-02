"""AI 用例生成服务的供应商密钥边界回归。"""

import asyncio
from types import SimpleNamespace

from app.schemas.ai_case import AICaseDraft
from app.services.ai_case import generator


def test_generate_case_drafts_allows_keyless_ollama(monkeypatch):
    config = SimpleNamespace(
        enabled=True,
        api_key_encrypted="",
        provider="ollama",
        model_name="qwen3",
        endpoint="http://ollama:11434",
        default_params={},
    )
    captured = {}

    async def allow_quota(**_kwargs):
        return True

    async def fake_call(request):
        captured["request"] = request
        return SimpleNamespace(text='[{"name":"本地登录用例","steps":[{"action":"请求登录接口"}]}]')

    monkeypatch.setattr(generator, "check_and_incr_daily_limit", allow_quota)
    monkeypatch.setattr(generator, "call_llm", fake_call)

    result = asyncio.run(
        generator.generate_case_drafts(
            config=config,
            endpoints=[{"method": "POST", "path": "/login"}],
            user_requirement="生成本地登录用例",
            case_type="api",
            priority="P1",
            case_level="core",
            max_cases=1,
        )
    )

    assert result.drafts[0]["name"] == "本地登录用例"
    assert captured["request"].api_key == ""


def test_generate_case_drafts_keeps_keyless_non_ollama_rejected(monkeypatch):
    config = SimpleNamespace(
        enabled=True,
        api_key_encrypted="",
        provider="openai",
        model_name="gpt-test",
        endpoint="https://llm.example.test/v1",
        default_params={},
    )

    async def allow_quota(**_kwargs):
        return True

    monkeypatch.setattr(generator, "check_and_incr_daily_limit", allow_quota)

    try:
        asyncio.run(
            generator.generate_case_drafts(
                config=config,
                endpoints=[],
                user_requirement="生成用例",
                case_type="api",
                priority="P1",
                case_level="core",
                max_cases=1,
            )
        )
    except ValueError as exc:
        assert "API Key 解密失败" in str(exc)
    else:
        raise AssertionError("expected malformed non-Ollama configuration to remain rejected")


def test_coerce_draft_serializes_structured_step_and_metadata_fields():
    raw_item = {
        "name": "正常登录",
        "summary": {"brief": "登录"},
        "description": ["step1", "step2"],
        "tags": ["smoke", 123, {"k": "v"}],
        "preconditions": "已注册账号",
        "postconditions": [{"cleanup": True}],
        "config": "invalid_not_dict",
        "steps": [
            {
                "action": "POST /api/v1/login",
                "test_data": {"username": "{{username}}", "password": "{{password}}"},
                "expected_result": {"code": 200, "ok": True},
                "is_key_step": True,
                "remarks": 42,
            },
            {
                "action": "GET /api/v1/profile",
                "test_data": {},
                "expected_result": None,
                "remarks": None,
            },
        ],
    }

    coerced = generator._coerce_draft(
        raw_item,
        default_case_type="api",
        default_priority="P2",
        default_case_level="regression",
    )
    validated = AICaseDraft.model_validate(coerced)

    assert validated.summary == '{"brief": "登录"}'
    assert validated.description == '["step1", "step2"]'
    assert validated.tags == ["smoke", "123", '{"k": "v"}']
    assert validated.preconditions == ["已注册账号"]
    assert validated.postconditions == ['{"cleanup": true}']
    assert validated.config == {}
    assert validated.steps[0].test_data == '{"username": "{{username}}", "password": "{{password}}"}'
    assert validated.steps[0].expected_result == '{"code": 200, "ok": true}'
    assert validated.steps[0].remarks == "42"
    assert validated.steps[1].test_data == "{}"
    assert validated.steps[1].expected_result is None
    assert validated.steps[1].remarks is None
