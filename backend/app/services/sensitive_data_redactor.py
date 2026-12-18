"""Sensitive Test Data and Credentials Dynamic Redaction Gateway (T4.1 / S01).

Detects and redacts Personally Identifiable Information (PII) and runtime
authentication credentials including:
1. Chinese 11-digit mobile phone numbers (e.g. 138****5678)
2. Chinese 18-digit resident ID cards (e.g. 110101********1234)
3. 16-19 digit bank cards / credit cards (e.g. 6222********1234)
4. Email addresses (e.g. te***@example.com)
5. Sensitive credential keys across nested dicts/arrays/headers/cookies
6. Inline Bearer / Basic / JWT tokens, URL credentials, PEM keys, and JSON-in-string bodies
7. Custom sensitive keywords / enterprise blacklist terms
"""

from __future__ import annotations

from copy import deepcopy
import base64
import binascii
import json
import logging
import re
from typing import Any, overload

logger = logging.getLogger(__name__)

# Pattern: 11-digit Chinese mobile phone numbers
PHONE_REGEX = re.compile(r"(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)")

# Pattern: 18-digit Chinese Resident Identity Card numbers
ID_CARD_REGEX = re.compile(
    r"(?<!\d)([1-9]\d{5})(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(\d{3}[\dXx])(?!\d)"
)

# Pattern: 16-19 digit Bank / UnionPay / Credit Card numbers
BANK_CARD_REGEX = re.compile(r"(?<!\d)([3-6]\d{3})(\d{8,11})(\d{4})(?!\d)")

# Pattern: Email addresses
EMAIL_REGEX = re.compile(r"([a-zA-Z0-9_.+-]{1,2})[a-zA-Z0-9_.+-]*(@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)")

_SENSITIVE_KEY_EXACT = {
    "authorization",
    "proxy_authorization",
    "cookie",
    "cookies",
    "set_cookie",
    "cookie2",
    "password",
    "passwd",
    "pwd",
    "passphrase",
    "secret",
    "token",
    "auth",
    "jwt",
    "apikey",
    "api_key",
    "api_token",
    "access_key",
    "access_token",
    "refresh_token",
    "id_token",
    "csrf_token",
    "xsrf_token",
    "session_token",
    "oauth_token",
    "bearer_token",
    "auth_token",
    "auth_key",
    "auth_header",
    "basic_auth",
    "private_key",
    "secret_key",
    "signing_key",
    "encryption_key",
    "credential",
    "credentials",
    "session_id",
    "sessionid",
    "jsessionid",
    "phpsessid",
    "x_api_key",
    "x_auth_token",
    "x_access_token",
    "x_refresh_token",
    "x_csrf_token",
    "x_xsrf_token",
    "x_secret_key",
    "x_session_token",
    "x_token",
}

_NON_SECRET_KEY_ALLOWLIST = frozenset(
    {
        "token_type",
        "max_tokens",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "secret_version",
        "is_key_step",
        "sort_key",
        "cache_key",
        "primary_key",
        "foreign_key",
        "key_step",
        "row_key",
        "active_key",
    }
)

_SENSITIVE_KEY_SUFFIX_RE = re.compile(
    r"(?:(?:^|_)(?:password|passwd|pwd|passphrase|secret|token|apikey|credential|credentials|session_id)|"
    r"[a-z0-9]_key)$"
)
_SENSITIVE_X_HEADER_RE = re.compile(r"^x_.*(?:key|token|secret|auth|cookie)$")

# Kept for backward compatibility with any external imports.
SENSITIVE_KEY_REGEX = re.compile(
    r"(?i)^(?:proxy[-_]?authorization|authorization|set[-_]?cookie|cookies?|password|passwd|pwd|"
    r"passphrase|secret|api[-_]?key|apikey|api[-_]?token|access[-_]?key|access[-_]?token|"
    r"refresh[-_]?token|id[-_]?token|csrf[-_]?token|xsrf[-_]?token|session[-_]?token|"
    r"oauth[-_]?token|bearer[-_]?token|auth[-_]?token|auth[-_]?key|auth[-_]?header|"
    r"basic[-_]?auth|auth|token|private[-_]?key|secret[-_]?key|signing[-_]?key|"
    r"encryption[-_]?key|credentials?|session[-_]?id|sessionid|jsessionid|phpsessid|"
    r"jwt|x[-_]?(?:api[-_]?key|auth[-_]?token|access[-_]?token|refresh[-_]?token|"
    r"csrf[-_]?token|xsrf[-_]?token|secret[-_]?key|session[-_]?token|token))$",
)

_INLINE_KEY_GROUP = (
    r"proxy[-_]?authorization|authorization|set[-_]?cookie|cookies?|"
    r"x[-_][A-Za-z0-9_-]*(?:key|token|secret|auth|cookie)|"
    r"[A-Za-z0-9_-]+[-_](?:token|secret|password|key)|"
    r"apikey|credentials?|session[-_]?id|sessionid|jsessionid|phpsessid|"
    r"password|passwd|pwd|passphrase|secret|token"
)

_JSON_KV_REGEX = re.compile(
    rf'(?i)(?P<kq>["\'])(?P<key>{_INLINE_KEY_GROUP})(?P=kq)(?P<sep>\s*:\s*)'
    r'(?:"(?P<dval>(?:\\.|[^"\\])*)"|\'(?P<sval>(?:\\.|[^\'\\])*)\')'
)
_HEADER_AUTH_REGEX = re.compile(
    r"(?i)\b(?P<key>(?:proxy[-_])?authorization)\s*(?P<sep>[:=])\s*"
    r"(?:(?:bearer|basic|token)\s+)?(?P<val>\[REDACTED\]|[^\r\n,;\x22'\}\]]+)"
)
_HEADER_COOKIE_REGEX = re.compile(
    r"(?i)\b(?P<key>(?:set[-_])?cookie)\s*(?P<sep>[:=])\s*(?P<val>\[REDACTED\]|[^\r\n\x22'\}\]]+)"
)
_INLINE_QUOTED_KV_REGEX = re.compile(
    rf"(?i)(?<![A-Za-z0-9_-])(?P<key>{_INLINE_KEY_GROUP})\s*(?P<sep>[:=])\s*"
    r'(?:"(?P<dval>(?:\\.|[^"\\])*)"|\'(?P<sval>(?:\\.|[^\'\\])*)\')'
)
_INLINE_UNQUOTED_KV_REGEX = re.compile(
    rf"(?i)(?<![A-Za-z0-9_-])(?P<key>{_INLINE_KEY_GROUP})\s*(?P<sep>[:=])\s*"
    r"(?:(?:bearer|basic)\s+)?(?P<val>\[REDACTED\]|[^\s,;&)\}\]<>\x22'\r\n]+)"
)
_BEARER_TOKEN_REGEX = re.compile(r"(?i)\b(Bearer)\s+([A-Za-z0-9\-._~+/]+={0,2})(?![A-Za-z0-9\-._~+/=])")
_BASIC_TOKEN_REGEX = re.compile(r"\b(Basic)\s+([A-Za-z0-9._+/=\-]{4,})")
_JWT_REGEX = re.compile(r"\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{2,}\b")
_URL_USERINFO_REGEX = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/@\s]*:[^/@\s]+@")
_URL_QUERY_SECRET_REGEX = re.compile(
    rf"(?i)(?P<prefix>[?&])(?P<key>{_INLINE_KEY_GROUP}|auth|jwt)=(?P<val>\[REDACTED\]|[^&#\s,;)\}}\]<>\"']+)"
)
_PRESIGNED_URL_QUERY_ALLOWLIST = frozenset(
    {
        "x_amz_signature",
        "x_amz_credential",
        "x_amz_algorithm",
        "x_amz_date",
        "x_amz_expires",
        "x_amz_signed_headers",
        "x_amz_signedheaders",
    }
)
_PRIVATE_KEY_BLOCK_REGEX = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)


def _normalize_key_name(key: Any) -> str:
    raw = str(key or "").strip()
    if not raw:
        return ""
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw)
    return snake.replace("-", "_").lower()


def _is_allowlisted_inline_key(key: str) -> bool:
    return _normalize_key_name(key) in _NON_SECRET_KEY_ALLOWLIST


def _is_allowlisted_url_query_key(key: str) -> bool:
    normalized = _normalize_key_name(key)
    return normalized in _NON_SECRET_KEY_ALLOWLIST or normalized in _PRESIGNED_URL_QUERY_ALLOWLIST


def _replace_url_query_secret(m: re.Match[str]) -> str:
    if _is_allowlisted_url_query_key(m.group("key")) or m.group("val") in {"******", "[REDACTED]"}:
        return m.group(0)
    return f'{m.group("prefix")}{m.group("key")}=[REDACTED]'


def _normalize_extra_keys(extra_sensitive_keys: list[str] | tuple[str, ...] | set[str] | None) -> frozenset[str]:
    if not extra_sensitive_keys:
        return frozenset()
    return frozenset(norm for k in extra_sensitive_keys if (norm := _normalize_key_name(k)))


def _is_basic_credential_token(token: str) -> bool:
    if token in {"******", "[REDACTED]"}:
        return False
    if re.search(r"[0-9_+/=]|[a-z][A-Z]", token):
        return True
    if not re.fullmatch(r"[A-Za-z0-9+/_-]+={0,2}", token):
        return False
    if len(token) % 4 == 1:
        return False
    padded = token + ("=" * ((4 - len(token) % 4) % 4))
    try:
        raw = base64.b64decode(padded.replace("-", "+").replace("_", "/"), validate=True)
    except (binascii.Error, ValueError):
        return False
    if b":" not in raw:
        return False
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(ord(ch) >= 0x20 and ord(ch) != 0x7F for ch in decoded)


def is_sensitive_key(key: Any, extra_keys: frozenset[str] | None = None) -> bool:
    """Return True if a dict key or header name represents a credential or secret."""
    normalized = _normalize_key_name(key)
    if not normalized:
        return False
    if extra_keys and normalized in extra_keys:
        return True
    if normalized in _NON_SECRET_KEY_ALLOWLIST:
        return False
    if normalized in _SENSITIVE_KEY_EXACT:
        return True
    if _SENSITIVE_KEY_SUFFIX_RE.search(normalized):
        return True
    return bool(_SENSITIVE_X_HEADER_RE.match(normalized))


def _mask_inline_credentials(text: str) -> str:
    if not text:
        return text

    def _replace_json_kv(m: re.Match[str]) -> str:
        if _is_allowlisted_inline_key(m.group("key")):
            return m.group(0)
        dval = m.group("dval")
        vq = '"' if dval is not None else "'"
        val = dval if dval is not None else (m.group("sval") or "")
        if val in {"******", "[REDACTED]"}:
            return m.group(0)
        return f'{m.group("kq")}{m.group("key")}{m.group("kq")}{m.group("sep")}{vq}******{vq}'

    def _replace_inline_quoted_kv(m: re.Match[str]) -> str:
        if _is_allowlisted_inline_key(m.group("key")):
            return m.group(0)
        dval = m.group("dval")
        vq = '"' if dval is not None else "'"
        val = dval if dval is not None else (m.group("sval") or "")
        if val in {"******", "[REDACTED]"}:
            return m.group(0)
        return f'{m.group("key")}{m.group("sep")}{vq}******{vq}'

    def _replace_inline_unquoted_kv(m: re.Match[str]) -> str:
        if _is_allowlisted_inline_key(m.group("key")) or m.group("val") in {"******", "[REDACTED]"}:
            return m.group(0)
        return f'{m.group("key")}=[REDACTED]'

    res = _PRIVATE_KEY_BLOCK_REGEX.sub("[REDACTED_PRIVATE_KEY]", text)
    res = _URL_USERINFO_REGEX.sub(r"\1[REDACTED]@", res)
    res = _URL_QUERY_SECRET_REGEX.sub(_replace_url_query_secret, res)
    res = _JSON_KV_REGEX.sub(_replace_json_kv, res)
    res = _HEADER_AUTH_REGEX.sub(
        lambda m: m.group(0) if m.group("val").strip() in {"******", "[REDACTED]"} else f'{m.group("key")}=[REDACTED]',
        res,
    )
    res = _HEADER_COOKIE_REGEX.sub(
        lambda m: m.group(0) if m.group("val").strip() in {"******", "[REDACTED]"} else f'{m.group("key")}=[REDACTED]',
        res,
    )
    res = _INLINE_QUOTED_KV_REGEX.sub(_replace_inline_quoted_kv, res)
    res = _INLINE_UNQUOTED_KV_REGEX.sub(_replace_inline_unquoted_kv, res)

    def _replace_bearer_token(m: re.Match[str]) -> str:
        token = m.group(2)
        if len(token) < 4 or token in {"******", "[REDACTED]"}:
            return m.group(0)
        lookbehind = res[max(0, m.start() - 32) : m.start()]
        if re.search(r"(?i)token[-_]?type\s*[:=]\s*$", lookbehind):
            return m.group(0)
        return f"{m.group(1)} [REDACTED]"

    res = _BEARER_TOKEN_REGEX.sub(_replace_bearer_token, res)
    res = _BASIC_TOKEN_REGEX.sub(
        lambda m: f"{m.group(1)} [REDACTED]" if _is_basic_credential_token(m.group(2)) else m.group(0),
        res,
    )
    res = _JWT_REGEX.sub("[REDACTED]", res)
    return res


def mask_pii_text(text: str, custom_keywords: list[str] | None = None) -> str:
    """Mask PII patterns, credential strings, and custom keywords within a text string."""
    if not isinstance(text, str) or not text:
        return text

    # 1. Mask Phone Numbers: 13800138000 -> 138****8000
    res = PHONE_REGEX.sub(r"\g<1>****\g<3>", text)

    # 2. Mask 18-digit ID Cards: 110101199003071234 -> 110101********1234
    res = ID_CARD_REGEX.sub(r"\g<1>********\g<2>", res)

    # 3. Mask Bank Cards: 6222021234567890123 -> 6222********0123
    res = BANK_CARD_REGEX.sub(r"\g<1>********\g<3>", res)

    # 4. Mask Emails: alice@example.com -> al***@example.com
    res = EMAIL_REGEX.sub(r"\g<1>***\g<2>", res)

    # 5. Mask inline credentials, auth headers, cookies, JWTs, URL secrets
    res = _mask_inline_credentials(res)

    # 6. Mask Custom Keywords / Blacklist
    if custom_keywords:
        for kw in custom_keywords:
            kw_clean = str(kw).strip()
            if kw_clean:
                res = re.sub(re.escape(kw_clean), "[REDACTED]", res, flags=re.IGNORECASE)

    return res


def _redact_json_string_if_applicable(
    text: str,
    custom_keywords: list[str] | None = None,
    *,
    depth: int = 0,
    extra_keys: frozenset[str] | None = None,
) -> str | None:
    if depth >= 3:
        return None
    stripped = text.strip()
    if not stripped or not (
        (stripped.startswith("{") and stripped.endswith("}")) or (stripped.startswith("[") and stripped.endswith("]"))
    ):
        return None
    try:
        parsed = json.loads(stripped)
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, (dict, list)):
        return None
    redacted_parsed = _redact_value(parsed, custom_keywords, depth=depth + 1, extra_keys=extra_keys)
    return json.dumps(redacted_parsed, ensure_ascii=False)


def _redact_value(
    data: Any,
    custom_keywords: list[str] | None = None,
    *,
    depth: int = 0,
    extra_keys: frozenset[str] | None = None,
) -> Any:
    if isinstance(data, str):
        redacted_json = _redact_json_string_if_applicable(
            data,
            custom_keywords,
            depth=depth,
            extra_keys=extra_keys,
        )
        if redacted_json is not None:
            return redacted_json
        return mask_pii_text(data, custom_keywords)

    if isinstance(data, dict):
        # Handle HAR / Playwright header or cookie entries: {"name": "Authorization", "value": "..."}
        entry_name = data.get("name") if "name" in data else data.get("key")
        has_named_secret = (
            isinstance(entry_name, str)
            and is_sensitive_key(entry_name, extra_keys=extra_keys)
            and ("value" in data or "val" in data)
        )
        redacted_dict: dict[Any, Any] = {}
        for k, v in data.items():
            if is_sensitive_key(k, extra_keys=extra_keys) or (has_named_secret and k in ("value", "val")):
                redacted_dict[k] = "******"
            else:
                redacted_dict[k] = _redact_value(v, custom_keywords, depth=depth, extra_keys=extra_keys)
        return redacted_dict

    if isinstance(data, list):
        # Handle header tuple/list pairs: [["Authorization", "Bearer ..."], ...]
        if len(data) == 2 and isinstance(data[0], str) and is_sensitive_key(data[0], extra_keys=extra_keys):
            return [data[0], "******"]
        return [_redact_value(item, custom_keywords, depth=depth, extra_keys=extra_keys) for item in data]

    if isinstance(data, tuple):
        if len(data) == 2 and isinstance(data[0], str) and is_sensitive_key(data[0], extra_keys=extra_keys):
            return (data[0], "******")
        return tuple(_redact_value(item, custom_keywords, depth=depth, extra_keys=extra_keys) for item in data)

    if isinstance(data, set):
        return {_redact_value(item, custom_keywords, depth=depth, extra_keys=extra_keys) for item in data}

    return data


def redact_pii_data(data: Any, custom_keywords: list[str] | None = None) -> Any:
    """Recursively traverse and redact PII patterns and credential keys in arbitrary data structures."""
    return _redact_value(data, custom_keywords)


@overload
def redact_url_credentials(url: str) -> str: ...


@overload
def redact_url_credentials(url: None) -> None: ...


def redact_url_credentials(url: str | None) -> str | None:
    """Strip URL userinfo and sensitive credential query params without altering media path segments."""
    if not isinstance(url, str) or not url:
        return url
    res = _URL_USERINFO_REGEX.sub(r"\1[REDACTED]@", url)
    res = _URL_QUERY_SECRET_REGEX.sub(_replace_url_query_secret, res)
    return res


def redact_sensitive_text(text: Any) -> str | None:
    """Redact credentials and PII from a free-text field (preserving None)."""
    if text is None:
        return None
    raw = text if isinstance(text, str) else str(text)
    if not raw:
        return raw
    redacted_json = _redact_json_string_if_applicable(raw)
    if redacted_json is not None:
        return redacted_json
    return mask_pii_text(raw)


def redact_sensitive_data(data: Any) -> Any:
    """Deep-copy and redact nested structures (headers, cookies, bodies, JSON strings, text)."""
    if data is None:
        return None
    return _redact_value(deepcopy(data))


def apply_pii_redaction_gateway(
    payload: Any,
    *,
    custom_keywords: list[str] | None = None,
    extra_sensitive_keys: list[str] | None = None,
) -> Any:
    """Entry point for the gateway to deep-copy and redact test response bodies, assertions, and logs."""
    cloned = deepcopy(payload)
    extra_keys = _normalize_extra_keys(extra_sensitive_keys)
    return _redact_value(cloned, custom_keywords, extra_keys=extra_keys)
