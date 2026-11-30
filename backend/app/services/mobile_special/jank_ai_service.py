"""Evidence-bounded AI jank diagnosis with TTL caching and heuristic fallback."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import logging
import time
from typing import Any

from app.models.ai_llm_config import AILLMConfig
from app.services.ai_case.llm_client import LLMRequest, call_llm
from app.services.ai_governance import (
    check_and_incr_daily_limit,
    fallback_enabled,
    llm_extra_params_from_values,
    redact_llm_text,
)
from app.services.sensitive_data_redactor import mask_pii_text

logger = logging.getLogger(__name__)

JANK_AI_CACHE_MAXSIZE = 100
JANK_AI_CACHE_TTL_SEC = 3600


class _TtlCache:
    def __init__(self, maxsize: int, ttl: int) -> None:
        self.maxsize = max(1, int(maxsize))
        self.ttl = max(1, int(ttl))
        self._store: OrderedDict[str, tuple[tuple[str, str], float]] = OrderedDict()

    def get(self, key: str) -> tuple[str, str] | None:
        now = time.time()
        expired = [k for k, (_, exp) in self._store.items() if exp <= now]
        for k in expired:
            self._store.pop(k, None)
        entry = self._store.get(key)
        if not entry:
            return None
        val, exp = entry
        if exp <= now:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return val

    def set(self, key: str, value: str, *, source: str = "heuristic") -> None:
        now = time.time()
        self._store[key] = ((value, source), now + self.ttl)
        self._store.move_to_end(key)
        while len(self._store) > self.maxsize:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()


_jank_ai_cache = _TtlCache(maxsize=JANK_AI_CACHE_MAXSIZE, ttl=JANK_AI_CACHE_TTL_SEC)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return default if val is None else float(val)
    except (TypeError, ValueError):
        return default


def build_experience_severity_hint(analysis: dict[str, Any]) -> dict[str, Any]:
    """Classify subjective jank severity so LLM summaries never overstate localized micro-jank."""
    frame_stats = analysis.get("frame_stats") or {}
    jank_rate = _safe_float(frame_stats.get("jank_rate"))
    effective_fps = _safe_float(frame_stats.get("effective_fps"))
    max_frame_ms = _safe_float(frame_stats.get("max_frame_ms"))
    if jank_rate >= 15.0 or (0 < effective_fps < 42.0) or max_frame_ms >= 200.0:
        level = "明显卡顿"
    elif jank_rate >= 4.0 or (0 < effective_fps < 52.0) or max_frame_ms >= 80.0:
        level = "局部可感知波动"
    else:
        level = "轻微波动"
    return {
        "level": level,
        "jank_rate": jank_rate,
        "effective_fps": effective_fps,
        "max_frame_ms": max_frame_ms,
    }


def _heuristic_jank_markdown(package_name: str, analysis: dict[str, Any], hint: dict[str, Any]) -> str:
    frame_stats = analysis.get("frame_stats") or {}
    causes = analysis.get("suspected_causes") or []
    threads = analysis.get("top_busy_threads") or []
    slices = analysis.get("hot_slices") or []

    fps = _safe_float(frame_stats.get("effective_fps"))
    jank_rate = _safe_float(frame_stats.get("jank_rate"))
    jank_frames = int(frame_stats.get("jank_frames") or 0)
    cause_lines = [f"- **{c.get('title')}**：{c.get('evidence')}" for c in causes[:3]] or [
        "- 证据有限，未观测到显著热点切片。"
    ]
    secondary = [
        f"- 线程 `{t.get('thread_name')}` 累计运行 {_safe_float(t.get('running_ms')):.1f}ms" for t in threads[1:3]
    ] or (
        [f"- 热点切片 `{s.get('slice_name')}` 耗时 {_safe_float(s.get('total_ms')):.1f}ms" for s in slices[1:3]]
        if len(slices) > 1
        else ["- 暂无明显次要怀疑点。"]
    )
    return "\n".join(
        [
            "### 现象摘要",
            f"应用 `{package_name}` 体验评级为 **{hint['level']}**（有效帧率约 {fps:.1f} FPS，掉帧数 {jank_frames}，掉帧率 {jank_rate:.2f}%）。",
            "",
            "### 最可能原因",
            *cause_lines,
            "",
            "### 次要怀疑点",
            *secondary,
            "",
            "### 排查建议",
            "1. 检查主线程（UI Thread）长耗时切片，将重计算与同步 I/O 下沉至后台线程。",
            "2. 核对 RenderThread 过长帧是否由大图解码、过度绘制或高频布局重绘触发。",
            "3. 若当前为 GfxInfo 采样降级模式，建议在 Android 12+ 设备启用 Perfetto 抓包以获取 FrameTimeline 细粒度证据。",
        ]
    )


def _build_cache_key(
    package_name: str,
    device_info: str,
    analysis_payload: dict[str, Any],
    config: AILLMConfig | None,
) -> str:
    enabled = bool(getattr(config, "enabled", True)) if config else False
    model = (getattr(config, "model_name", "") or "").strip() if (config and enabled) else "heuristic"
    provider = (getattr(config, "provider", "") or "").strip() if (config and enabled) else ""
    endpoint = (getattr(config, "endpoint", "") or "").strip() if (config and enabled) else ""
    extra_params = (
        llm_extra_params_from_values(getattr(config, "default_params", None)) if (config and enabled) else None
    )
    raw = json.dumps(
        {
            "pkg": package_name,
            "dev": device_info,
            "provider": provider,
            "endpoint": endpoint,
            "model": model,
            "extra_params": extra_params,
            "analysis": analysis_payload,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def generate_jank_ai_summary(
    *,
    package_name: str,
    device_info: str,
    analysis_payload: dict[str, Any],
    config: AILLMConfig | None,
    api_key: str,
) -> dict[str, Any]:
    """Generate structured Markdown jank diagnosis backed by Perfetto/gfxinfo evidence."""
    analysis = (analysis_payload.get("analysis") or {}) if isinstance(analysis_payload, dict) else {}
    hint = build_experience_severity_hint(analysis)
    safe_pkg = redact_llm_text(mask_pii_text(package_name), limit=128)
    safe_device = redact_llm_text(mask_pii_text(device_info), limit=128)
    config_active = bool(config and getattr(config, "enabled", True) and (config.model_name or "").strip())
    allow_fallback = fallback_enabled(config)
    cache_key = _build_cache_key(safe_pkg, safe_device, analysis, config)
    cached_entry = _jank_ai_cache.get(cache_key)
    if cached_entry:
        cached_md, cached_source = cached_entry
        return {
            "summary": cached_md,
            "source": cached_source,
            "cached": True,
            "severity_hint": hint,
        }

    if not config_active or config is None:
        if config is not None and not allow_fallback:
            raise ValueError("AI 大模型未就绪且当前配置已禁用启发式降级")
        summary = _heuristic_jank_markdown(safe_pkg, analysis, hint)
        _jank_ai_cache.set(cache_key, summary, source="heuristic")
        return {"summary": summary, "source": "heuristic", "cached": False, "severity_hint": hint}

    if not await check_and_incr_daily_limit(config=config, capability="jank_ai_summary"):
        if not allow_fallback:
            raise ValueError("卡顿 AI 诊断已达今日调用上限")
        summary = _heuristic_jank_markdown(safe_pkg, analysis, hint)
        return {"summary": summary, "source": "heuristic", "cached": False, "severity_hint": hint}

    system_prompt = (
        f"你是一位资深 Android 性能优化专家。\n"
        f"应用包名: {safe_pkg}\n设备信息: {safe_device}\n"
        "请严格依据提供的 JSON 指标输出简洁 Markdown 结论，不要臆造不存在的证据；"
        f"当前 experience_severity_hint 为「{hint['level']}」，如果只是轻微波动/局部波动，不要夸大为严重卡顿。\n"
        "严格输出以下四节：### 现象摘要 / ### 最可能原因 / ### 次要怀疑点 / ### 排查建议"
    )
    scrubbed_analysis = redact_llm_text(
        mask_pii_text(json.dumps({"experience_severity_hint": hint, **analysis}, ensure_ascii=False)),
        limit=6000,
        preserve_newlines=True,
    )
    try:
        resp = await call_llm(
            LLMRequest(
                provider=config.provider,
                api_key=api_key,
                model_name=config.model_name,
                endpoint=config.endpoint,
                system_prompt=system_prompt,
                prompt=scrubbed_analysis,
                temperature=0.2,
                max_tokens=1200,
                timeout_seconds=45.0,
                extra_params=llm_extra_params_from_values(getattr(config, "default_params", None)),
            )
        )
        raw_text = (resp.text or "").strip()
        if raw_text:
            safe_out = redact_llm_text(mask_pii_text(raw_text), limit=8000, preserve_newlines=True)
            _jank_ai_cache.set(cache_key, safe_out, source="llm")
            return {"summary": safe_out, "source": "llm", "cached": False, "severity_hint": hint}
        if not allow_fallback:
            raise ValueError("卡顿 AI 诊断返回空响应，且当前配置已禁用降级")
    except ValueError:
        raise
    except Exception as exc:
        if not allow_fallback:
            raise ValueError(f"卡顿 AI 诊断调用失败: {exc}") from exc
        logger.warning("Jank AI summary LLM call failed, falling back to heuristic: %s", exc)

    summary = _heuristic_jank_markdown(safe_pkg, analysis, hint)
    return {"summary": summary, "source": "heuristic", "cached": False, "severity_hint": hint}
