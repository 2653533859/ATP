"""Environment-level API automatic login & encrypted auth cache service."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.encryption import decrypt, encrypt
from app.core.url_security import validate_public_http_url
from app.models.case import TestCase
from app.models.environment import Environment
from app.models.project import Module
from app.services.url_resolver import resolve_relative_url

_TEMPLATE_RE = re.compile(r"\{\{(\w+)\}\}")
_SENSITIVE_KEY_RE = re.compile(r"(?i)(password|passwd|pwd|secret|token|authorization|api[_-]?key|cookie|credential)")
MASK_SENTINEL = "******"


def _is_template_only(value: Any) -> bool:
    return isinstance(value, str) and value.strip().startswith("{{") and value.strip().endswith("}}")


def _mask_dict_recursive(node: Any) -> Any:
    if isinstance(node, dict):
        masked: dict[str, Any] = {}
        for k, v in node.items():
            key_str = str(k)
            if isinstance(v, (dict, list)):
                masked[key_str] = _mask_dict_recursive(v)
            elif _SENSITIVE_KEY_RE.search(key_str) and v is not None and str(v) != "" and not _is_template_only(v):
                masked[key_str] = MASK_SENTINEL
            else:
                masked[key_str] = v
        return masked
    if isinstance(node, list):
        return [_mask_dict_recursive(item) for item in node]
    return node


def _merge_masked_dict_recursive(incoming: Any, existing: Any) -> Any:
    if isinstance(incoming, dict):
        old_dict = existing if isinstance(existing, dict) else {}
        merged: dict[str, Any] = {}
        for k, v in incoming.items():
            key_str = str(k)
            old_val = old_dict.get(key_str)
            if isinstance(v, (dict, list)):
                merged[key_str] = _merge_masked_dict_recursive(v, old_val)
            elif _SENSITIVE_KEY_RE.search(key_str) and v == MASK_SENTINEL and old_val is not None:
                merged[key_str] = old_val
            else:
                merged[key_str] = v
        return merged
    if isinstance(incoming, list):
        old_list = existing if isinstance(existing, list) else []
        return [
            _merge_masked_dict_recursive(item, old_list[idx] if idx < len(old_list) else None)
            for idx, item in enumerate(incoming)
        ]
    return incoming


def mask_auth_config(cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a copy of ``auth_config`` with sensitive request credentials masked."""
    if cfg is None or not isinstance(cfg, dict):
        return cfg
    cloned = deepcopy(cfg)
    for section in ("body", "headers", "params"):
        if section in cloned and cloned[section] is not None:
            cloned[section] = _mask_dict_recursive(cloned[section])
    return cloned


def merge_masked_auth_config(incoming: dict[str, Any] | None, existing: dict[str, Any] | None) -> dict[str, Any] | None:
    """Preserve previously saved sensitive values when incoming update carries ``MASK_SENTINEL``."""
    if incoming is None or not isinstance(incoming, dict):
        return incoming
    if not existing or not isinstance(existing, dict):
        return deepcopy(incoming)
    cloned = deepcopy(incoming)
    for section in ("body", "headers", "params"):
        if section in cloned and cloned[section] is not None:
            cloned[section] = _merge_masked_dict_recursive(cloned[section], existing.get(section))
    return cloned


@dataclass
class EnvAuthContext:
    """Resolved runtime auth artifacts to inject into API preview or run contexts."""

    variables: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    from_cache: bool = False
    status_code: int | None = None
    expires_at: str | None = None


def _render_text(template: Any, variables: dict[str, Any]) -> str:
    text = str(template if template is not None else "")
    if not text or "{{" not in text:
        return text
    return _TEMPLATE_RE.sub(lambda match: str(variables.get(match.group(1), match.group(0))), text)


def _render_obj(value: Any, variables: dict[str, Any]) -> Any:
    if isinstance(value, str):
        return _render_text(value, variables)
    if isinstance(value, dict):
        return {str(k): _render_obj(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [_render_obj(item, variables) for item in value]
    return value


def _validate_target_url(url: str) -> str:
    if not settings.ATP_LOCAL_MODE:
        return validate_public_http_url(url)
    normalized = url.strip()
    parsed = urlsplit(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("登录地址必须是 http 或 https URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("登录地址不能包含内嵌用户名或密码")
    return normalized


def _parse_cached_payload(env: Environment) -> dict[str, Any] | None:
    raw = getattr(env, "auth_cache_encrypted", None)
    if not raw:
        return None
    try:
        plain = decrypt(raw)
        parsed = json.loads(plain)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def get_auth_cache_status(env: Environment) -> dict[str, Any]:
    """Return masked metadata describing cached environment login state."""
    payload = _parse_cached_payload(env)
    updated_at_dt = getattr(env, "auth_cache_updated_at", None)
    updated_iso = updated_at_dt.isoformat() if isinstance(updated_at_dt, datetime) else None
    if payload is None:
        return {
            "has_cache": False,
            "updated_at": updated_iso,
            "expires_at": None,
            "expired": True,
            "variable_keys": [],
            "cookie_names": [],
            "header_names": [],
        }

    expires_at_str = str(payload.get("expires_at") or "") or None
    expired = False
    if expires_at_str:
        try:
            exp_dt = datetime.fromisoformat(expires_at_str)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            expired = datetime.now(timezone.utc) >= exp_dt
        except ValueError:
            expired = True
    else:
        expired = True

    raw_vars = payload.get("variables")
    raw_cookies = payload.get("cookies")
    raw_headers = payload.get("headers")
    variables: dict[str, Any] = raw_vars if isinstance(raw_vars, dict) else {}
    cookies: dict[str, Any] = raw_cookies if isinstance(raw_cookies, dict) else {}
    headers: dict[str, Any] = raw_headers if isinstance(raw_headers, dict) else {}
    return {
        "has_cache": True,
        "updated_at": payload.get("fetched_at") or updated_iso,
        "expires_at": expires_at_str,
        "expired": expired,
        "variable_keys": sorted(str(k) for k in variables.keys()),
        "cookie_names": sorted(str(k) for k in cookies.keys()),
        "header_names": sorted(str(k) for k in headers.keys()),
    }


def _bounded_int(value: Any, default: int, *, minimum: int, maximum: int) -> int:
    try:
        if isinstance(value, bool):
            return default
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


async def _execute_login_step(
    client: httpx.AsyncClient,
    step: dict[str, Any],
    context: dict[str, Any],
    base_url: str | None,
    cookie_jar: dict[str, str],
    timeout_sec: float,
) -> int:
    from app.worker.executors.api_executor import _extract_value

    raw_url = _render_text(step.get("url") or "", context)
    resolved_url = resolve_relative_url(raw_url, base_url)
    validated_url = await asyncio.to_thread(_validate_target_url, resolved_url)

    method = str(step.get("method") or "POST").strip().upper()
    headers = {str(k): _render_text(v, context) for k, v in dict(step.get("headers") or {}).items()}
    params = {str(k): _render_text(v, context) for k, v in dict(step.get("params") or {}).items()}
    req_cookies = {
        **cookie_jar,
        **{str(k): _render_text(v, context) for k, v in dict(step.get("cookies") or {}).items()},
    }

    body_type = str(step.get("body_type") or "none").strip().lower()
    raw_body = _render_obj(step.get("body"), context)
    req_kwargs: dict[str, Any] = {"headers": headers, "params": params, "cookies": req_cookies}
    if body_type == "json" and raw_body is not None:
        if isinstance(raw_body, str) and raw_body.strip():
            req_kwargs["json"] = json.loads(raw_body)
        elif not isinstance(raw_body, str):
            req_kwargs["json"] = raw_body
    elif body_type == "form" and isinstance(raw_body, dict):
        req_kwargs["data"] = {str(k): str(v) for k, v in raw_body.items()}
    elif body_type in {"raw", "xml"} and raw_body is not None:
        req_kwargs["content"] = raw_body if isinstance(raw_body, str) else json.dumps(raw_body, ensure_ascii=False)

    resp = await client.request(method, validated_url, timeout=timeout_sec, **req_kwargs)
    if resp.status_code >= 400:
        raise ValueError(f"环境自动登录请求返回 HTTP {resp.status_code}")

    for cname, cval in resp.cookies.items():
        cookie_jar[str(cname)] = str(cval)

    resp_json: Any = None
    try:
        resp_json = resp.json()
    except Exception:
        resp_json = resp.text

    for extraction in step.get("extractions") or []:
        if not isinstance(extraction, dict):
            continue
        var_name = str(extraction.get("variable") or "").strip()
        expression = str(extraction.get("expression") or "").strip()
        ext_type = str(extraction.get("type") or "jsonpath").strip().lower()
        if not var_name or not expression:
            continue
        extracted = _extract_value(resp_json, expression, ext_type)
        if extracted is not None:
            context[var_name] = str(extracted)
    return int(resp.status_code)


async def clear_environment_auth_cache(db: AsyncSession, env: Environment) -> None:
    """Clear encrypted login cache fields on ``env`` and commit."""
    env.auth_cache_encrypted = None
    env.auth_cache_updated_at = None
    if callable(getattr(db, "commit", None)):
        await db.commit()
    if callable(getattr(db, "refresh", None)):
        await db.refresh(env)


async def resolve_environment_auth_context(
    db: AsyncSession,
    env: Environment,
    base_vars: dict[str, str],
    *,
    force_refresh: bool = False,
) -> EnvAuthContext:
    """Resolve (from valid encrypted cache or live login request) auto-auth variables/headers/cookies."""
    cfg = dict(getattr(env, "auth_config", None) or {})
    if not cfg.get("enabled"):
        return EnvAuthContext()

    if not force_refresh:
        cached = _parse_cached_payload(env)
        status = get_auth_cache_status(env)
        if cached and status["has_cache"] and not status["expired"]:
            return EnvAuthContext(
                variables={str(k): str(v) for k, v in dict(cached.get("variables") or {}).items()},
                headers={str(k): str(v) for k, v in dict(cached.get("headers") or {}).items()},
                cookies={str(k): str(v) for k, v in dict(cached.get("cookies") or {}).items()},
                from_cache=True,
                status_code=cached.get("status_code"),
                expires_at=status.get("expires_at"),
            )

    runtime_ctx: dict[str, Any] = {str(k): v for k, v in base_vars.items()}
    env_base_url = (
        str(getattr(env, "base_url", None) or runtime_ctx.get("base_url") or runtime_ctx.get("BASE_URL") or "")
        .strip()
        .rstrip("/")
        or None
    )
    if env_base_url:
        runtime_ctx.setdefault("base_url", env_base_url)

    mode = str(cfg.get("mode") or "http").strip().lower()
    timeout_sec = float(_bounded_int(cfg.get("cache_timeout", cfg.get("timeout", 15)), 15, minimum=1, maximum=60))
    ttl_seconds = _bounded_int(cfg.get("cache_ttl_seconds", 1800), 1800, minimum=30, maximum=86400)
    persist_cookies = bool(cfg.get("persist_cookies", True))

    steps_to_run: list[dict[str, Any]] = []
    if mode == "case":
        login_case_id = cfg.get("login_case_id")
        if not login_case_id:
            raise ValueError("环境自动登录已启用用例模式，但未选择登录用例")
        login_case = await db.get(TestCase, int(login_case_id))
        if login_case is None:
            raise ValueError("绑定的环境登录用例不存在")
        mod = await db.get(Module, login_case.module_id) if getattr(login_case, "module_id", None) else None
        if mod is not None and mod.project_id != env.project_id:
            raise ValueError("绑定的登录用例不属于当前项目")
        case_cfg = dict(getattr(login_case, "config", None) or {})
        raw_steps = case_cfg.get("steps") if isinstance(case_cfg.get("steps"), list) else []
        if not raw_steps and case_cfg.get("url"):
            raw_steps = [case_cfg]
        if not raw_steps:
            raise ValueError("绑定的登录用例缺少可执行的 HTTP 请求步骤")
        steps_to_run = [dict(s) for s in raw_steps if isinstance(s, dict)]
    else:
        login_url = str(cfg.get("url") or "").strip()
        if not login_url:
            raise ValueError("请先填写环境自动登录接口 URL")
        steps_to_run = [
            {
                "method": cfg.get("method") or "POST",
                "url": login_url,
                "headers": dict(cfg.get("headers") or {}),
                "params": dict(cfg.get("params") or {}),
                "body_type": cfg.get("body_type") or "json",
                "body": cfg.get("body"),
                "extractions": list(cfg.get("extractions") or []),
            }
        ]

    before_keys = set(runtime_ctx.keys())
    before_values = {k: str(runtime_ctx[k]) for k in before_keys}
    cookie_jar: dict[str, str] = {}
    last_status: int | None = None

    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout_sec) as client:
        for step in steps_to_run:
            last_status = await _execute_login_step(
                client,
                step,
                runtime_ctx,
                env_base_url,
                cookie_jar,
                timeout_sec,
            )

    extracted_vars: dict[str, str] = {}
    for k, v in runtime_ctx.items():
        if k not in before_keys or str(v) != before_values.get(k):
            extracted_vars[str(k)] = str(v)

    # 额外按全局 extractions 再补充提取变量列表中的键（即便值与初始默认值巧合一致也保留）
    for ext in cfg.get("extractions") or []:
        if isinstance(ext, dict):
            vname = str(ext.get("variable") or "").strip()
            if vname and vname in runtime_ctx:
                extracted_vars[vname] = str(runtime_ctx[vname])

    injected_headers: dict[str, str] = {}
    header_name = str(cfg.get("inject_header_name") or "").strip()
    header_tpl = str(cfg.get("inject_header_template") or "").strip()
    if header_name and header_tpl:
        injected_headers[header_name] = _render_text(header_tpl, runtime_ctx)

    final_cookies = cookie_jar if persist_cookies else {}
    now_dt = datetime.now(timezone.utc)
    expires_dt = now_dt + timedelta(seconds=ttl_seconds)

    cache_payload = {
        "variables": extracted_vars,
        "headers": injected_headers,
        "cookies": final_cookies,
        "status_code": last_status,
        "fetched_at": now_dt.isoformat(),
        "expires_at": expires_dt.isoformat(),
    }
    env.auth_cache_encrypted = encrypt(json.dumps(cache_payload, ensure_ascii=False))
    env.auth_cache_updated_at = now_dt
    if callable(getattr(db, "commit", None)):
        await db.commit()
    if callable(getattr(db, "refresh", None)):
        await db.refresh(env)

    return EnvAuthContext(
        variables=extracted_vars,
        headers=injected_headers,
        cookies=final_cookies,
        from_cache=False,
        status_code=last_status,
        expires_at=expires_dt.isoformat(),
    )
