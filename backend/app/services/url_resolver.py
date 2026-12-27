"""Environment base URL normalization and relative URL resolution helpers."""

from __future__ import annotations

from urllib.parse import urlsplit


def normalize_base_url(value: str | None) -> str | None:
    """Validate and normalize an HTTP/HTTPS environment base URL without trailing slash."""
    if value is None:
        return None
    stripped = str(value).strip()
    if not stripped:
        return None
    parsed = urlsplit(stripped)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("测试地址必须是以 http:// 或 https:// 开头的完整 URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("测试地址不能包含内嵌用户名或密码")
    return stripped.rstrip("/")


def resolve_relative_url(raw_url: str, base_url: str | None) -> str:
    """Prefix leading-slash relative paths with ``base_url`` when available."""
    candidate = str(raw_url or "").strip()
    if not candidate:
        return candidate
    if candidate.startswith("/") and not candidate.startswith("//"):
        normalized_base = str(base_url or "").strip().rstrip("/")
        if normalized_base:
            return f"{normalized_base}{candidate}"
    return candidate


def resolve_http_target(raw_url: str, context: dict, *, subscription: bool = False) -> str:
    """普通 HTTP、混合步骤和 GraphQL 共用，保留环境路径前缀与请求查询串。"""
    candidate = str(raw_url or "").strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        base = str(context.get("base_url") or context.get("BASE_URL") or "").strip()
        if not base or "?" in base or "#" in base:
            raise ValueError("相对地址需要配置不含查询串和片段的环境基础地址")
        candidate = resolve_relative_url(candidate, base)
    try:
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError:
        # 不把原始 URL（可能包含口令或令牌）带入步骤错误。
        raise ValueError("请求地址格式或端口无效") from None
    schemes = {"http", "https", "ws", "wss"} if subscription else {"http", "https"}
    if (
        parsed.scheme not in schemes
        or not parsed.hostname
        or port == 0
        or parsed.username is not None
        or any(char in parsed.netloc for char in "{}\\")
        or any(char.isspace() for char in parsed.netloc)
        or any(ord(char) < 32 for char in candidate)
    ):
        raise ValueError("请求地址缺少有效协议或主机，或包含无效字符或内嵌凭据")
    return candidate
