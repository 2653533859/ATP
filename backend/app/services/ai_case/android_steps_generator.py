"""Offline natural-language to Android lowcode steps generator."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.models.ai_llm_config import AILLMConfig
from app.schemas.ai_case import AIAndroidStepDraft, AIAndroidStepsGenerateIn, AIAndroidStepsGenerateOut
from app.services.ai_case.llm_client import LLMRequest, call_llm
from app.services.ai_case.prompts import parse_llm_json_array
from app.services.ai_governance import (
    check_and_incr_daily_limit,
    fallback_enabled,
    llm_extra_params_from_values,
    redact_llm_text,
)
from app.services.android_agent.strict_replay import (
    STRICT_ACTIONS,
    STRICT_PASSTHROUGH_ACTIONS,
    StrictStepError,
    validate_strict_step,
)
from app.services.sensitive_data_redactor import mask_pii_text

logger = logging.getLogger(__name__)

_ALLOWED_ANDROID_ACTIONS = frozenset(
    {
        "click",
        "long_click",
        "swipe",
        "input",
        "press_key",
        "start_app",
        "stop_app",
        "assert_text",
        "assert_element",
        "wait",
        "wait_until",
        "screenshot",
        "rotate",
        "background",
        "foreground",
        "extract_by_ocr",
    }
)


def _normalize_generated_step(raw: Any, index: int) -> AIAndroidStepDraft | None:
    if not isinstance(raw, dict):
        return None
    action = str(raw.get("action") or "").strip().lower()
    if action not in _ALLOWED_ANDROID_ACTIONS:
        return None
    params = raw.get("params")
    if not isinstance(params, dict):
        params = {}
    params = dict(params)

    # Normalize common LLM variants to ATP android_lowcode_executor contract
    if action == "wait" and "seconds" in params and "ms" not in params:
        try:
            params["ms"] = max(100, int(float(params.pop("seconds")) * 1000))
        except (TypeError, ValueError):
            params["ms"] = 1000
    if action in {"start_app", "stop_app", "foreground"} and "app_key" in params and "package" not in params:
        params["package"] = str(params.pop("app_key") or "").strip()
    if action == "swipe" and not params.get("direction") and not all(k in params for k in ("x1", "y1", "x2", "y2")):
        params["direction"] = "up"

    name = str(raw.get("name") or raw.get("description") or "").strip() or f"{action}_{index}"
    strategy = str(raw.get("error_strategy") or "abort").strip().lower()
    if strategy not in {"abort", "continue", "ignore"}:
        strategy = "abort"
    try:
        retry_count = min(3, max(0, int(raw.get("retry_count") or 0)))
    except (TypeError, ValueError):
        retry_count = 0

    return AIAndroidStepDraft(
        action=action,
        name=name[:120],
        params=params,
        error_strategy=strategy,  # type: ignore[arg-type]
        retry_count=retry_count,
    )


def _heuristic_steps_from_prompt(prompt: str, app_package: str | None) -> tuple[list[AIAndroidStepDraft], list[str]]:
    """Deterministic fallback parser when LLM is not configured or unavailable."""
    clauses = [
        part.strip()
        for part in re.split(r"[，,。;\n]+|然后|接着|之后|(?<![\u4e00-\u9fffA-Za-z0-9])再(?![次试说来生见])", prompt)
        if part.strip()
    ]
    steps: list[AIAndroidStepDraft] = []
    warnings: list[str] = []

    for clause in clauses:
        if any(kw in clause for kw in ("启动", "打开应用", "打开app", "launch", "open")):
            pkg = (app_package or "").strip()
            steps.append(
                AIAndroidStepDraft(
                    action="start_app",
                    name=clause[:40],
                    params={"package": pkg, "activity": ""},
                )
            )
            if not pkg:
                warnings.append("启动应用步骤缺少默认包名，保存前请补充 package")
        elif any(kw in clause for kw in ("输入", "填写", "键入")):
            text_match = re.search(r"[\"“']([^\"”']+)[\"”']", clause)
            val = text_match.group(1) if text_match else ""
            steps.append(
                AIAndroidStepDraft(
                    action="input",
                    name=clause[:40],
                    params={"text": val, "targetText": "", "resourceId": "", "clear": False},
                )
            )
        elif any(kw in clause for kw in ("断言", "验证", "检查", "包含", "出现")):
            text_match = re.search(r"[\"“']([^\"”']+)[\"”']", clause)
            expected = (
                text_match.group(1) if text_match else re.sub(r"^(?:断言|验证|检查)(?:出现|包含)?", "", clause).strip()
            )
            steps.append(
                AIAndroidStepDraft(
                    action="assert_text",
                    name=f"断言文本 {expected or clause[:20]}",
                    params={"text": expected or clause[:30]},
                )
            )
        elif any(kw in clause for kw in ("上滑", "下滑", "左滑", "右滑", "滑动")):
            direction = "up"
            if "下滑" in clause:
                direction = "down"
            elif "左滑" in clause:
                direction = "left"
            elif "右滑" in clause:
                direction = "right"
            steps.append(
                AIAndroidStepDraft(
                    action="swipe",
                    name=clause[:40],
                    params={"direction": direction},
                )
            )
        elif any(kw in clause for kw in ("返回", "back")):
            steps.append(AIAndroidStepDraft(action="press_key", name="返回键", params={"key": "BACK"}))
        elif any(kw in clause for kw in ("等待", "停顿", "sleep")):
            sec_match = re.search(r"(\d+)", clause)
            ms = int(sec_match.group(1)) * 1000 if sec_match else 2000
            steps.append(AIAndroidStepDraft(action="wait", name=clause[:40], params={"ms": ms}))
        elif any(kw in clause for kw in ("点击", "按下", "进入", "选择", "登录", "提交")):
            text_match = re.search(r"[\"“']([^\"”']+)[\"”']", clause)
            btn = text_match.group(1) if text_match else re.sub(r"^(?:点击|按下|进入|选择)", "", clause).strip()
            steps.append(
                AIAndroidStepDraft(
                    action="click",
                    name=f"点击 {btn or clause[:20]}",
                    params={"text": btn or clause[:20], "resourceId": "", "contentDesc": ""},
                )
            )

    if not steps:
        steps.append(
            AIAndroidStepDraft(
                action="click",
                name="待完善步骤",
                params={"text": prompt.strip()[:30], "resourceId": "", "contentDesc": ""},
            )
        )
        warnings.append("规则降级仅提取了占位步骤，建议补充具体控件定位属性")
    return steps, warnings


def _apply_strict_replay_filter(steps: list[AIAndroidStepDraft], *, strict_replay: bool) -> list[str]:
    if not strict_replay:
        return []
    warnings: list[str] = []
    for idx, step in enumerate(steps, start=1):
        params = step.params or {}
        try:
            validate_strict_step(step.action, params)
        except StrictStepError as exc:
            warnings.append(f"严格回放提示：步骤 #{idx} ({step.name}) {exc}")
    return warnings


async def generate_android_lowcode_steps(
    body: AIAndroidStepsGenerateIn,
    config: AILLMConfig | None,
    api_key: str,
) -> AIAndroidStepsGenerateOut:
    """Convert natural language test description into validated ATP Android lowcode steps."""
    safe_prompt = redact_llm_text(mask_pii_text(body.prompt), limit=2000, preserve_newlines=True)
    safe_pkg = redact_llm_text(mask_pii_text(body.app_package), limit=256) if body.app_package else None
    warnings: list[str] = []
    config_active = bool(config and getattr(config, "enabled", True) and (config.model_name or "").strip())
    allow_fallback = fallback_enabled(config)

    if (not config_active or config is None) and config is not None and not allow_fallback:
        raise ValueError("AI 大模型未就绪且当前配置已禁用规则降级")

    if config_active and config is not None:
        if not await check_and_incr_daily_limit(config=config, capability="android_steps_generation"):
            if not allow_fallback:
                raise ValueError("Android 步骤生成已达今日调用上限")
            warnings.append("Android 步骤生成已达今日配额上限，已自动降级为规则拆解步骤")
        else:
            allowed_actions = (
                "|".join(sorted(STRICT_ACTIONS | STRICT_PASSTHROUGH_ACTIONS))
                if body.strict_replay
                else "click|long_click|swipe|input|press_key|start_app|stop_app|assert_text|assert_element|wait|wait_until|screenshot"
            )
            strict_hint = (
                "已启用严格回放：仅允许使用上述严格动作，click/assert_element/wait_until 必须提供 resourceId/text/className/contentDesc 定位器，"
                "input 必须提供 resourceId，assert_text 必须提供 text，禁止纯坐标与不支持的动作。"
                if body.strict_replay
                else "优先用 text / resourceId / contentDesc 定位，严禁输出硬编码敏感密码。"
            )
            system_prompt = (
                "你是 ATP Android UI 低代码自动化步骤生成助手。\n"
                "请将用户自然语言测试描述拆解为合法的 JSON 数组，每个元素格式严格如下：\n"
                f'{{"action": "{allowed_actions}", '
                '"name": "简短中文步骤名", "params": {...}, "error_strategy": "abort"}\n'
                f"可用包名参考: {safe_pkg or '未指定'}\n"
                f"只输出纯 JSON 数组，不要包裹说明文字；{strict_hint}"
            )
            try:
                resp = await call_llm(
                    LLMRequest(
                        provider=config.provider,
                        api_key=api_key,
                        model_name=config.model_name,
                        endpoint=config.endpoint,
                        system_prompt=system_prompt,
                        prompt=safe_prompt,
                        temperature=0.2,
                        max_tokens=2048,
                        timeout_seconds=45.0,
                        extra_params=llm_extra_params_from_values(getattr(config, "default_params", None)),
                    )
                )
                parsed = parse_llm_json_array(resp.text or "")
                normalized = [
                    step
                    for idx, item in enumerate(parsed, start=1)
                    if (step := _normalize_generated_step(item, idx)) is not None
                ]
                if len(normalized) < len(parsed):
                    warnings.append(f"已过滤 {len(parsed) - len(normalized)} 个不符合契约的步骤")
                if normalized:
                    strict_warnings = _apply_strict_replay_filter(normalized, strict_replay=body.strict_replay)
                    return AIAndroidStepsGenerateOut(
                        project_id=body.project_id,
                        steps=normalized,
                        source="llm",
                        warnings=[*warnings, *strict_warnings],
                    )
                if not allow_fallback:
                    raise ValueError("大模型未返回有效的 Android 步骤，且当前配置已禁用降级")
            except ValueError:
                raise
            except Exception as exc:
                if not allow_fallback:
                    raise ValueError(f"大模型调用失败: {exc}") from exc
                logger.warning("LLM android steps generation failed, falling back to heuristic: %s", exc)
                warnings.append("大模型调用未就绪，已自动降级为规则拆解步骤")

    steps, fallback_warnings = _heuristic_steps_from_prompt(safe_prompt, safe_pkg)
    strict_warnings = _apply_strict_replay_filter(steps, strict_replay=body.strict_replay)
    return AIAndroidStepsGenerateOut(
        project_id=body.project_id,
        steps=steps,
        source="heuristic",
        warnings=[*warnings, *fallback_warnings, *strict_warnings],
    )
